#!/usr/bin/env python3
"""python3 fix_height_curves.py [--undo] <file or folder>...      hei_map.* files or finished *.polypack2 squares

Repairs the heights (hei_map, format PHA6) that our tools/pha6.py wrote before 26 December 2026.
Every 4 x 4 tile names one of 64 height curves. The table of the 64 curves begins at byte 0x30 of the file; pha6.py
took it to begin at 0x40 and called the first curve number 63. So the game read every tile with the curve before the
right one. Cure: number + 1 (63 becomes 0). Nothing else changes, sizes and places stay, so a finished square is
repaired where it lies (one 8 MB part and its checksum), without packing it again.
Files of the game itself and files already repaired are recognised and left alone.
"""
import os
import struct
import sys

import numpy as np

OLD = {0, 3, 13, 24, 36, 40, 52, 63}            # the only numbers our tools ever wrote
NEW = {(p + 1) % 64 for p in OLD}
START = 0x30 + 64 * 16


def repair(b, undo=False):
    """(new bytes or None, what was found)"""
    if b[:4] != b'AZHP' or b[8:12] != b'PHA6' or b[0x20:0x24] != b'\x40\0\0\0':
        return None, 'not a height file of this kind'
    d = np.frombuffer(b, '<u8', offset=START)
    p = (d >> np.uint64(26)) & np.uint64(63)
    have = set(np.unique(p).tolist())
    if have <= {0}:
        return None, 'only curve 0: cannot tell, left alone'
    if have <= (OLD if undo else NEW):
        return None, 'already done'
    if not have <= (NEW if undo else OLD):
        return None, f'left alone, {len(have)} kinds of curve: not written by us'
    q = (p + np.uint64(63 if undo else 1)) & np.uint64(63)
    e = (d & ~np.uint64(63 << 26)) | (q << np.uint64(26))
    return b[:START] + e.astype('<u8').tobytes(), 'repaired'


def total(b):
    return int(np.frombuffer(b, np.uint8).sum(dtype=np.uint64)) % 2**32


def pack(path, undo):
    with open(path, 'r+b') as f:
        head = f.read(12)
        if head[:4] != b'AZP3':
            return 'not a pack'
        n, nb = struct.unpack_from('<II', head, 4)
        f.seek(0x40 + nb * 8)
        table = f.read(n * 0x80)
        for i in range(n):
            _, check, off, size = struct.unpack_from('<IIQQ', table, i * 0x80)
            if table[i * 0x80 + 32:i * 0x80 + 64].split(b'\0')[0] != b'hei_map':
                continue
            f.seek(off)
            b = f.read(size)
            new, say = repair(b, undo)
            if new is None:
                return say
            if total(b) != check or len(new) != size:
                return 'LEFT ALONE: checksum of the old part is not as expected'
            f.seek(off)
            f.write(new)
            f.seek(0x40 + nb * 8 + i * 0x80 + 4)
            f.write(struct.pack('<I', total(new)))
            return say
    return 'no hei_map inside'


def single(path, undo):
    with open(path, 'rb') as f:
        new, say = repair(f.read(), undo)
    if new is not None:
        with open(path + '.tmp', 'wb') as f:
            f.write(new)
        os.replace(path + '.tmp', path)
    return say


def main():
    undo = '--undo' in sys.argv
    for t in [x for x in sys.argv[1:] if x != '--undo']:
        files = [t] if os.path.isfile(t) else sorted(
            os.path.join(r, n) for r, _, ns in os.walk(t) for n in ns
            if (n.startswith('hei_map') and not n.endswith('.tmp')) or n.endswith('.polypack2'))
        for f in files:
            print(f, (pack if f.endswith('.polypack2') else single)(f, undo), flush=True)


if __name__ == '__main__':
    main()
