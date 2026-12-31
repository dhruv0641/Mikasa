"""MIKASA fallback for reviewed, non-sensitive logs. Never changes the original."""
import argparse
import itertools
import sys
from pathlib import Path


def fold(lines):
    for line, group in itertools.groupby(lines):
        count = sum(1 for _ in group)
        marker = f"[x{count}] ".encode() if count > 1 else b""
        if len(marker) + len(line) < count * len(line):
            yield marker + line
        else:
            yield line * count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    with args.log.open("rb") as source:
        size = 0
        for block in fold(source):
            size += sys.stdout.buffer.write(block)
        print(f"Original {source.tell()} bytes, display {size} bytes", file=sys.stderr)
