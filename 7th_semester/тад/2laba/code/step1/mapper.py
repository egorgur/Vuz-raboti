#!/usr/bin/env python3
import sys

for line in sys.stdin:
    parts = line.split()
    if len(parts) < 7:
        continue
    user, method, path = parts[2], parts[4], parts[5]
    print(f"{user},{method} {path}\t1")
