#!/bin/bash
# Inside the Retro68 container: build watchdog/watchdog.c -> build/watchdog/Watchdog.bin (MacBinary)
set -e
T=/Retro68-build/toolchain
mkdir -p /w/build/watchdog && cd /w/build/watchdog
powerpc-apple-macos-gcc -O2 -Wall $WDOG_CFLAGS -c /w/watchdog/watchdog.c -o watchdog.o
# Copland libraries first, so their KillProcess etc. win over InterfaceLib's
powerpc-apple-macos-gcc -o watchdog.xcoff watchdog.o -L/w/build/coplib \
    -lProcessesPreemptive -lKernel -lDriverServicesLib -lDebuggerSupport
MakePEF watchdog.xcoff -o watchdog.pef
Rez -I $T/RIncludes /w/watchdog/watchdog.r -t APPL -c "Wdog" --data watchdog.pef -o Watchdog.bin
echo built Watchdog.bin
# test program that hangs the cooperative world
powerpc-apple-macos-gcc -O2 -Wall -c /w/watchdog/hog.c -o hog.o
powerpc-apple-macos-gcc -o hog.xcoff hog.o
MakePEF hog.xcoff -o hog.pef
Rez -I $T/RIncludes /w/watchdog/hog.r -t APPL -c "Hog!" --data hog.pef -o Hog.bin
echo built Hog.bin
