#!/usr/bin/env python3
"""python3 grass_gaps.py august|january <folder with squares> <folder for the result> [<square> ...]      numpy and opencv

One step for low plants: road_clear.py (ready-16: plants off roads, tracks, yards) and after it gaps like the game's own.
Writes only grass_map. Never on its own result; undo = the old grass_map. Before mix_plants.py, after all steps that change mat_map or obj_quads.

Why: ours is planted wall to wall (92 % of the square metres of MgH2, 62 % of its 4 x 4 m tiles without a gap). The game's squares have 27 to 54 % and
0 to 8 %; its season table plants field grass on half of the metres, scattered one by one. Near the camera it sets seven plants for each planted metre,
up to 1.15 m from its middle, so half the metres close the sward and the ground still shows. Grain stays closed (82 %, the most the game has)."""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import road_clear as R

# share of the planted metres that stay, by plant number. Not named: stays whole (the season table gives those one plant a metre, a gap would stay open)
SHARE = {'august': {1: .65, 2: .65, 3: .65, 4: .65, 6: .82, 7: .82, 9: .65, 10: .6, 13: .58, 15: .70},
         'january': {}}      # January only the roads and yards for now: its dead grass shows too little from afar already (grass thread, 26 Dec 2026, 15:21 Berlin)


def scatter(ox, oy):
    y = (np.arange(2048, dtype=np.uint64) + np.uint64(oy))[:, None]; x = (np.arange(2048, dtype=np.uint64) + np.uint64(ox))[None]
    h = (y * np.uint64(0xD6E8FEB86659FD93)) ^ (x * np.uint64(0xA0761D6478BD642F)); h ^= h >> np.uint64(32); h *= np.uint64(0x94D049BB133111EB); h ^= h >> np.uint64(29); h *= np.uint64(0xBF58476D1CE4E5B9); h ^= h >> np.uint64(32)
    return (h >> np.uint64(40)).astype(np.float32) / 2 ** 24


def apply(G, M, season, c, P):
    out, n = R.apply(G, M, season, c, P); s = np.ones(32, np.float32)
    for k, v in SHARE[season].items(): s[k] = v
    import cv2
    soil = np.isin(M & 15, R.ROAD); far = cv2.distanceTransform((~soil).astype(np.uint8), cv2.DIST_L2, 5)
    there = out > 0; gap = there & (far > 3.5) & (scatter((ord(c[2]) - 68) * 2048, (7 - int(c[3])) * 2048) >= s[out & 31]); out = out.copy(); out[gap] = 0       # worn ground and its rims are road_clear's
    t = (out > 0).reshape(512, 4, 512, 4).mean((1, 3))
    return out, 'planted %.0f %% before, %.0f %% now; tiles without a gap %.0f %%' % (100 * (G & 31 > 0).mean(), 100 * (out & 31 > 0).mean(), 100 * (t == 1).mean())


if __name__ == '__main__':
    season, src, dst = sys.argv[1:4]; assert os.path.realpath(src) != os.path.realpath(dst), 'the result needs a folder of its own'
    for c in sys.argv[4:] or sorted(d for d in os.listdir(src) if d[:2] in ('Mg', 'Mx') and len(d) == 4):
        f = lambda n: os.path.join(src, c, n + '.cell.loc_def.bin'); g = lambda n: np.fromfile(f(n), np.uint8).reshape(2048, 2048)
        G, t = apply(g('grass_map'), g('mat_map'), season, c, R.pieces(open(f('obj_quads'), 'rb').read())); os.makedirs(os.path.join(dst, c), exist_ok=True); G.tofile(os.path.join(dst, c, 'grass_map.cell.loc_def.bin')); print(c, t, flush=True)
    print('READY')
