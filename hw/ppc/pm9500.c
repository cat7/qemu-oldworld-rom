/*
 * Power Macintosh 9500 ("TNT", "Tsunami")
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * A 200 MHz PowerPC 604e on a 50 MHz bus, Hammerhead memory controller
 * with a 1 MB L2 cache DIMM, two Bandit PCI bridges with three slots
 * each, and Grand Central I/O: interrupt controller, DBDMA, ESCC, Cuda,
 * SWIM3, AWACS, MACE Ethernet, the external 53C94 and the internal MESH
 * SCSI buses. It boots the 7200/7500/8500/9500 ROM ($77D.28F2) and runs
 * System 7.5.2 to Mac OS 9.1 and the Mac OS 8 "Copland" developer
 * releases.
 *
 * Physical map:
 *   0x00000000  DRAM, decoded by the Hammerhead bank registers
 *   0x80000000  Bandit 1 PCI memory (256 MB)
 *   0x90000000  Bandit 2 PCI memory (256 MB)
 *   0xF2000000  Bandit 1: PCI I/O (8 MB), config ports +0x800000/+0xC00000
 *   0xF3000000  Bandit 1 pass-through memory; Grand Central at its base
 *   0xF4000000  Bandit 2: PCI I/O, config ports
 *   0xF5000000  Bandit 2 pass-through memory
 *   0xF8000000  Hammerhead registers
 *   0xFFC00000  ROM, 4 MB (reset vector 0xFFF00100)
 */

#include "qemu/osdep.h"
#include "qemu/datadir.h"
#include "qemu/units.h"
#include "qemu/error-report.h"
#include "qapi/error.h"
#include "qapi/visitor.h"
#include "hw/ppc/ppc.h"
#include "hw/core/boards.h"
#include "hw/core/loader.h"
#include "hw/core/qdev-properties.h"
#include "hw/core/qdev-properties-system.h"
#include "hw/input/adb.h"
#include "hw/pci/pci.h"
#include "hw/pci-host/bandit.h"
#include "hw/misc/hammerhead.h"
#include "hw/misc/macio/macio.h"
#include "hw/misc/macio/cuda.h"
#include "hw/char/escc.h"
#include "hw/net/mace.h"
#include "net/net.h"
#include "system/system.h"
#include "system/reset.h"
#include "system/calib-governor.h"
#include "target/ppc/cpu.h"

#define PM9500_CLOCKFREQ    200000000UL
#define PM9500_BUSFREQ      50000000UL
#define PM9500_TBFREQ       (PM9500_BUSFREQ / 4)

#define PM9500_ROM_BASE     0xffc00000
#define PM9500_ROM_SIZE     (4 * MiB)
#define PM9500_HH_BASE      0xf8000000
#define PM9500_BANDIT1      0xf2000000
#define PM9500_BANDIT2      0xf4000000
#define PM9500_GC_BASE      0xf3000000

#define TYPE_PM9500_MACHINE MACHINE_TYPE_NAME("pm9500")
OBJECT_DECLARE_SIMPLE_TYPE(PM9500MachineState, PM9500_MACHINE)

struct PM9500MachineState {
    MachineState parent_obj;

    PowerPCCPU *cpu;
    char *nvram;
    char *copland_nvram;
    bool debug_nub;
    uint32_t pll_cfg;
};

/*
 * The slots: A1-A3 on Bandit 1 at IDSEL 13-15 and B1-B3 on Bandit 2 at
 * IDSEL 13-15, on Grand Central EXT3-5 and EXT7-9.
 */
static const struct {
    int bandit;
    int slot;
    int ext;
} pm9500_pci_irq_map[] = {
    { 1, 13, 3 },   /* A1 */
    { 1, 14, 4 },   /* A2 */
    { 1, 15, 5 },   /* A3 */
    { 2, 13, 7 },   /* B1 */
    { 2, 14, 8 },   /* B2 */
    { 2, 15, 9 },   /* B3 */
};

static void pm9500_cpu_reset(void *opaque)
{
    PM9500MachineState *pms = opaque;
    PowerPCCPU *cpu = pms->cpu;

    cpu_ppc_tb_reset(&cpu->env);
    cpu_reset(CPU(cpu));
    /* hard reset clears the time base */
    cpu_ppc_store_tbl(&cpu->env, 0);
    cpu_ppc_store_tbu(&cpu->env, 0);
    /* PLL_CFG straps: the bus-to-core ratio of the CPU card */
    cpu->env.spr[SPR_HID1] = (target_ulong)pms->pll_cfg << 28;
}

