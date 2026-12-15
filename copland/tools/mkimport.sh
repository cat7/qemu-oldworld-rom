#!/bin/bash
# Inside the Retro68 container: build lib<name>.a from each stub dir made by mkimport.py
# usage: mkimport.sh STUBROOT OUTDIR
set -e
for d in "$1"/*/; do
    n=$(basename "$d"); o=$(cat "$d/objname")
    ( cd "$d" && powerpc-apple-macos-as __stub.s -o __stub.o &&
      powerpc-apple-macos-gcc -shared -nostdlib -Wl,-bexport:__stub.exp -o "$o" __stub.o &&
      rm -f "$2/lib$n.a" && powerpc-apple-macos-ar cqs "$2/lib$n.a" "$o" ) || echo "FAILED $n"
done
