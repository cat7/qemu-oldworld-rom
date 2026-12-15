#!/bin/bash
# Inside the Retro68 container: build app/tcpipsetup.c -> build/app/TCPIPSetup.bin (MacBinary)
set -e
T=/Retro68-build/toolchain
mkdir -p /w/build/app && cd /w/build/app
powerpc-apple-macos-gcc -O2 -Wall -c /w/app/tcpipsetup.c -o tcpipsetup.o
powerpc-apple-macos-gcc -o tcpipsetup.xcoff tcpipsetup.o
MakePEF tcpipsetup.xcoff -o tcpipsetup.pef
Rez -I $T/RIncludes -DCFRAG_NAME='"TCP/IP Setup"' $T/RIncludes/RetroPPCAPPL.r /w/app/tcpipsetup.r \
    -t "${APP_TYPE:-APPL}" -c "ztcs" --data tcpipsetup.pef -o TCPIPSetup.bin
echo built TCPIPSetup.bin
