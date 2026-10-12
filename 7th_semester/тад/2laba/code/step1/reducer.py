#!/usr/bin/env python3
import sys

current_key, total = None, 0


def emit(key, count):
    user, request = key.split(",", 1)
    print(f"{user}\t{request}\t{count}")


for line in sys.stdin:
    key, _, value = line.rstrip("\n").partition("\t")
    if key != current_key:
        if current_key is not None:
            emit(current_key, total)
        current_key, total = key, 0
    total += int(value)

if current_key is not None:
    emit(current_key, total)
