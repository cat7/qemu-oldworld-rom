=====================================
Building a working Copland D11E4 disk
=====================================

From a fresh Copland D11E4 install to a disk on which the applications in
``README.rst`` run as described there. The steps are in the order they
must be done. Each says what it changes, and whether it is checked
(**verified**: reproduced from a fresh install and compared with the
reference disk, byte for byte) or only **recorded** (done by hand during
the port; the porting notes have the details).

Commands run from this folder (``copland/``). ``IMG`` is the Copland disk
image and ``720`` its HFS partition's first block (use the number for your
disk). Back up ``IMG`` before every step, and never write to a disk a QEMU
is using.

Writing files to the disk
=========================

Every hfsutils write to a Copland disk must be followed by ``hfsdates``
(Copland rejects dates after its own) and ``catfix`` (Copland rejects
catalog records with start-block fields set, which hfsutils leaves). This
shell function does a write and both repairs; the steps below use it::

    export HOME=$PWD/.hfshome   # private hfsutils state (hmount remembers the volume)
    mkdir -p "$HOME"
    put() {   # put FILE.bin "Mac:Path:Name"   (FILE.bin in MacBinary)
        hmount "$IMG" >/dev/null && hdel "untitled:$2" 2>/dev/null
        hcopy -m "$1" "untitled:$2"; humount
        python3 mactools/hfsdates.py "$IMG" 720 1996-10-10
        python3 mactools/catfix.py "$IMG" 720 --fix
    }
    get() {   # get "Mac:Path:Name" FILE.bin
        hmount "$IMG" >/dev/null && hcopy -m "untitled:$1" "$2"; humount
    }

``untitled`` is the volume name D11E4's installer gives the disk. Paths are
absolute from the volume root; a path starting with ``:`` would be relative
to hfsutils' current folder.

1. Install Copland
==================

