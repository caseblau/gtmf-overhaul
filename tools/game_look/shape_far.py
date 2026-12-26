#!/usr/bin/env python3
"""python3 shape_far.py <folder of a square> [...]        needs numpy, scipy and the NEW pha6.py (ready-15) beside it or on the path

Rewrites vars_map (1024 x 1024 bytes, one for 2 x 2 m) so that the game keeps the shape of water edges, ditches, banks,
trenches and shell holes when it draws the land from afar. The marks are set the way the game does it itself for shores
(basic_game 0xa2010): 32 on the line, and 32 in the middles of all larger squares the line runs through. Everything else stays.
The old file is kept once as vars_map...before_shape_far."""
import glob, os, shutil, struct, sys
import numpy as np
from scipy import ndimage as N
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pha6

BREAK, LEVEL, MARK = 0.14, 0.35, 32          # m: a line whose ground lies this far from the mean of 8 m; near a water edge; the game's mark


def one(d, name): return glob.glob(os.path.join(d, name + '.cell*'))[0]


def pyramid(m):
    """the points at which the game asks, for every larger triangle that holds a marked spot"""
    out = m.copy(); s = 2; q = m
    while s <= 1024:
        n = 1024 // s
        q = m.reshape(n, s, n, s).any((1, 3)); y, x = np.nonzero(q); y = y * s; x = x * s; h = s // 2
        for yy, xx in ((y + h, x + h), (y, x + h), (y + h, x), (y + h, x + s), (y + s, x + h)):
            out[np.minimum(yy, 1023), np.minimum(xx, 1023)] = True
        s *= 2
    return out


def lines(d):
    h = pha6.decode(one(d, 'hei_map'))[0] * (320 / 65535)
    b = h - N.uniform_filter(h, 17)
    m = np.abs(N.uniform_filter(b, 3)) > BREAK
    try:
        p = np.frombuffer(open(one(d, 'water_pal'), 'rb').read(), '<f4', 64, 16)
        w = open(one(d, 'water_levels'), 'rb').read(); k = int(len(w) ** .5)
        L = np.frombuffer(w, np.uint8).reshape(k, k) & 63; L = np.repeat(np.repeat(L, 4096 // k, 0), 4096 // k, 1)
        wet = (L > 0) & (h < p[L]); m |= wet ^ N.binary_erosion(wet, iterations=2); m |= N.binary_dilation(wet, iterations=2) ^ wet
    except IndexError:
        pass
    m = m.reshape(1024, 4, 1024, 4).any((1, 3))
    lab, n = N.label(m, np.ones((3, 3))); size = np.bincount(lab.ravel()); keep = size >= 6; keep[0] = False      # single bumps are no line
    return h, keep[lab]


def main():
    for d in sys.argv[1:]:
        f = one(d, 'vars_map'); old = f + '.before_shape_far'
        if not os.path.exists(old): shutil.copyfile(f, old)
        v = np.frombuffer(open(old, 'rb').read(), np.uint8).reshape(1024, 1024)
        m = lines(d)[1]; new = np.where(pyramid(m), np.maximum(v, MARK), v).astype(np.uint8)
        open(f, 'wb').write(new.tobytes())
        print(d, 'lines on %.1f %% of the ground, marks on %.1f %%' % (100 * m.mean(), 100 * (new != v).mean()), flush=True)


if __name__ == '__main__': main()
