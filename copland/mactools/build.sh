#!/bin/bash
# Inside the Retro68 container: build src/<name>.c -> build/<name>.pef
set -e
cd /w/build
lib() {
    local n=$1; shift
    rm -f $n.o $n.xcoff $n.pef
    powerpc-apple-macos-gcc -O2 -Wall $SHIM_CFLAGS -I/w/src -c /w/src/$n.c -o $n.o
    powerpc-apple-macos-gcc -shared -nostdlib -Wl,-bexport:/w/src/$n.exp -Wl,-bnoentry \
        -o $n.xcoff $n.o -L/w/build/coplib "$@" -lgcc
    MakePEF $n.xcoff -o $n.pef
    echo built $n.pef
}
lib configscan -lCodeFragments -lOTUtilityLib -lOTGlobalLib -lOTClientContextLib -lPools
lib inetshim -lCodeFragments -lInterfaceLib
lib otclient -lCodeFragments