static DeviceState *pm9500_bandit(uint32_t base, uint32_t mem_base,
                                  uint32_t addr_select)
{
    DeviceState *dev = qdev_new(TYPE_BANDIT_PCI_HOST_BRIDGE);
    SysBusDevice *sbd = SYS_BUS_DEVICE(dev);

    qdev_prop_set_uint32(dev, "base", base);
    qdev_prop_set_uint32(dev, "mem-base", mem_base);
    qdev_prop_set_uint32(dev, "addr-select", addr_select);
    sysbus_realize_and_unref(sbd, &error_fatal);

    sysbus_mmio_map(sbd, 0, base + BANDIT_CFG_ADDR);
    sysbus_mmio_map(sbd, 1, base + BANDIT_CFG_DATA);
    sysbus_mmio_map(sbd, 2, base);
    sysbus_mmio_map(sbd, 3, base + 16 * MiB);
    sysbus_mmio_map(sbd, 4, mem_base);
    return dev;
}

static void pm9500_init(MachineState *machine)
{
    PM9500MachineState *pms = PM9500_MACHINE(machine);
    MemoryRegion *sysmem = get_system_memory();
    MemoryRegion *rom = g_new(MemoryRegion, 1);
    DeviceState *hh, *b1, *b2, *dev, *pic_dev;
    BanditHostState *bandit1;
    PCIBus *bus1;
    MacIOState *macio;
    Object *gc;
    BusState *adb_bus;
    MACAddr mac;
    char *filename;
    int size, i;

    if (!machine->firmware) {
        error_report("pm9500 needs the 7200/7500/8500/9500 ROM: -bios <file>");
        exit(1);
    }
    /* Mac OS times VIA Timer 2 one-shots to calibrate its delay loops */
    calib_governor_default_on();
    calib_governor_set_cpu_clock(PM9500_CLOCKFREQ);

    if (machine->ram_size > 512 * MiB) {
        error_report("pm9500 supports at most 512 MB of RAM");
        exit(1);
    }

    pms->cpu = POWERPC_CPU(object_new(machine->cpu_type));
    /* Copland's queues stwcx. to another address than they lwarx */
    object_property_set_bool(OBJECT(pms->cpu), "stcx-any-ea", true,
                             &error_abort);
    /*
     * Unless a host debugger (Power Mac Debugger) is on the modem port,
     * nothing answers the debug build's nub: log asserts and go on.
     */
    object_property_set_bool(OBJECT(pms->cpu), "skip-debug-traps",
                             !pms->debug_nub, &error_abort);
    qdev_realize_and_unref(DEVICE(pms->cpu), NULL, &error_fatal);
    cpu_ppc_tb_init(&pms->cpu->env, PM9500_TBFREQ);
    cpu_ppc_tb_vmstate_register(&pms->cpu->env);
    qemu_register_reset(pm9500_cpu_reset, pms);

    /* Hammerhead: registers and the DRAM bank decode */
    hh = qdev_new(TYPE_HAMMERHEAD);
    object_property_set_link(OBJECT(hh), "ram", OBJECT(machine->ram),
                             &error_abort);
    qdev_prop_set_uint32(hh, "l2-kb", 1024);
    sysbus_realize_and_unref(SYS_BUS_DEVICE(hh), &error_fatal);
    sysbus_mmio_map(SYS_BUS_DEVICE(hh), 0, PM9500_HH_BASE);
    sysbus_mmio_map(SYS_BUS_DEVICE(hh), 1, 0);

    /* ROM */
    memory_region_init_rom(rom, NULL, "pm9500.rom", PM9500_ROM_SIZE,
                           &error_fatal);
    memory_region_add_subregion(sysmem, PM9500_ROM_BASE, rom);
    filename = qemu_find_file(QEMU_FILE_TYPE_BIOS, machine->firmware);
    if (!filename) {
        error_report("cannot find ROM '%s'", machine->firmware);
        exit(1);
    }
    size = load_image_targphys(filename, PM9500_ROM_BASE, PM9500_ROM_SIZE,
                               &error_fatal);
    if (size != PM9500_ROM_SIZE) {
        error_report("ROM '%s' is not a 4 MB image", filename);
        exit(1);
    }
    g_free(filename);

    /* the two Bandits */
    b1 = pm9500_bandit(PM9500_BANDIT1, 0x80000000, 0x0100000c);
    b2 = pm9500_bandit(PM9500_BANDIT2, 0x90000000, 0x02000030);
    bandit1 = BANDIT_PCI_HOST_BRIDGE(b1);
    bus1 = PCI_HOST_BRIDGE(b1)->bus;

    /* Grand Central at IDSEL 16, its island at the pass-through base */
    gc = OBJECT(pci_new(PCI_DEVFN(16, 0), TYPE_GRAND_CENTRAL_MACIO));
    macio = MACIO(gc);
    qdev_prop_set_uint64(DEVICE(gc), "frequency", PM9500_TBFREQ);
    dev = DEVICE(object_resolve_path_component(gc, "escc"));
    qdev_prop_set_chr(dev, "chrA", serial_hd(0));
    qdev_prop_set_chr(dev, "chrB", serial_hd(1));
    qdev_prop_set_bit(dev, "terminal-lines", true);
    dev = DEVICE(object_resolve_path_component(gc, "cuda"));
    qdev_prop_set_bit(dev, "default-pram", false);
    dev = DEVICE(object_resolve_path_component(gc, "mace"));
    qemu_configure_nic_device(dev, true, NULL);
    qemu_macaddr_default_if_unset(&MACE(dev)->conf.macaddr);
    mac = MACE(dev)->conf.macaddr;
    dev = DEVICE(object_resolve_path_component(gc, "gbus"));
    qdev_prop_set_macaddr(dev, "mac", mac.a);
    if (pms->nvram) {
        qdev_prop_set_string(dev, "nvram-file", pms->nvram);
    }
    if (pms->copland_nvram) {
        qdev_prop_set_string(dev, "of-template", pms->copland_nvram);
    }
    /* Copland dispatches every Events bit it reads */
    dev = DEVICE(object_resolve_path_component(gc, "pic"));
    qdev_prop_set_bit(dev, "events-masked", true);
    qdev_prop_set_bit(dev, "edge-triggered", true);
    /* the internal fast SCSI bus */
    qdev_prop_set_bit(DEVICE(gc), "has-mesh", true);
    /* give Copland's 53C94 SIM a real chip's interrupt latency */
    qdev_prop_set_uint32(DEVICE(gc), "esp-irq-delay-ns", 50000);
    pci_realize_and_unref(PCI_DEVICE(gc), bus1, &error_fatal);
    memory_region_add_subregion_overlap(&bandit1->pci_mmio, PM9500_GC_BASE,
                                        &macio->bar, 1);

    pic_dev = DEVICE(object_resolve_path_component(gc, "pic"));
    sysbus_connect_irq(SYS_BUS_DEVICE(pic_dev), 0,
                       qdev_get_gpio_in(DEVICE(pms->cpu), PPC6xx_INPUT_INT));
    for (i = 0; i < ARRAY_SIZE(pm9500_pci_irq_map); i++) {
        qdev_connect_gpio_out(pm9500_pci_irq_map[i].bandit == 1 ? b1 : b2,
                              pm9500_pci_irq_map[i].slot,
                              qdev_get_gpio_in(pic_dev,
                                    GC_EXT_IRQ(pm9500_pci_irq_map[i].ext)));
    }

    /* ADB keyboard and mouse on Cuda */
    dev = DEVICE(object_resolve_path_component(gc, "cuda"));
    adb_bus = qdev_get_child_bus(dev, "adb.0");
    qdev_realize_and_unref(qdev_new(TYPE_ADB_KEYBOARD), adb_bus,
                           &error_fatal);
    qdev_realize_and_unref(qdev_new(TYPE_ADB_MOUSE), adb_bus, &error_fatal);
}

