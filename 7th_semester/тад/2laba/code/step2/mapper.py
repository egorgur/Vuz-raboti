#!/usr/bin/env python3
import sys

MAX = 10 ** 12

for line in sys.stdin:
    parts = line.rstrip("\n").split("\t")
    if len(parts) != 3:
        continue
    user, request, count = parts
    print(f"{MAX - int(count):012d}\t{user}\t{request}\t{count}")
