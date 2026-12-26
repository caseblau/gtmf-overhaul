#!/usr/bin/env python3
"""python3 game_relief.py <folder with squares> <folder for the result> [<square> ...]       numpy and scipy; August and January

Gives open land the fine shape the game's own land has. Reads hei_map, mat_map, det_map, obj_quads (and water_levels, water_pal if there),
writes hei_map and nor_map. Hills, hollows, banks, ditches, trenches, shell holes, water and the ground under houses stay.
Heights must be repaired (ready-15) first; run BEFORE roads, brooks, trenches, pads and vars_map are redone.

1. Humps out. tools/relief.py put a noise on a 2 m lattice (up to 21 cm) on all land: soft humps of about 3 m, like a golf ball. The noise is
   calculated again and taken off with the strength it really has at each place (measured in windows of 16 m), so nothing else is smoothed.
2. Grit in. Half-metre roughness by kind of ground, as measured in the game's flattest square (Petropolye): grass 6 cm, ploughed 11.
3. Rows. On fields the drawn rows of the ground picture (det_map) get a height: pale rows stand higher. No rows are invented."""
import os, re, struct, sys
import numpy as np
from scipy import ndimage as N
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import atf1, pha6

M = 320 / 65535
#        grass marsh black clay stone sand field f_green      worn  left  forest leaves trench ploughed;  cm of roughness under 1 m
GRIT = {0: 6, 1: 5, 2: 6, 3: 8, 4: 0, 5: 4.5, 6: 8, 7: 8, 8: 6, 9: 0, 10: 2.5, 11: 0, 12: 8, 13: 9, 14: 0, 15: 11}
ROWS = {6: 5, 7: 5, 15: 8}                    # cm (standard deviation) of the rows on fields
CURVES = [0, 63, 52, 24, 36, 40, 3, 13]


def white(ox, oy, salt):
    """one number in 0..1 for every half metre of the whole map, the same whichever square asks"""
    y = (np.arange(4096, dtype=np.uint64) + np.uint64(2 * oy))[:, None]; x = (np.arange(4096, dtype=np.uint64) + np.uint64(2 * ox))[None]
    h = (y * np.uint64(0x9E3779B97F4A7C15)) ^ (x * np.uint64(0xC2B2AE3D27D4EB4F)) ^ np.uint64(salt * 0x165667B1)
    h ^= h >> np.uint64(30); h *= np.uint64(0xBF58476D1CE4E5B9); h ^= h >> np.uint64(27); h *= np.uint64(0x94D049BB133111EB); h ^= h >> np.uint64(31)
    return (h >> np.uint64(40)).astype(np.float32) / 2 ** 24


def up(a): return np.repeat(np.repeat(a, 2, 0), 2, 1)


def rows(L):
    """the drawn rows of the ground picture: (strength in units of their own spread, how clearly they are rows 0..1), 1 m"""
    b = L - N.uniform_filter(L, 9); b /= np.sqrt(N.uniform_filter(b * b, 25)) + 4
    p = np.pad(b, 32, 'reflect'); F = np.fft.rfft2(p); fy = np.fft.fftfreq(p.shape[0])[:, None]; fx = np.fft.rfftfreq(p.shape[1])[None]; best = None
    for k in range(16):
        a = np.pi * k / 16; along = fx * np.cos(a) + fy * np.sin(a); r = np.fft.irfft2(F * np.exp(-2 * (np.pi * along * 5) ** 2), p.shape)[32:-32, 32:-32].astype(np.float32)
        e = N.uniform_filter(r * r, 25)
        if best is None: best, val = e, r
        else: q = e > best; val = np.where(q, r, val); best = np.maximum(best, e)
    return val, np.clip((best - .2) / .15, 0, 1)