static char *pm9500_get_nvram(Object *obj, Error **errp)
{
    return g_strdup(PM9500_MACHINE(obj)->nvram);
}

static void pm9500_set_nvram(Object *obj, const char *value, Error **errp)
{
    PM9500MachineState *pms = PM9500_MACHINE(obj);

    g_free(pms->nvram);
    pms->nvram = g_strdup(value);
}

static char *pm9500_get_copland_nvram(Object *obj, Error **errp)
{
    return g_strdup(PM9500_MACHINE(obj)->copland_nvram);
}

static void pm9500_set_copland_nvram(Object *obj, const char *value,
                                     Error **errp)
{
    PM9500MachineState *pms = PM9500_MACHINE(obj);

    g_free(pms->copland_nvram);
    pms->copland_nvram = g_strdup(value);
}

static bool pm9500_get_debug_nub(Object *obj, Error **errp)
{
    return PM9500_MACHINE(obj)->debug_nub;
}

static void pm9500_set_debug_nub(Object *obj, bool value, Error **errp)
{
    PM9500_MACHINE(obj)->debug_nub = value;
}

static void pm9500_get_uint32(Object *obj, Visitor *v, const char *name,
                              void *opaque, Error **errp)
{
    visit_type_uint32(v, name, opaque, errp);
}

