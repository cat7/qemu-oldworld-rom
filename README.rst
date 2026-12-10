==============================================
Power Macintosh 9500 for qemu-system-ppc
==============================================

This is a personal fork of QEMU. It adds the Power Macintosh 9500
(``-M pm9500``) to ``qemu-system-ppc``. The machine runs Apple's
7200/7500/8500/9500 ROM, System 7.5.3 and the Mac OS 8 "Copland"
developer release D11E4 to its Finder. It is an experiment and is not
meant for upstream QEMU.

QEMU as a whole is released under the GNU General Public License, version
2. For full licensing details, consult the LICENSE file.

The machine
===========

=====================  ======================================================
CPU                    PowerPC 604e, 200 MHz, 50 MHz bus, 12.5 MHz time base
Memory controller      Hammerhead; 64 MB default, 512 MB maximum (``-m``)
PCI                    two Bandit host bridges, six slots
I/O controller         Grand Central: interrupt controller, DBDMA, ESCC
                       serial ports A and B, Cuda (ADB, clock, power),
                       SWIM3 floppy, AWACS sound, MACE Ethernet, 53C94 and
                       MESH SCSI, Ethernet address PROM, NVRAM
Graphics               none built in; a PCI card with a Mac driver in its
                       ROM (card ROM needed)
=====================  ======================================================

The slots are A1-A3 on ``bandit@f2000000`` and B1-B3 on
``bandit@f4000000``, at IDSEL 13-15 (``addr=0xd`` to ``0xf``).

The SCSI buses are named:

==========  ==========================  ======================================
Bus         Controller                  Notes
==========  ==========================  ======================================
``scsi.0``  53C94 (Grand Central)       external, 5 MB/s
``scsi.1``  MESH (Grand Central)        internal, fast
==========  ==========================  ======================================

What you need
=============

- The 7200/7500/8500/9500 ROM, 4 MB (checksum ``9630C68B``). It is not
  included.
- The Mac ROM of a PCI video card: for Mac OS 7.5 to 9, for example an ATI
  Rage 128 Pro (``ati_rage128pro_136_agp.rom``); for Copland, the ATI
  Mach64 GT FCode ROM (``ati_mach_gt.rom``). They are not included.

Building
========

.. code-block:: shell

  mkdir build
  cd build
  ../configure --target-list=ppc-softmmu --enable-cocoa --enable-slirp
  make qemu-system-ppc

Only ``qemu-system-ppc`` is needed. ``--enable-cocoa`` is for macOS;
leave it out elsewhere.

Machine options
===============

``-M pm9500,option=value,...``

- ``nvram=FILE`` -- keeps the 8 KB NVRAM (Open Firmware settings) in
  ``FILE``, created if missing. Without it the NVRAM starts blank and is
  not saved.
- ``pll-cfg=N`` -- the 604e PLL strap (default $A).

Running Mac OS
==============

Put a Mac OS video card in a slot. Open Firmware runs a card's FCode only
when the card's PCI device id matches the id in its ROM, so give it the
ROM's id: ``0x5046`` for ``ati_rage128pro_136_agp.rom``:

.. code-block:: shell

  ./qemu-system-ppc -M pm9500,nvram=nvram-9500.bin -m 64 -bios 9500.rom \
    -device ati-rage128-pro,bus=bandit@f2000000,addr=0xd,device-id=0x5046,romfile=ati_rage128pro_136_agp.rom \
    -drive if=none,id=hd,file=disk.img,format=raw \
    -device scsi-hd,drive=hd,bus=scsi.0,scsi-id=0

System 7.5.3 installs and runs.

- **Disks and CDs.** Every ``scsi-hd`` reports itself as an Apple-shipped
  Quantum Fireball (QUANTUM FIREBALL_TM2110S, with Apple's vendor mode
  pages), which every Drive Setup initializes, and every ``scsi-cd`` as an
  Apple CD-ROM drive (MATSHITA CD-ROM CR-8005), which Mac OS's CD driver
  requires.
- **CPU speed.** Mac OS times its delay loops in a short VIA Timer 2 window;
  the calibration governor paces the CPU inside that window, so no
  ``-icount`` is needed.

Copland
=======

The machine boots the Mac OS 8 "Copland" developer release D11E4 to its
Finder. For Copland:

- Use an ATI Mach64 card with the Mach64 GT FCode ROM, as the 9500
  shipped with: ``-device ati-mach64-gt,bus=bandit@f2000000,addr=0xd,
  device-id=0x4754,romfile=ati_mach_gt.rom``. The Rage 128's 1999 driver
  imports LowMem, which a Copland driver cannot load, and I/O setup fails.
- Keep the guest clock in 1996 (``-rtc base=1996-08-01``) for the install
  and every boot, with a later date at each boot than at the install.
  Copland rejects files dated 2026.
