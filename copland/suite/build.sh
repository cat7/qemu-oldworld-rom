#!/bin/bash
# Inside the Retro68 container: build suite/*.c -> build/suite/CTS.bin (MacBinary APPL)
#   docker exec retro68-copland bash /w/suite/build.sh
set -e
T=/Retro68-build/toolchain
mkdir -p /w/build/suite && cd /w/build/suite
for f in main core ot launch cfm; do
    powerpc-apple-macos-gcc -O2 -Wall -Wno-unused-variable -c /w/suite/$f.c -o $f.o
done
# no Copland link libraries: every OT call is resolved at run time,
# so the same binary runs on Copland and on Mac OS 8
powerpc-apple-macos-gcc -o cts.xcoff main.o core.o ot.o launch.o cfm.o
MakePEF cts.xcoff -o cts.pef
Rez -I $T/RIncludes /w/suite/cts.r -t APPL -c "CTS!" --data cts.pef -o CTS.bin
echo built CTS.bin
