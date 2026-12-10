/*
 * Grand Central generic bus devices: Ethernet address PROM, board
 * register and NVRAM
 *
 * Register behaviour after the Granny Smith emulator's model (MIT,
 * Copyright (c) pappadf).
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Grand Central's generic bus chip selects carry:
 *   +0x19000  Ethernet address PROM, 16 byte cells on 0x10 centres
 *   +0x1A000  Board Register 1, little-endian (BoxID straps)
 *   +0x1D000  NVRAM bank select (bank = address / 32)
 *   +0x1F000  NVRAM data: 32 byte cells on 0x10 centres, wrapping
 *             every 0x200
 */

#include "qemu/osdep.h"
#include "qemu/host-utils.h"
#include "qapi/error.h"
#include "qemu/error-report.h"
#include "qemu/log.h"
#include "qemu/module.h"
#include "hw/core/qdev-properties.h"
#include "hw/misc/macio/gc_gbus.h"
#include "migration/vmstate.h"
#include "trace.h"

#define GB_EPROM    0x0000
#define GB_BREG1    0x1000
#define GB_NVPORT   0x4000
#define GB_NVDATA   0x6000

/*
 * Board Register 1, every bit active low unless its name ends in H.
 * The value is the one the TNT ROM has always been given here: BoxId0
 * = 1, BoxId1 = 0, bit 8 high, and bits 13-14 (on the Network Server
 * the keyswitch's Service and Locked lines) inactive.
 */
#define BREG1_VALUE     0x6900

/* NVRAM */

static unsigned nvram_index(GCGBusState *s, hwaddr off)
{
    return (s->nvram_bank * 32 + ((off >> 4) & 0x1f)) % GC_NVRAM_SIZE;
}

static void nvram_store(GCGBusState *s, unsigned idx, uint8_t val)
{
    s->nvram[idx] = val;
    if (s->nvram_fd >= 0 &&
        (lseek(s->nvram_fd, idx, SEEK_SET) != idx ||
         write(s->nvram_fd, &val, 1) != 1)) {
        warn_report_once("grand-central-gbus: NVRAM file write failed");
    }
}

/*
 * The Copland boot script: Copland D11E4's NVRAM Fixer writes Open
 * Firmware variables (nvramrc with a BootMacOS word, a boot-command
 * that calls it while Caps Lock is down, boot-device, load-base). Mac OS
 * can set Open Firmware's partition back to its defaults, so with an
 * of-template file (an NVRAM image the fixer wrote) the partition is
 * copied from it at start and at each reset whenever BootMacOS is
 * missing. Without Caps Lock the script starts Mac OS as before.
 */
static bool of_has_copland_boot(const uint8_t *of)
{
    return memmem(of, GC_NVRAM_OF_SIZE, "BootMacOS", 9) != NULL;
}

static void of_apply_template(GCGBusState *s)
{
    if (!s->have_of_template ||
        of_has_copland_boot(s->nvram + GC_NVRAM_OF_OFFSET)) {
        return;
    }
    for (unsigned i = 0; i < GC_NVRAM_OF_SIZE; i++) {
        nvram_store(s, GC_NVRAM_OF_OFFSET + i, s->of_template[i]);
    }
    qemu_log_mask(LOG_GUEST_ERROR, "grand-central-gbus: Copland boot script "
                  "restored into Open Firmware's NVRAM partition\n");
}

/* EPROM */

/*
 * Address bytes in MACE wire (bit-reversed) order, $AA, then the
 * inverse of the XOR of the first seven bytes; the second half is the
 * complement of the first.
 */
static void eprom_fill(GCGBusState *s)
{
    uint8_t x = 0xaa;
    int i;

    for (i = 0; i < 6; i++) {
        s->eprom[i] = revbit8(s->macaddr.a[i]);
        x ^= s->eprom[i];
    }
    s->eprom[6] = 0xaa;
    s->eprom[7] = ~x;
    for (i = 0; i < 8; i++) {
        s->eprom[8 + i] = ~s->eprom[i];
    }
}

static uint8_t gbus_read_byte(GCGBusState *s, hwaddr addr, bool wide)
{
    hwaddr off = addr & 0xfff;

    switch (addr & 0x7000) {
    case GB_EPROM:
        if ((off & 0xf) || (off >> 4) >= 16) {
            return wide ? 0 : 0xff;
        }
        return s->eprom[off >> 4];
    case GB_BREG1:
        return BREG1_VALUE >> (8 * (off & 3));
    case GB_NVPORT:
        return s->nvram_bank;
    case GB_NVDATA:
        if (off & 0xf) {
            return wide ? 0 : 0xff;
        }
        return s->nvram[nvram_index(s, off)];
    }
    qemu_log_mask(LOG_UNIMP, "grand-central-gbus: read of +0x%05"
                  HWADDR_PRIx "\n", addr + GC_GBUS_OFFSET);
    return 0;
}

static void gbus_write_byte(GCGBusState *s, hwaddr addr, uint8_t val)
{
    hwaddr off = addr & 0xfff;

    switch (addr & 0x7000) {
    case GB_EPROM:
    case GB_BREG1:
        return;
    case GB_NVPORT:
        if (!(off & 0xf)) {
            s->nvram_bank = val;
        }
        return;
    case GB_NVDATA:
        if (!(off & 0xf)) {
            nvram_store(s, nvram_index(s, off), val);
        }
        return;
    }
    qemu_log_mask(LOG_UNIMP, "grand-central-gbus: write of +0x%05"
                  HWADDR_PRIx " = 0x%02x\n", addr + GC_GBUS_OFFSET, val);
}