- Initialize the disk with the DR1 Drive Setup that comes with D11E4 (it
  creates the ``Apple_MacOSPrep`` loader partition), install System 7.5.3
  on it, then run D11E4's "Install Mac OS"; the installer needs 7.5.3 on
  the target disk.
- The installer's NVRAM Fixer adds a Caps Lock check to Open Firmware's
  boot command, so keep booting with the NVRAM file the install wrote.
  Keep a copy of that file too, and pass it as
  ``-M pm9500,copland-nvram=copland-nvram.bin``: whenever the boot script
  is missing from the NVRAM (Mac OS set Open Firmware's variables back to
  their defaults, or a second install left none), the machine copies that
  file's Open Firmware partition in at start and at each reset.
  The check boots the first disk with an ``Apple_MacOSPrep`` partition it
  finds, probing SCSI IDs 6 down to 0: attach no other disk with one.
- Hold Caps Lock for about 25 seconds from power-on
  (``sendkey caps_lock 25000`` in the monitor).
- The debug build traps into its low-level debugger on every assertion and
  waits for a host on the modem port. ``pm9500`` logs each such trap's
  message under ``-d guest_errors`` and carries on.

Installing Copland
------------------

You need the 9500 ROM, the Mac OS 8.0 and System 7.5.3 CD images, the
D11E4 release (its folder holds "Install Mac OS" and the DR1 Drive Setup)
on a disk image or other volume you can copy from, the Mach64 GT FCode ROM
and the ROM of a Rage 128 Pro for the classic Mac OS steps. Keep the disks
at the same SCSI IDs throughout.

1. Make two blank disks: a system disk (``qemu-img create -f raw
   system.img 2G``) and the Copland disk (``copland.img``, 1G). Start from
   the Mac OS 8.0 CD with both attached and a 1996 clock::

     ./qemu-system-ppc -M pm9500,nvram=nvram-9500.bin -m 64 -bios 9500.rom \
       -rtc base=1996-08-01 \
       -device ati-rage128-pro,bus=bandit@f2000000,addr=0xd,device-id=0x5046,romfile=ati_rage128pro_136_agp.rom \
       -drive if=none,id=sys,file=system.img,format=raw \
       -device scsi-hd,drive=sys,bus=scsi.0,scsi-id=0 \
       -drive if=none,id=hd,file=copland.img,format=raw \
       -device scsi-hd,drive=hd,bus=scsi.0,scsi-id=1 \
       -drive if=none,id=cd,file=8.0.iso,format=raw,media=cdrom \
       -device scsi-cd,drive=cd,bus=scsi.0,scsi-id=3

   Initialize ``system.img`` with the CD's Drive Setup and install Mac
   OS 8.0 onto it. Don't use the 7.5.3 CD's Drive Setup: it hangs when the
   machine is started from a CD or another locked volume.
2. Start from ``system.img`` and copy the D11E4 folder onto it. Initialize
   ``copland.img`` with the DR1 Drive Setup from that folder.
3. With the 7.5.3 CD attached instead of the 8.0 CD, install System 7.5.3
   onto ``copland.img``, then run D11E4's "Install Mac OS" onto it. Its
   NVRAM Fixer writes the Caps Lock check into ``boot-command`` of
   ``nvram-9500.bin``; keep using that file, and keep a copy of it as
   ``copland-nvram.bin``. Restart when it asks, and stop the machine when
   the screen goes black.
4. Boot Copland with the CD removed, a later 1996 date and the Mach64 GT
   card, and hold Caps Lock (in the monitor: ``sendkey caps_lock 25000``)
   right after starting::

     ./qemu-system-ppc -M pm9500,nvram=nvram-9500.bin,copland-nvram=copland-nvram.bin \
       -m 64 -bios 9500.rom -rtc base=1996-10-05T12:00:00 \
       -device ati-mach64-gt,bus=bandit@f2000000,addr=0xd,device-id=0x4754,romfile=ati_mach_gt.rom \
       -drive if=none,id=sys,file=system.img,format=raw \
       -device scsi-hd,drive=sys,bus=scsi.0,scsi-id=0 \
       -drive if=none,id=hd,file=copland.img,format=raw \
       -device scsi-hd,drive=hd,bus=scsi.0,scsi-id=1

   The Finder appears after three to four minutes. Without Caps Lock the
   machine starts classic Mac OS.

Always shut Copland down from the Finder: after a hard stop the boot volume
needs repairs Copland can't make, so keep a copy of the disk from right
after step 3. Don't keep the Chooser and AppleTalk Setup open together;
one of them stops responding (a Copland bug).

Known limits
============

- One CPU. POST shows 195 MHz for the 200 MHz part (the ROM's own speed
  table).
- The 53C94 answers an empty SCSI id at once instead of after the
  selection time-out.
- Open Firmware network boot is untested.