Follow "Installing Copland" in the top-level ``README.rst`` (the Mac OS 8.0
system disk, System 7.5.3 then D11E4's "Install Mac OS"). Keep a copy of
the disk right after the install: it is also the source for step 2.

So that Restart stays in Copland (D11E4's NVRAM Fixer otherwise needs Caps
Lock at every start)::

    python3 mactools/copland-default.py nvram-9500.bin
    python3 mactools/copland-default.py copland-nvram.bin

*Recorded.*

2. Build the host-side parts
============================

a. Copland's libraries, for linking and for the TCP/IP package: copy from
   the fresh disk's ``Mac OS Folder:System Libraries`` (with ``get``) into
   ``maclibs/``, as ``NAME.bin``: CodeFragments, Debugger, Devices,
   DriverServicesLib, DriverSupport, ENET, EnetPDM, EthernetPCIBuiltIn,
   FileManager, Folders, Gestalt, ILB, InterfaceLib, Interrupts, Kernel,
   LowMem, MemAllocators, Memory, NameRegistryLib, OTSerialDriver,
   OpenTptAppleTalkLib, OpenTransportLib, Pools, Resources,
   Synchronization, TextUtils, Timing.

b. Open Transport 1.2's TCP/IP stack (from a Mac OS 7.6 / OT 1.2 install):
   its ``OpenTptInternetLib`` as ``maclibs/ot12_OpenTptInternetLib.bin``.

c. The Retro68 container (``README.rst``, "What you need"), then link
   stubs for the Copland libraries and the C parts::

       for f in maclibs/*.bin; do python3 mactools/mkimport.py "$f" build/stubs; done
       docker exec retro68-copland bash /w/mactools/mkimport.sh /w/build/stubs /w/build/coplib
       for s in mactools suite app watchdog; do
           docker exec retro68-copland bash /w/$s/build.sh
       done

d. The TCP/IP package::

       python3 mactools/buildpkg.py

   writes ``out/OpenTptInternetLib.bin``, ``out/OpenTransportLib.bin``,
   ``out/Gestalt.bin`` ('otan' answers TCP/IP present),
   ``out/TCPIP_Preferences.bin`` and ``out/TCPIP_Setup.bin``.

*Verified:* rebuilt from this tree, the package files are identical to the
reference disk's, and the compiled code of every C part is identical to the
previous builds (MacBinary headers differ only in their dates).

3. Install TCP/IP
=================

::

    L="Mac OS Folder:System Libraries"
    put out/OpenTptInternetLib.bin "$L:OpenTptInternetLib"
    put out/OpenTransportLib.bin   "$L:OpenTransportLib"
    put out/Gestalt.bin            "$L:Gestalt"
    put out/TCPIP_Preferences.bin  "Mac OS Folder:Preferences:TCP/IP Preferences"
    put out/TCPIP_Setup.bin        "Mac OS Folder:Apple Menu Items:TCP/IP Setup"

The preferences are set for QEMU's user networking (10.0.2.15/24, router
10.0.2.2, DNS 10.0.2.3); "TCP/IP Setup" in the Apple menu changes them.
*Recorded* (the files themselves are verified in step 2).

4. Patch the system libraries
=============================

::

    python3 mactools/coplandpatch.py "$IMG"            # what is still to do
    python3 mactools/coplandpatch.py "$IMG" --apply

Ten patches to nine libraries in ``Mac OS Folder:System Libraries``, in
order: kernel memory pool (``MemAllocatorGlobals``, ``MemAllocators``),
``68kEnvironment:MixedMode``, ``AppleEventsBundle:AppleEvents``,
``AppleEventsBundle:AppleEventsLib``, ``Processes``,
``68kEnvironment:TrapTable``, ``MenusBundle``, ``CodeFragmentServer``
(two stages), ``Resources`` (applications can be opened again). Each
library is recognized by its hash: an original is patched, the result
checked against the known patched file, written and read back; a patched
one is left alone; any other version is reported and not touched. With
the kernel pool patch Copland boots with more than ~85 MB (tested up to
512 MB).

*Verified:* applied to a fresh install, the libraries of the first nine
patches are identical to the reference disk's (both forks), and a second
run changes nothing.

5. Watchdog
===========

::

    put build/watchdog/Watchdog.bin "Mac OS 8 Applications:Watchdog"

Switches Copland's low-level debugger off, so a crashing application is
closed instead of freezing the machine, and force-quits an application
that hangs everything for 20 s. Start it after booting.
*Recorded.*

6. Applications
===============

Everything here is *recorded*. Copy applications in with
``mactools/hfscopy.py`` (from another HFS image, e.g. a CD image) or
``put``; then run step 4's state check again: it should still say "done"
for everything.

Compressed applications
-----------------------

Copland cannot expand compressed resources. For applications that use
``dcmp`` 0 (Graphing Calculator, Script Editor)::

    get "System Folder:Apple Menu Items:Graphing Calculator" gc.bin
    python3 mactools/rsrcdcmp.py gc.bin gc-expanded.bin
    put gc-expanded.bin "System Folder:Apple Menu Items:Graphing Calculator"

``rsrcdcmp.py --check FILE.bin`` lists what is compressed. ``dcmp`` 3 (the
D11E4 disk's own SimpleText, Desktop Patterns) is not supported: use
SimpleText 1.3.1 from the QuickTime 2.5 disk instead (on the ClarisWorks
5 CD), in ``Mac OS 8 Applications``.

Internet Explorer 4.01
----------------------

Install IE 4.01 on the Mac OS 8 system disk with its installer, then copy
to the Copland disk:

- the folder ``Internet Explorer 4.01 Folder`` into ``Mac OS 8
  Applications``;
- the libraries of ``Extensions:MS Library Folder`` (MS C++ Library,
  MS Configuration Lib, MS Container Lib, MS Favorites Library, MS Font
  Embed Library, MS Internet Library, MS JScript, MS Parser Library, MS
  Preferences Library, MS Variant Lib, Microsoft Component Library) into
  ``Mac OS Folder:System Libraries`` (Copland finds shared libraries only
  there);
- ``Internet Config Extension`` into ``Mac OS Folder:Extensions``, and the
  ``MS Preference Panels`` folder into ``Mac OS Folder``.

``hfsdiff.py`` between the system disk before and after the installer shows
everything it added.

Then patch the application (its run-time binder keeps a pointer that is
only valid during its init routine)::

    A="Mac OS 8 Applications:Internet Explorer 4.01 Folder:Internet Explorer 4.01"
    get "$A" ie.bin && python3 mactools/patch_ie4.py ie.bin ie-patched.bin && put ie-patched.bin "$A"

IE browses plain-HTTP sites. Its history sidebar can damage its heap (open
problem).

Microsoft Office 98
-------------------

Install after IE (Office needs its own, newer Component Library).

a. Copy the folder ``Microsoft Office 98`` from the CD into ``Mac OS 8
   Applications``, and the CD's ``Office Custom Install:Installer Files:``
   ``Microsoft OLE Automation``, ``Microsoft OLE Library`` and ``Microsoft
   Structured Storage`` into ``Mac OS Folder:Extensions``.

b. Patch the Office library and point each application's "Office Folder"
   alias at this disk::

       O="Mac OS 8 Applications:Microsoft Office 98"
       get "$O:Office:Microsoft Office 98" mso.bin
       python3 mactools/patch_office98.py mso.bin mso-patched.bin
       put mso-patched.bin "$O:Office:Microsoft Office 98"
       for app in "Microsoft Word" "Microsoft Excel" "Microsoft PowerPoint"; do
           get "$O:$app" app.bin
           python3 mactools/fix_office_alias.py "$IMG" 720 app.bin app-fixed.bin "$O:Office"
           put app-fixed.bin "$O:$app"
       done

c. Fonts: Copland's ``GetResource('FOND')`` does not see the Fonts folder,
   and Office crashes building its font cache. Copy the families into the
   System file::

       get "Mac OS Folder:System" sys.bin
       get "Mac OS Folder:Preferences:FONDShadow" fs.bin
       python3 mactools/fondsync.py sys.bin fs.bin sys-fonds.bin
       put sys-fonds.bin "Mac OS Folder:System"

   Run it again after adding fonts.

d. Start Word once and complete "Microsoft Office First Run" (name and
   organization; it personalizes the Office library and copies Microsoft's
   shared libraries into ``Mac OS Folder:Extensions``). Then start Excel
   and let "Configuring Office Components" finish (it starts the other
   applications once). Both need the keyboard: run the machine in a window.

e. Remove the ``Text Encoding Converter`` that First Run put in ``Mac OS
   Folder:Extensions`` (keep a copy): under Copland it fails to load, and
   with it IE's MS Parser Library, which imports it weakly ("An error
   occurred loading the MS Parser Library"). Without it IE starts, with a
   "Text Encoding Converter has not been found" warning that can be turned
   off; PowerPoint and Excel are unchanged::

       get "Mac OS Folder:Extensions:Text Encoding Converter" tec.bin
       hmount "$IMG" >/dev/null && hdel "untitled:Mac OS Folder:Extensions:Text Encoding Converter"; humount
       python3 mactools/hfsdates.py "$IMG" 720 1996-10-10
       python3 mactools/catfix.py "$IMG" 720 --fix

f. Replace IE's Component Library (2.22) with Office's (2.24): Word and
   Excel crash on the older one::

       get "Mac OS Folder:Extensions:Microsoft Component Library" mcl.bin
       put mcl.bin "Mac OS Folder:System Libraries:Microsoft Component Library"

   IE 4.01 works with 2.24 (same exports).

Result: PowerPoint opens a new presentation and Excel shows its menus and
toolbars, after a "QuickTime is not installed" alert from the Office
Assistant (press Return: its OK button ignores the mouse). Word stops at
"The Visual Basic Editor could not be loaded".

7. Check
========

::

    python3 mactools/coplandpatch.py "$IMG"                     # all "done"
    python3 mactools/hfsdiff.py REFERENCE.img 720 "$IMG" 720    # what differs

``hfsdiff.py`` compares two disks file by file (both forks, by content).
Expect differences in ``Mac OS Folder:VM Files`` (swap files), the Desktop
database, preferences and resource forks Copland itself rewrites (fonts,
Finder, System).

For the test runner, make a suite disk from the result (CTS in Startup
Items) and run it: see ``suite/README.txt``::

    python3 suite/cts.py prepare --from "$IMG"
    python3 suite/cts.py run --groups none --quit --launch \
        "Mac OS 8 Applications:SimpleText 1.3.1" "System Folder:Apple Menu Items:Note Pad"
