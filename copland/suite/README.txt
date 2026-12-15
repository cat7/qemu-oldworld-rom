Copland test suite (CTS)
========================

Runs unattended on the host: no GUI, no clicking.  One boot takes about 45 s.

Build the guest app (Retro68 container):
    docker exec retro68-copland bash /w/suite/build.sh      -> build/suite/CTS.bin

Make the suite disk once (a copy of the test copy, CTS in Startup Items):
    python3 suite/cts.py prepare [--from IMG]

Run:
    python3 suite/cts.py run                      all groups, one boot
    python3 suite/cts.py run -n 20 --groups ot    20 boots, catches timing-dependent failures
    python3 suite/cts.py run --dns example.com    also the DNS tests (needs Internet)
    python3 suite/cts.py run --app X.bin          also start app X at boot (smoke test)
    python3 suite/cts.py run --show               watch the screen
Runs boot with snapshot=on: the suite disk never changes.  Results:
    install-test/suite/runs/<time>/summary.txt
    install-test/suite/runs/<time>/<n>/{qemu.log,net.pcap,screen.png,results.json}

Apps (smoke test):
    python3 suite/cts.py add "IMG:Folder"          copy a folder (or file) from any HFS
                                                  image, e.g. a .toast CD, onto the suite disk
                                                  (default into Mac OS 8 Applications)
    python3 suite/cts.py run --groups core --wait 90 \
        --launch "Mac OS 8 Applications:Microsoft Office 98:Microsoft Word" ...
starts the Watchdog, then each app in order; an app passes if it still runs
after --wait s.  A screenshot of each is saved as shot-NN-<app>.png.
Office 98 example: suite disk has Mac OS 8 Applications:Microsoft Office 98
(cts.py add ".../Microsoft Office 98.toast:Microsoft Office 98").

What does an app need?
    python3 suite/cts.py exports                  export list of the Copland disk (once)
    python3 suite/cts.py imports APP.bin          or IMG:Folder:Sub:App, or IMG:Folder
                                                  (every file below; the folder's own
                                                  libraries count as available; -v: all)
lists every PowerPC import per library and what Copland lacks.

Adding tests: a group is a C file with group_<name>(); report with
cts_begin/cts_pass/cts_fail/cts_info (cts.h), resolve system calls with
cts_sym() so a missing export is a result, not a launch failure.  Register the
group in main.c and build.sh.

Groups now: core (Gestalt, ticks, Memory Manager, resources, files),
ot (Open Transport TCP sync/async, DNS, repeat, endpoint churn).
Planned: reference runs on Mac OS 8 (same app, MacOS8.0-system.img), QuickDraw
pictures/patterns, threads, CFM.
