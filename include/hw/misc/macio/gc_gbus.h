/*
 * Grand Central generic bus devices: Ethernet address PROM, board
 * register and NVRAM
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef HW_MISC_MACIO_GC_GBUS_H
#define HW_MISC_MACIO_GC_GBUS_H

#include "hw/core/sysbus.h"
#include "net/net.h"
#include "qom/object.h"

#define TYPE_GC_GBUS "grand-central-gbus"
OBJECT_DECLARE_SIMPLE_TYPE(GCGBusState, GC_GBUS)

/* the window starts at Grand Central +0x19000 */
#define GC_GBUS_OFFSET      0x19000
#define GC_GBUS_SIZE        0x7000

#define GC_NVRAM_SIZE       0x2000

/* Open Firmware's partition of the NVRAM */
#define GC_NVRAM_OF_OFFSET  0x1800
#define GC_NVRAM_OF_SIZE    0x800

struct GCGBusState {
    SysBusDevice parent_obj;

    MemoryRegion mem;

    MACAddr macaddr;
    uint8_t eprom[16];

    /* NVRAM */
    char *nvram_file;
    char *of_template_file;
    bool have_of_template;
    uint8_t of_template[GC_NVRAM_OF_SIZE];
    int nvram_fd;
    uint8_t nvram_bank;
    uint8_t nvram[GC_NVRAM_SIZE];
};

#endif
