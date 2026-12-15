#!/usr/bin/env python3
"""Recursively delete an HFS folder on the currently hmount-ed volume.
usage: hrm_r.py ':Folder'   (path in Mac Roman, ':' separated)"""
import subprocess, sys

def ls(path):
    out = subprocess.run([b'hls', b'-1aF', path], capture_output=True, check=True).stdout
    return [l for l in out.split(b'\n') if l]

def rm(path):
    for e in ls(path):
        if e.endswith(b':'):
            rm(path + b':' + e[:-1])
        else:
            n = e.rstrip(b'*')  # hls -F marks applications with '*'
            sub = path + b':' + n
            r = subprocess.run([b'hdel', sub], capture_output=True)
            if r.returncode:
                subprocess.run([b'hdel', path + b':' + e], check=True)
    subprocess.run([b'hrmdir', path], check=True)

rm(sys.argv[1].encode('mac_roman'))
