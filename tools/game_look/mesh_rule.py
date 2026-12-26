"""How the game draws the land from afar, as read in basic_game (0x1b100, 0x1c91b, 0xa2010). For checking, not for the game.

A patch of P metres is cut into triangles by halving. Halvings 1 to 5 are always made (setting "landscape detail" 3 and up),
halvings 6 to 10 only where vars_map at the middle of the long side is at least T: 32 m T 2, 64 m T 3, 128 m T 4, 256 m T 5, 512 m T 6."""
import numpy as np


def seen(h, v, patch, limit):
    """h 4096 x 4096 heights (0.5 m), v vars_map 1024 x 1024, patch in metres -> the heights as drawn, 4096 x 4096"""
    n = 4096; P = patch * 2
    H = np.pad(h, ((0, 1), (0, 1)), 'edge').astype(np.float32); g = H.copy()
    act = np.zeros((n + 1, n + 1), bool); act[::P, ::P] = True
    V = lambda y, x: v[np.minimum(np.rint(y / 4).astype(int), 1023), np.minimum(np.rint(x / 4).astype(int), 1023)] >= limit
    steps = []; s = P; depth = 0
    while s >= 2 and depth < 10:
        c = np.arange(s // 2, n, s); y, x = np.meshgrid(c, c, indexing='ij')                     # middles of squares
        if s == P:
            ex = np.ones(y.shape, bool); a = (y - s // 2, x - s // 2); b = (y + s // 2, x + s // 2); par = None
        else:
            py = (y // (2 * s)) * 2 * s + s; px = (x // (2 * s)) * 2 * s + s                     # middle of the parent square
            oy = np.where(y < py, py - s, py + s); ox = np.where(x < px, px - s, px + s)
            a = (py, px); b = (oy, ox); p1 = (py, ox); p2 = (oy, px); ex = act[p1] | act[p2]; par = (p1, p2)
        on = ex & ((depth < 5) | V(y, x)); act[y, x] = on; steps.append((y, x, a, b, par)); depth += 1
        if depth >= 10: break
        e = np.arange(0, n + 1, s)
        for k in (0, 1):                                                                       # middles of the edges
            y, x = np.meshgrid(*((e, c) if k == 0 else (c, e)), indexing='ij')
            if k == 0: a = (y, x - s // 2); b = (y, x + s // 2); q1 = (np.maximum(y - s // 2, s // 2), x); q2 = (np.minimum(y + s // 2, n - s // 2), x)
            else: a = (y - s // 2, x); b = (y + s // 2, x); q1 = (y, np.maximum(x - s // 2, s // 2)); q2 = (y, np.minimum(x + s // 2, n - s // 2))
            on = (act[q1] | act[q2]) & ((depth < 5) | V(y, x)); act[y, x] = on; steps.append((y, x, a, b, (q1, q2)))
        depth += 1; s //= 2
    for y, x, a, b, par in steps[::-1]:                                                         # neighbours are split too
        if par is None: continue
        on = act[y, x]
        for q in par: act[q[0][on], q[1][on]] = True
    tri = 0
    for y, x, a, b, par in steps:
        on = act[y, x]; g[y, x] = np.where(on, H[y, x], (g[a] + g[b]) / 2); tri += int(on.sum())
    f = s if depth >= 10 and s >= 2 else 1
    f = max(1, P // 32)
    if f > 1:                                                                                  # below the finest triangle: straight
        t = np.arange(n) / f; i = t.astype(int); w = (t - i).astype(np.float32); G = g[::f, ::f]
        r = G[i] * (1 - w)[:, None] + G[i + 1] * w[:, None]; g = r[:, i] * (1 - w)[None] + r[:, i + 1] * w[None]
    return g[:n, :n], 2 * tri
