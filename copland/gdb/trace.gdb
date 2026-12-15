set pagination off
set confirm off
set architecture powerpc:common
target remote 127.0.0.1:1234
source /Users/hsp/src/claude-code/qemu-ppc-oldworld-rom/copland/gdb/trace.py
python run_forever()