def square(src, dst, c, noise):
    f = lambda n: os.path.join(src, c, n + '.cell.loc_def.bin'); ox, oy = (ord(c[2]) - 68) * 2048, (7 - int(c[3])) * 2048
    h = pha6.decode(f('hei_map'))[0] * np.float32(M); soil = np.fromfile(f('mat_map'), np.uint8).reshape(2048, 2048) & 15
    # where nothing may move
    keep = np.isin(soil, (4, 9, 11, 14)); keep = N.binary_dilation(keep, iterations=2)
    for tab, name, x, y in objects(open(f('obj_quads'), 'rb').read()):
        r = 1 if re.search('fence|plot|drut|post|slup|szt|drag', tab + name) else 6 if 'build' in tab or 'struct' in tab else 3
        y0, x0 = int(y), int(x); keep[max(0, y0 - r):y0 + r + 1, max(0, x0 - r):x0 + r + 1] = True
    wet = np.zeros((2048, 2048), bool)
    if os.path.exists(f('water_levels')) and os.path.getsize(f('water_levels')):
        w = np.fromfile(f('water_levels'), np.uint8); k = int(len(w) ** .5); w = np.repeat(np.repeat(w.reshape(k, k) & 63, 2048 // k, 0), 2048 // k, 1)
        p = np.frombuffer(open(f('water_pal'), 'rb').read(), '<f4', 64, 16); h1 = h.reshape(2048, 2, 2048, 2).mean((1, 3)); wet |= N.binary_dilation((w > 0) & (h1 < p[w] + .3), iterations=4)
    z = np.load(os.path.join(HERE, 'lines_air.npz')); x, y = z['x'] - ox, z['y'] - oy; q = (x > -6) & (x < 2054) & (y > -6) & (y < 2054)                 # small streams, canals, dry ditches
    line = np.zeros((2060, 2060), bool); line[(y[q] + 6).astype(int), (x[q] + 6).astype(int)] = True; wet |= N.distance_transform_edt(~line)[6:2054, 6:2054] <= 4.5
    soft = lambda k: N.uniform_filter(up(N.uniform_filter((~k).astype(np.float32), 5) * ~k), 3)
    free, dry = soft(keep), soft(keep | wet)                                                                                # humps go beside water too, grain and rows stay away from it
    # 1 the humps of our own tool
    n = noise((ox, oy)); hp = h - N.uniform_filter(h, 17); np_ = n - N.uniform_filter(n, 17); np.clip(hp, -.35, .35, out=hp)
    s = np.clip(N.uniform_filter(hp * np_, 33) / (N.uniform_filter(np_ * np_, 33) + 1e-6), 0, .3); out = h - s * n * free
    # 2 the game's grit, patchy like the game's
    u = np.sqrt(-2 * np.log(np.clip(white(ox, oy, 1), 1e-6, 1))) * np.cos(6.2832 * white(ox, oy, 2)); g = np.array([GRIT[k] for k in range(16)], np.float32)[soil] / 100
    g = N.uniform_filter(up(g), 3); patch = np.clip(np.exp(1.1 * noise((ox, oy), 22., 77) + .6 * noise((ox, oy), 7., 78)), .22, 2.); patch /= 1.207   # rough patches with calm places between
    low = N.uniform_filter(out, 3); dent = N.maximum_filter(np.abs(low - N.median_filter(low[::4, ::4], 7).repeat(4, 0).repeat(4, 1)), 5)
    calm = N.uniform_filter(np.clip(1.8 - dent / .1, .1, 1), 3)                                                              # shell holes, banks and steep edges stay clean
    out += np.clip(u, -2.8, 2.8) * np.sqrt(np.maximum(g * g - .0004, 0)) * 1.06 * patch * calm * dry
    # 3 rows
    b = open(f('det_map'), 'rb').read(); L = det2048(b); a, clear = rows(L); t = np.array([ROWS.get(k, 0) for k in range(16)], np.float32)[soil] / 100
    r = np.clip(a, -2, 2) * N.uniform_filter(t, 5) * clear * 1.3; out += N.uniform_filter(up(r), 3) * dry * calm * np.sqrt(patch)
    os.makedirs(os.path.join(dst, c), exist_ok=True); o = lambda n: os.path.join(dst, c, n + '.cell.loc_def.bin')
    open(o('hei_map'), 'wb').write(pha6.encode(np.clip(out / M, 0, 65535).astype(np.float32), f('hei_map'), candidates=CURVES))
    h2 = pha6.decode(o('hei_map'))[0].reshape(2048, 2, 2048, 2).mean((1, 3)) * M; gy, gx = np.gradient(h2); v = np.stack([-gx, -gy, np.ones_like(gx)], -1); v /= np.linalg.norm(v, axis=-1, keepdims=True)
    im = np.full(h2.shape + (4,), 255, np.uint8); im[..., :3] = np.clip((v + 1) * 127.5, 0, 255); atf1.write(o('nor_map'), im, 'DXT1')
    print(c, 'humps taken off: %.0f cm at most, 90 %% of the land %.0f cm; rows on %.0f %% of the land; untouched %.0f %%' % (100 * s.max(), 100 * np.percentile(s, 90), 100 * ((clear > .5) & (t > 0)).mean(), 100 * keep.mean()), flush=True)


def det2048(b):
    k = struct.unpack_from('<I', b, 0x80)[0]
    for i in range(k):
        w, h, o = struct.unpack_from('<HHI', b, 0x88 + 8 * i)
        if w == 2048: return atf1.dxt5_decode(b[0x2000 + o:0x2000 + o + w * h], w, h).astype(np.float32).sum(2)


def objects(b):
    o, tab, name = 4, '', ''
    while o < len(b):
        n = struct.unpack_from('<I', b, o)[0]; s = b[o + 4:o + 4 + n]; o += 4 + n
        if s.startswith(b'tabs\\'): tab = s.decode(); continue
        if n: name = s.decode('latin1')
        x, y = struct.unpack_from('<2f', b, o); o += 20
        yield tab, name, x, y
        if o < len(b) and struct.unpack_from('<I', b, o)[0] == 0: o += 4


if __name__ == '__main__':
    from lattice import noise
    src, dst = sys.argv[1:3]; assert os.path.realpath(src) != os.path.realpath(dst), 'the result needs a folder of its own'
    for c in sys.argv[3:] or sorted(d for d in os.listdir(src) if d[:2] in ('Mg', 'Mx') and len(d) == 4): square(src, dst, c, noise)
    print('READY')