static uint64_t gbus_read(void *opaque, hwaddr addr, unsigned size)
{
    GCGBusState *s = opaque;
    uint64_t val = 0;
    unsigned i;

    for (i = 0; i < size; i++) {
        val = (val << 8) | gbus_read_byte(s, addr + i, size > 1);
    }
    trace_gc_gbus_read(addr + GC_GBUS_OFFSET, size, val);
    return val;
}

static void gbus_write(void *opaque, hwaddr addr, uint64_t val,
                       unsigned size)
{
    GCGBusState *s = opaque;
    unsigned i;

    trace_gc_gbus_write(addr + GC_GBUS_OFFSET, size, val);
    for (i = 0; i < size; i++) {
        gbus_write_byte(s, addr + i, val >> (8 * (size - 1 - i)));
    }
}

static const MemoryRegionOps gbus_ops = {
    .read = gbus_read,
    .write = gbus_write,
    .endianness = DEVICE_BIG_ENDIAN,
    .valid = {
        .min_access_size = 1,
        .max_access_size = 4,
    },
    .impl = {
        .min_access_size = 1,
        .max_access_size = 4,
    },
};

static void gbus_reset(DeviceState *dev)
{
    GCGBusState *s = GC_GBUS(dev);

    s->nvram_bank = 0;
    eprom_fill(s);
    of_apply_template(s);
}

static void gbus_realize(DeviceState *dev, Error **errp)
{
    GCGBusState *s = GC_GBUS(dev);

    s->nvram_fd = -1;
    memset(s->nvram, 0, sizeof(s->nvram));
    if (s->nvram_file && *s->nvram_file) {
        s->nvram_fd = open(s->nvram_file, O_RDWR | O_CREAT | O_BINARY, 0644);
        if (s->nvram_fd < 0) {
            error_setg_errno(errp, errno, "cannot open NVRAM file '%s'",
                             s->nvram_file);
            return;
        }
        if (lseek(s->nvram_fd, 0, SEEK_SET) < 0 ||
            read(s->nvram_fd, s->nvram, GC_NVRAM_SIZE) < 0) {
            error_setg_errno(errp, errno, "cannot read NVRAM file '%s'",
                             s->nvram_file);
            return;
        }
        if (ftruncate(s->nvram_fd, GC_NVRAM_SIZE) < 0) {
            warn_report("grand-central-gbus: cannot size NVRAM file '%s'",
                        s->nvram_file);
        }
    }
    if (s->of_template_file && *s->of_template_file) {
        g_autofree char *buf = NULL;
        gsize len;
        GError *err = NULL;

        if (!g_file_get_contents(s->of_template_file, &buf, &len, &err)) {
            error_setg(errp, "cannot read Open Firmware template '%s': %s",
                       s->of_template_file, err->message);
            g_error_free(err);
            return;
        }
        if (len != GC_NVRAM_SIZE ||
            (uint8_t)buf[GC_NVRAM_OF_OFFSET] != 0x12 ||
            (uint8_t)buf[GC_NVRAM_OF_OFFSET + 1] != 0x75 ||
            !of_has_copland_boot((uint8_t *)buf + GC_NVRAM_OF_OFFSET)) {
            error_setg(errp, "'%s' is not an 8 KB NVRAM image with the "
                       "Copland boot script", s->of_template_file);
            return;
        }
        memcpy(s->of_template, buf + GC_NVRAM_OF_OFFSET, GC_NVRAM_OF_SIZE);
        s->have_of_template = true;
        of_apply_template(s);
    }
}

static void gbus_init(Object *obj)
{
    GCGBusState *s = GC_GBUS(obj);

    memory_region_init_io(&s->mem, obj, &gbus_ops, s, "grand-central-gbus",
                          GC_GBUS_SIZE);
    sysbus_init_mmio(SYS_BUS_DEVICE(obj), &s->mem);
}

static const VMStateDescription vmstate_gc_gbus = {
    .name = "grand-central-gbus",
    .version_id = 1,
    .minimum_version_id = 1,
    .fields = (const VMStateField[]) {
        VMSTATE_UINT8(nvram_bank, GCGBusState),
        VMSTATE_UINT8_ARRAY(nvram, GCGBusState, GC_NVRAM_SIZE),
        VMSTATE_END_OF_LIST()
    }
};

static const Property gbus_properties[] = {
    DEFINE_PROP_MACADDR("mac", GCGBusState, macaddr),
    DEFINE_PROP_STRING("nvram-file", GCGBusState, nvram_file),
    DEFINE_PROP_STRING("of-template", GCGBusState, of_template_file),
};

static void gbus_class_init(ObjectClass *oc, const void *data)
{
    DeviceClass *dc = DEVICE_CLASS(oc);

    dc->realize = gbus_realize;
    device_class_set_legacy_reset(dc, gbus_reset);
    dc->vmsd = &vmstate_gc_gbus;
    device_class_set_props(dc, gbus_properties);
}

static const TypeInfo gbus_info = {
    .name          = TYPE_GC_GBUS,
    .parent        = TYPE_SYS_BUS_DEVICE,
    .instance_size = sizeof(GCGBusState),
    .instance_init = gbus_init,
    .class_init    = gbus_class_init,
};

static void gbus_register_types(void)
{
    type_register_static(&gbus_info);
}

type_init(gbus_register_types)
