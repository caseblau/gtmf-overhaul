"""the noise of tools/texsynth.py (gnoise), as tools/relief.py laid it on the heights: 1 m, doubled to half metres, softened"""
import numpy as np
from scipy import ndimage as N


def _hash(a, b, c):
    h = ((a * 73856093) ^ (b * 19349663) ^ (int(c) * 83492791)) & 0xffffffff; h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
    return (h ^ (h >> 16)) & 0xffffffff


def noise(origin, scale=2., salt=902):
    ox, oy = origin; yy, xx = np.mgrid[0:2048, 0:2048]; gy = (yy + oy) / scale; gx = (xx + ox) / scale
    gy, gx = .7986 * gy - .6018 * gx, .6018 * gy + .7986 * gx; y0 = np.floor(gy); x0 = np.floor(gx); ty = (gy - y0).astype(np.float32); tx = (gx - x0).astype(np.float32); y0 = y0.astype(np.int64); x0 = x0.astype(np.int64)
    f = lambda a, b: (_hash(y0 + a, x0 + b, salt) / 2 ** 32 * 2 - 1).astype(np.float32); ty = ty * ty * (3 - 2 * ty); tx = tx * tx * (3 - 2 * tx)
    n = f(0, 0) * (1 - ty) * (1 - tx) + f(0, 1) * (1 - ty) * tx + f(1, 0) * ty * (1 - tx) + f(1, 1) * ty * tx
    return N.uniform_filter(np.repeat(np.repeat(n, 2, 0), 2, 1), 3)
