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

- **Disks and CDs.** Every ``scsi-hd`` reports itself as a Seagate ST225N,
  which Drive Setup initializes, and every ``scsi-cd`` as an Apple CD-ROM
  drive (MATSHITA CD-ROM CR-8005), which Mac OS's CD driver requires.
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
  creates the ``Apple_MacOSPrep`` loader partition), install System 7.5.3,
  then run D11E4's "Install Mac OS".
- The installer's NVRAM Fixer adds a Caps Lock check to Open Firmware's
  boot command, so keep booting with the NVRAM file the install wrote.
- Hold Caps Lock for about 25 seconds from power-on
  (``sendkey caps_lock 25000`` in the monitor).
- The debug build traps into its low-level debugger on every assertion and
  waits for a host on the modem port. ``pm9500`` logs each such trap's
  message under ``-d guest_errors`` and carries on.

Installing Copland
------------------

You need the 9500 ROM, a System 7.5.3 CD image, the D11E4 release (its
folder holds "Install Mac OS" and the DR1 Drive Setup), the Mach64 GT
FCode ROM and the ROM of a Rage 128 Pro for the System 7.5.3 steps.

1. Make a blank disk (``qemu-img create -f raw copland.img 1G``). Start
   from a writable disk with System 7.5.3 or later that holds the D11E4
   folder (``helper.img``), with the blank disk attached and a 1996
   clock::

     ./qemu-system-ppc -M pm9500,nvram=nvram-9500.bin -m 64 -bios 9500.rom \
       -rtc base=1996-08-01 \
       -device ati-rage128-pro,bus=bandit@f2000000,addr=0xd,device-id=0x5046,romfile=ati_rage128pro_136_agp.rom \
       -drive if=none,id=helper,file=helper.img,format=raw \
       -device scsi-hd,drive=helper,bus=scsi.0,scsi-id=1 \
       -drive if=none,id=hd,file=copland.img,format=raw \
       -device scsi-hd,drive=hd,bus=scsi.0,scsi-id=0

2. Initialize ``copland.img`` with the DR1 Drive Setup from the D11E4
   folder, not the one on the CD. Don't run it while the machine is
   started from a CD or another locked volume: it saves its window
   position to the startup volume and hangs when it can't.
3. Attach the 7.5.3 CD (``-drive if=none,id=cd,file=7.5.3.iso,format=raw,media=cdrom``
   ``-device scsi-cd,drive=cd,bus=scsi.0,scsi-id=3``), start from it and
   install System 7.5.3 onto ``copland.img``.
4. Run D11E4's "Install Mac OS" onto the same disk. Its NVRAM Fixer
   writes the Caps Lock check into ``boot-command`` of
   ``nvram-9500.bin``; keep using that file. Shut down from the Finder.
5. Boot Copland with only ``copland.img``, a later 1996 date and the
   Mach64 GT card, and hold Caps Lock (in the monitor:
   ``sendkey caps_lock 25000``) right after starting::

     ./qemu-system-ppc -M pm9500,nvram=nvram-9500.bin -m 64 -bios 9500.rom \
       -rtc base=1996-10-05T12:00:00 \
       -device ati-mach64-gt,bus=bandit@f2000000,addr=0xd,device-id=0x4754,romfile=ati_mach_gt.rom \
       -drive if=none,id=hd,file=copland.img,format=raw \
       -device scsi-hd,drive=hd,bus=scsi.0,scsi-id=0

   The Finder appears after three to four minutes. Without Caps Lock the
   same disk starts System 7.5.3.

Always shut Copland down from the Finder: after a hard stop the boot volume
needs repairs Copland can't make, so keep a copy of the disk from right
after step 4. Don't keep the Chooser and AppleTalk Setup open together;
one of them stops responding (a Copland bug).

Known limits
============

- One CPU. POST shows 195 MHz for the 200 MHz part (the ROM's own speed
  table).
- The full Copland install on ``pm9500`` (steps 1-5) has not been run
  end to end yet; DR1 Drive Setup initializes the disk when the machine
  is started from a writable disk.
- The 53C94 answers an empty SCSI id at once instead of after the
  selection time-out.
- Open Firmware network boot is untested.
