#!/usr/bin/env python3
import sys

TOP = 4

for i, line in enumerate(sys.stdin):
    if i == TOP:
        break
    _, user, request, count = line.rstrip("\n").split("\t")
    print(f"{user}\t{request}\t{count}")

for _ in sys.stdin:
    pass