static void pm9500_set_pll_cfg(Object *obj, Visitor *v, const char *name,
                               void *opaque, Error **errp)
{
    uint32_t value;

    if (!visit_type_uint32(v, name, &value, errp)) {
        return;
    }
    if (value > 15) {
        error_setg(errp, "pll-cfg is a 4-bit strap");
        return;
    }
    *(uint32_t *)opaque = value;
}

static void pm9500_instance_init(Object *obj)
{
    PM9500MachineState *pms = PM9500_MACHINE(obj);

    pms->pll_cfg = 0xa;

    object_property_add_str(obj, "nvram", pm9500_get_nvram,
                            pm9500_set_nvram);
    object_property_set_description(obj, "nvram",
                                    "File holding the 8 KB NVRAM "
                                    "(default: blank, not saved)");
    object_property_add_str(obj, "copland-nvram", pm9500_get_copland_nvram,
                            pm9500_set_copland_nvram);
    object_property_set_description(obj, "copland-nvram",
                                    "NVRAM image written by Copland's NVRAM "
                                    "Fixer: its Open Firmware partition is "
                                    "copied in when the Copland boot script "
                                    "is missing");
    object_property_add_bool(obj, "debug-nub", pm9500_get_debug_nub,
                             pm9500_set_debug_nub);
    object_property_set_description(obj, "debug-nub",
                                    "Debugger traps enter the guest's "
                                    "debugger nub, for a host debugger on "
                                    "the modem port (default: logged and "
                                    "skipped)");
    object_property_add(obj, "pll-cfg", "uint32", pm9500_get_uint32,
                        pm9500_set_pll_cfg, NULL, &pms->pll_cfg);
    object_property_set_description(obj, "pll-cfg",
                                    "604e PLL_CFG strap (HID1[0:3])");
}

static void pm9500_machine_class_init(ObjectClass *oc, const void *data)
{
    MachineClass *mc = MACHINE_CLASS(oc);
    /*
     * Mac OS's CD driver accepts only an Apple CD-ROM drive, and Drive
     * Setup initializes only a disk it knows: an Apple-shipped Quantum
     * Fireball with Apple's firmware (vendor pages 0 and 0x30).
     */
    static GlobalProperty compat[] = {
        { "scsi-hd", "vendor", "QUANTUM" },
        { "scsi-hd", "product", "FIREBALL_TM2110S" },
        { "scsi-hd", "ver", "300X" },
        { "scsi-hd", "quirk_mode_page_apple_vendor", "on" },
        { "scsi-hd", "quirk_mode_page_vendor_specific_apple", "on" },
        { "scsi-cd", "quirk_mode_sense_rom_use_dbd", "on" },
        { "scsi-cd", "quirk_mode_page_apple_vendor", "on" },
        { "scsi-cd", "quirk_mode_page_vendor_specific_apple", "on" },
        { "scsi-cd", "quirk_mode_page_truncated", "on" },
        { "scsi-cd", "vendor", "MATSHITA" },
        { "scsi-cd", "product", "CD-ROM CR-8005" },
        { "scsi-cd", "ver", "1.0k" },
        /* an idle mouse does not answer, even right after a reset */
        { "adb-mouse", "report-reset-state", "off" },
    };

    compat_props_add(mc->compat_props, compat, G_N_ELEMENTS(compat));

    mc->desc = "Power Macintosh 9500";
    mc->init = pm9500_init;
    mc->max_cpus = 1;
    mc->default_cpu_type = POWERPC_CPU_TYPE_NAME("604e_v2.4");
    mc->default_ram_size = 64 * MiB;
    mc->default_ram_id = "pm9500.ram";
    mc->block_default_type = IF_SCSI;
    mc->no_parallel = 1;
    mc->default_display = "std";
}

static const TypeInfo pm9500_machine_info = {
    .name          = TYPE_PM9500_MACHINE,
    .parent        = TYPE_MACHINE,
    .instance_size = sizeof(PM9500MachineState),
    .instance_init = pm9500_instance_init,
    .class_init    = pm9500_machine_class_init,
};

static void pm9500_machine_register_types(void)
{
    type_register_static(&pm9500_machine_info);
}

type_init(pm9500_machine_register_types)
