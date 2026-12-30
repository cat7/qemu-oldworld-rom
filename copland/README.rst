==============================================
Copland D11E4 on the pm9500: tools and notes
==============================================

This folder holds the work to make applications run on the Mac OS 8
"Copland" developer release D11E4 on QEMU's ``-M pm9500`` (see the
top-level ``README.rst`` for the machine, building QEMU and booting
Copland). It lives on the ``copland`` branch next to the QEMU it was
tested with; the branch also has two debug-only QEMU commits marked
``(XXX)``.

Copland D11E4 is an unfinished system. Many applications that run on
Mac OS 8 fail on it in its system libraries. The scripts here patch those
libraries, and some applications, so that the applications run; the
porting notes explain each failure and fix.

Nothing from Apple, Microsoft or anyone else is included: no system
libraries, applications, ROMs, disk images or disassembly. The scripts
patch files you supply.

Status
======

On a Copland D11E4 disk with all patches below (tested December 2026):

=========================  ===============================================
Application                Result
=========================  ===============================================
SimpleText 1.3.1           runs, full menus
Note Pad, Scrapbook        run
Graphing Calculator        runs
SimpleSound                runs
Internet Explorer 4.01     starts, after a warning that the Text Encoding
                           Converter is missing (see RECIPE.rst, Office e.)
PowerPoint 98              opens a new presentation (after a QuickTime alert
                           from the Office Assistant)
Excel 98                   menus and toolbars (after the same alert); opening
                           and saving a worksheet not yet confirmed
Word 98                    stops at "The Visual Basic Editor could not be
                           loaded"
Find File 1.1.2            crashes in the 68k emulator
=========================  ===============================================

Networking: an Open Transport TCP/IP stack for Copland is in ``src/`` and
``app/`` (Netscape browses).

Contents
========

=====================  ====================================================
``COPLAND-PORTING.txt``  porting notes: every failure found, its cause, code
                       offsets, the fix and the test results
``RECIPE.rst``         building a working disk, step by step
``mactools/``          patch scripts (below), PEF / MacBinary / resource
                       helpers (``pefx``, ``pefedit``, ``macfrag``,
                       ``rsrcdcmp``, ``rcomp``, ``coplandscan`` ...), HFS
                       image helpers (``catfix``, ``hfsdates``, ``mkhfs``,
                       ``catdump`` ...), the OT TCP/IP build scripts
``suite/``             CTS, the test runner: a guest application plus the
                       host driver ``cts.py`` (see ``suite/README.txt``)
``src/``, ``app/``     the Open Transport TCP/IP port and its setup app
``watchdog/``          a watchdog extension used by the test runner
``gdb/``               gdb scripts and helpers for the pm9500 debug nub
=====================  ====================================================

What you need
=============

- QEMU built from this branch, and the ROMs listed in the top-level README.
- A Copland D11E4 installation on an HFS disk image, and the applications
  you want to run. Not included.
- Python 3 and hfsutils (``hmount``, ``hcopy``, ...).
- The Python package ``capstone`` for the disassembling tools (``pefx``,
  ``pefparse``); the patch scripts do not need it.
- gdb with Python support, for the scripts in ``gdb/``.
- For the C parts (CTS, TCP/IP, watchdog): the Retro68 PowerPC toolchain
  and Apple's MPW interfaces and libraries, which you supply. The build
  scripts run inside a Retro68 container that sees this folder as ``/w``
  (``docker exec retro68-copland bash /w/suite/build.sh``); output goes
  to ``build/``. Set the container up once, with Apple's MPW interfaces
  and libraries in ``InterfacesAndLibraries/`` (ignored by git)::

      docker run -d --name retro68-copland -w /w -v "$PWD":/w \
          --entrypoint sleep ghcr.io/autc04/retro68:latest infinity
      docker exec retro68-copland bash /Retro68-build/bin/interfaces-and-libraries.sh \
          /Retro68-build/toolchain /w/InterfacesAndLibraries

  The second step installs the headers into the container's toolchain;
  re-run it whenever the container is re-created. The four build scripts
  are ``suite/build.sh``, ``mactools/build.sh``, ``app/build.sh`` and
  ``watchdog/build.sh``.

Patching
========

Each patch script reads a file in MacBinary (``hcopy -m``) and writes the
patched file::

    python3 mactools/patch_getnewmbar.py MenusBundle.bin MenusBundle.patched.bin

