"""road_clear.py: keeps crops and grass off roads, tracks and yards. Works on finished squares, August and January.

    python3 road_clear.py august|january <folder with squares> <folder for the result> [<square> ...]
reads mat_map (ground code, one byte a square metre, low 4 bits; 4 = paved, 10 = road and yard surface), obj_quads (laid stone and road pieces) and grass_map, writes only <result>/<square>/grass_map.cell.loc_def.bin, same size. The source stays as it is, so putting its grass_map back is the undo. Needs numpy and opencv. LAST step on plants; never on its own result.

Why (Case, 26 December 2026): "a lot of wheat and other vegetation spills over the roads and tracks", "grassy areas where there is clear utility and work buildings". Two causes:
1. near the camera the game sets seven plants for each planted square metre, up to 1.15 m from its middle, plus half a metre of chance and half the width of the card: wheat beside a road reaches about 2 m over it, and tracks are only 3 to 4 m wide;
2. trodden yards (code 10 as well) were planted like meadow.
Now, from the road outwards: first metre only single low plants on a third of it, up to 2.3 m low turf, up to 3.3 m nothing tall, crops from there on. Yards keep single low plants on a fifth. Distances follow from cause 1; the shares are ESTIMATES."""
import os, struct, sys

import cv2
import numpy as np

ROAD = (4, 10)      # paved, trodden
WIDE = {'magn_stone': 6, 'magn_road': 4, 'magn_jroad': 4}      # metres, laid pieces of roads; stones 5.6 m wide
SET = {'august': dict(tall=(2, 6, 7, 8, 9, 12, 14), low=(1, 3, 4, 5, 10, 13, 15), single=(5, 1), turf=(10, 1)),
       'january': dict(tall=(2, 3, 5, 6, 7, 8, 9, 11), low=(1, 4, 10, 12, 13, 14, 15), single=(4, 1), turf=(4, 1))}


def pieces(d):
    """laid road pieces of obj_quads -> [(width, x, y)]"""
    p, n, k, out = 4, struct.unpack_from('<I', d, 0)[0], 0, []
    while k < n and p < len(d):
        L = struct.unpack_from('<I', d, p)[0]; p += 4 + L; first, last = True, ''
        while k < n:
            if not first:
                if d[p:p + 4] != b'\0\0\0\0': break
                p += 4
            first = False; L = struct.unpack_from('<I', d, p)[0]; last = d[p + 4:p + 4 + L].decode('latin1') or last; p += 4 + L; x, y = struct.unpack_from('<2f', d, p); p += 20; k += 1
            w = WIDE.get(last.rstrip('0123456789'))
            if w: out.append((w, x, y))
    return out


def strip(P):
    """the ground the pieces cover: neighbours up to 10 m apart are joined"""
    a = np.zeros((8192, 8192), np.uint8)      # 0.25 m
    if P:
        q = np.array(P); near = [np.flatnonzero((np.abs(q[:, 1] - x) < 10) & (np.abs(q[:, 2] - y) < 10) & (q[:, 0] == w)) for w, x, y in P]
        for i, (w, x, y) in enumerate(P):
            for j in near[i]:
                if np.hypot(q[j, 1] - x, q[j, 2] - y) < 10: cv2.line(a, (int(x * 4), int(y * 4)), (int(q[j, 1] * 4), int(q[j, 2] * 4)), 1, int(w * 4))
    return cv2.resize(a.astype(np.float32), (2048, 2048), interpolation=cv2.INTER_AREA) > .3


def apply(G, M, season, name='', P=()):
    s = SET[season]; rng = np.random.default_rng([26, *name.encode()]); r = rng.random(G.shape); code = lambda k: np.uint8(k[0] | k[1] << 5)
    kind, soil = G & 31, np.isin(M & 15, ROAD); out = G.copy(); laid = strip(P); soil |= laid; hard = soil & (kind == 0)
    hard = cv2.morphologyEx(hard.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0; hard = hard & soil | laid      # single plants in a road do not break it up
    n, lab, st, _ = cv2.connectedComponentsWithStats(hard.astype(np.uint8), connectivity=8); hard &= (st[:, cv2.CC_STAT_AREA] >= 12)[lab]
    far = cv2.distanceTransform((~hard).astype(np.uint8), cv2.DIST_L2, 5); grown = kind > 0
    yard = soil & ~hard & grown; out[yard] = np.where(r[yard] < .2, code(s['single']), 0)
    out[hard] = 0
    a = ~soil & grown & (far <= 1.5); out[a] = np.where(r[a] < .35, code(s['single']), 0)
    b = ~soil & grown & (far > 1.5) & (far <= 2.5); out[b] = np.where(np.isin(kind[b], s['tall']), code(s['turf']), kind[b] | 1 << 5)
    c = ~soil & grown & (far > 2.5) & (far <= 3.5) & np.isin(kind, s['tall']); out[c] = code(s['turf'])
    return out, dict(yard=int(yard.sum()), road=int((hard & grown).sum()), edge=int(a.sum()), low=int(b.sum() + c.sum()), crops_moved_back=int((np.isin(kind, s['tall']) & (out != G)).sum()))


if __name__ == '__main__':
    season, src, dst = sys.argv[1:4]; assert os.path.realpath(src) != os.path.realpath(dst), 'the result needs a folder of its own'
    for q in sys.argv[4:] or sorted(d for d in os.listdir(src) if d[:2] in ('Mg', 'Mx') and len(d) == 4):
        f = lambda n: np.fromfile(os.path.join(src, q, n + '.cell.loc_def.bin'), np.uint8).reshape(2048, 2048)
        G, n = apply(f('grass_map'), f('mat_map'), season, q, pieces(open(os.path.join(src, q, 'obj_quads.cell.loc_def.bin'), 'rb').read())); os.makedirs(os.path.join(dst, q), exist_ok=True); G.tofile(os.path.join(dst, q, 'grass_map.cell.loc_def.bin')); print(q, n, flush=True)