It first checks the original bytes and refuses a file that differs (for
example one already patched). Library paths below are in ``Mac OS
Folder:System Libraries``.

=========================  ===========================  ===================================
Script                     File                         Fixes
=========================  ===========================  ===================================
``patch_kpool.py``         kernel globals + allocators  booting with more RAM
``patch_mixedmode.py``     ``68kEnvironment:MixedMode`` 68k/PPC calls through definition
                                                        procedures
``patch_processes.py``     ``Processes``                LaunchApplication of a running app
``patch_appleevents.py``   ``AppleEventsBundle:``       launch parameters
                           ``AppleEvents``
``patch_aesend.py``        ``AppleEventsBundle:``       AESend with no reply
                           ``AppleEventsLib``
``patch_osdispatch.py``    ``68kEnvironment:TrapTable`` _OSDispatch selector 0x55
                                                        (Note Pad, Scrapbook)
``patch_getnewmbar.py``    ``MenusBundle``              ResError after GetNewMBar
                                                        (SimpleText)
``patch_cfmsubdir.py``     ``CodeFragmentServer``       an application finds libraries in
                                                        its subfolder (Office)
``patch_cfmprocdepth.py``  ``CodeFragmentServer``       the same for libraries it loads
                                                        later by name
``patch_kernelidle.py``    ``KernelCore``               host CPU use of an idle guest
``patch_office98.py``      Office 98's ``Microsoft      Office-side workarounds
                           Office 98`` library
``patch_ie4.py``           Internet Explorer 4.01       its "IE Stubs" binder
=========================  ===========================  ===================================

Order: ``patch_cfmprocdepth.py`` must run after ``patch_cfmsubdir.py``
(it checks). The others patch different files and can run in any order.

Not done by a script (see the porting notes):

- Office 98 needs its own Microsoft Component Library 2.24 in System
  Libraries; Internet Explorer 4.01 installs 2.22 there, which crashes Word
  and Excel.
- Some applications have compressed resources that Copland cannot expand;
  ``mactools/rsrcdcmp.py`` expands them.

To build a whole working disk from a fresh install, in order, see
``RECIPE.rst``; ``mactools/coplandpatch.py`` applies all system-library
patches in one go and checks each result.

Writing to a Copland disk
-------------------------

After every hfsutils write to a Copland disk, run both::

    python3 mactools/hfsdates.py IMG 720 1996-10-10
    python3 mactools/catfix.py IMG 720 --fix

Copland rejects dates later than its own, and logs "invalid catalog entry"
for records hfsutils leaves with nonzero start-block fields. ``720`` is the
partition's start block on the disks used here. Write with a fresh
``hmount`` for each step, and keep a backup: Copland never sets the HFS
clean flag.

Testing
=======

``suite/cts.py`` boots QEMU headless with the disk as a snapshot, launches
applications and reports PASS, FAIL or a crash, with screenshots::

    python3 suite/cts.py run --groups none --no-watchdog --quit \
        --launch "Mac OS 8 Applications:SimpleText 1.3.1" "Mac OS 8 Applications:Note Pad"

``--launch`` takes all paths after one flag. A crash ends the run. See
``suite/README.txt``.

``cts.py`` finds QEMU in this tree (``build/qemu-system-ppc``) and its
QEMU firmware in ``pc-bios``. Point it at your own files with:

=====================  ====================================================
``COPLAND_DIR``        your work folder; disk images in
                       ``install-test/`` (``suite/suite.img`` = the Copland
                       disk under test, ``MacOS8.0-system.img`` = a second
                       disk, read-only)
``COPLAND_ROMS``       folder with ``pm9500.rom`` and ``ati_mach_gt.rom``
``COPLAND_QEMU``       a different ``qemu-system-ppc``
=====================  ====================================================

The PPC_BREAK debug aid on this branch logs registers and memory at guest
addresses without changing guest code::

    PPC_BREAK=0x735f942c PPC_BREAK_DUMP='r3:64;*r1+0x48:256' python3 suite/cts.py run ...

Caveats
=======

Some scripts still contain absolute paths of the machine they were written
on (``mactools/coplandscan.py``, the gdb scripts, a few image helpers);
edit the constants at their top. The porting notes mention the original
folder names (``copland-tcpip/tools`` is now ``mactools``).

License
=======

GNU General Public License, version 2 or later, as QEMU (see the top-level
``COPYING``).
