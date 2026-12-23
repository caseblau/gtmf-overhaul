"""Read and write the three file formats an operation pack is made of (plain Python, no game tools needed).

  AZP3  the .campack2 container             read_pack / write_pack
  AZCF  desc.config, div_pool.config        load / dump   (a tree of Node)
  AZTX  text.text.loc_eng / loc_rus         load_text / dump_text

Layouts and hashes follow tools/gt3.ps1 and tools/textpack.py; `opkit.py selftest` proves that reading and writing a
finished pack gives back the same bytes.
"""
import struct

K_FLOAT, K_VEC, K_STR, K_UINT, K_BOOL, K_ARR = 0, 1, 2, 4, 5, 6
KIND = {K_STR: 's', K_UINT: 'u', K_ARR: 'a', K_VEC: 'v', K_FLOAT: 'f', K_BOOL: 'b'}
M32 = 1 << 32


def cstr(b, o, n=None):
    if n is None:
        return b[o:b.index(b'\0', o)].decode('cp1251')
    return b[o:o + n].split(b'\0')[0].decode('cp1251')


def ghash(strings, n):
    """The game's string hash; the multiplier restarts for each string, the sum carries over."""
    h = 0
    for s in strings:
        a = 0x7e9f
        for c in s.encode('cp1251'):
            t = (a * h) % M32 + (c - 256 if c >= 128 else c)
            h = (t % M32) % n
            a = ((a * 0x6a2f) % M32) % (n - 1)
    return h


def buckets(keys, nb):
    """[(0x80000000|home, index)] with linear probing; keys = list of string tuples."""
    out = [(0, 0)] * nb
    used = [False] * nb
    for i, k in enumerate(keys):
        h = s = ghash(k, nb)
        while used[s]:
            s = (s + 1) % nb
        used[s] = True
        out[s] = (0x80000000 | h, i)
    return out


# ---------------------------------------------------------------- AZP3
def read_pack(path):
    """[(name, kind, loc, bytes)] in file order"""
    b = open(path, 'rb').read()
    if b[:4] != b'AZP3':
        raise ValueError(f'{path} is not an AZP3 pack')
    n, nb = struct.unpack_from('<II', b, 4)
    out = []
    for i in range(n):
        o = 0x40 + nb * 8 + i * 0x80
        off, size = struct.unpack_from('<QQ', b, o + 8)
        if off + size > len(b):
            raise ValueError(f'{path}: entry {i} runs past the end of the file')
        out.append((cstr(b, o + 32, 32), cstr(b, o + 64, 32), cstr(b, o + 96, 32), b[off:off + size]))
    return out


def pack_bytes(items, align=0x1000, first=0x10000, sig=b'GRAVITECH3 pack system v3.0'):
    n = len(items)
    nb = 0
    if n >= 4:
        nb = 16
        while nb < 3 * n:
            nb *= 2
    tbl = 0x40 + nb * 8
    hdr = tbl + n * 0x80
    up = lambda x, a: (x + a - 1) // a * a
    pos = max(first, up(hdr, align))
    offs = []
    for it in items:
        offs.append(pos)
        pos = up(pos + len(it[3]), align)
    b = bytearray(up(pos, first))
    struct.pack_into('<4sIIIQ', b, 0, b'AZP3', n, nb, 0, hdr)
    b[0x20:0x20 + len(sig)] = sig
    for s, (h, i) in enumerate(buckets([it[:3] for it in items], nb) if nb else []):
        struct.pack_into('<II', b, 0x40 + s * 8, h, i)
    for i, (name, kind, loc, data) in enumerate(items):
        o = tbl + i * 0x80
        struct.pack_into('<IIQQ', b, o, 9, sum(data) % M32, offs[i], len(data))
        for t, at in ((name, 32), (kind, 64), (loc, 96)):
            e = t.encode('ascii')
            if len(e) > 31:
                raise ValueError(f'pack entry name too long: {t}')
            b[o + at:o + at + len(e)] = e
        b[offs[i]:offs[i] + len(data)] = data
    return bytes(b)


# ---------------------------------------------------------------- AZCF
class Node:
    """type 0 folder, 1 struct (rows = [name, cell]), 2 table (rows = [cell, ...]); cell = (kind, value)"""
    __slots__ = ('name', 'type', 'cols', 'types', 'rows', 'kids')

    def __init__(self, name, type=0, cols=0, types='', rows=None, kids=None):
        self.name, self.type, self.cols, self.types = name, type, cols, types
        self.rows, self.kids = rows or [], kids or []

    def copy(self):
        return Node(self.name, self.type, self.cols, self.types,
                    [list(r) for r in self.rows], [k.copy() for k in self.kids])

    def kid(self, name):
        return next((k for k in self.kids if k.name == name), None)

    def get(self, field):
        for n, c in self.rows:
            if n == field:
                return c[1]
        raise KeyError(f'{self.name} has no field {field}')

    def set(self, field, value):
        for r in self.rows:
            if r[0] == field:
                r[1] = cell(r[1][0], value)
                return
        raise KeyError(f'{self.name} has no field {field}')

    def table(self):
        return [[c[1] for c in r] for r in self.rows]


def fcc(s):
    if isinstance(s, int):
        return s
    return int.from_bytes(s.encode('ascii'), 'little')


def unfcc(v):
    t = v.to_bytes(4, 'little').rstrip(b'\0')
    return t.decode('ascii') if t and all(32 < c < 127 for c in t) else str(v)


def cell(kind, value):
    if kind == K_STR:
        return (kind, value)
    if kind in (K_UINT, K_BOOL):
        return (kind, fcc(value) if not isinstance(value, bool) else int(value))
    if kind == K_FLOAT:
        return (kind, struct.unpack('<f', struct.pack('<f', value))[0])
    v = list(value) if isinstance(value, (list, tuple)) else [value]
    v += [0] * (4 - len(v))
    if kind == K_VEC:
        return (kind, struct.unpack('<4f', struct.pack('<4f', *v)))
    return (kind, tuple(int(x) for x in v))


def _rd(b, o):
    k = struct.unpack_from('<I', b, o + 16)[0]
    if k == K_STR:
        p = struct.unpack_from('<I', b, o + 4)[0]
        return (k, cstr(b, p) if p else '')
    if k == K_VEC:
        return (k, struct.unpack_from('<4f', b, o))
    if k == K_ARR:
        return (k, struct.unpack_from('<4i', b, o))
    if k == K_FLOAT:
        return (k, struct.unpack_from('<f', b, o)[0])
    if k in (K_UINT, K_BOOL):
        return (k, struct.unpack_from('<I', b, o)[0])
    raise ValueError(f'unknown cell kind {k} at 0x{o:x}')


def load(b):
    if b[:4] != b'AZCF':
        raise ValueError('not an AZCF table')
    cnt, base = struct.unpack_from('<II', b, 4)
    nodes, kidrefs = [], []
    for i in range(cnt):
        o = base + i * 0x80
        ty, cols, rows, typ, data, kids, nk = struct.unpack_from('<7I', b, o + 32)
        n = Node(cstr(b, o, 32), ty, cols, cstr(b, typ))
        if ty == 1:
            n.rows = [[cstr(b, data + r * 64 + 32, 32), _rd(b, data + r * 64)] for r in range(rows)]
        elif ty == 2:
            n.rows = [[_rd(b, data + (r * cols + j) * 32) for j in range(cols)] for r in range(rows)]
        nodes.append(n)
        kidrefs.append(struct.unpack_from(f'<{nk}I', b, kids) if nk else ())
    for n, ks in zip(nodes, kidrefs):
        n.kids = [nodes[k] for k in ks]
    return cstr(b, 32, 32), nodes[0]


def walk(n):
    yield n
    for k in n.kids:
        yield from walk(k)


def _nb(n, least):
    if n < least:
        return 0
    p = 1
    while p < 3 * n:
        p *= 2
    return p


_PK = {K_VEC: '<4f', K_ARR: '<4i'}


def dump(name, root):
    order = list(walk(root))
    ix = {id(n): i for i, n in enumerate(order)}
    if len(ix) != len(order):
        raise ValueError('the same node hangs in the tree twice')
    for n in order:
        if n.type == 1:
            n.types = ''.join(KIND[c[0]] for _, c in n.rows)
        elif n.type == 2:
            want = n.types[:n.cols]
            for r in n.rows:
                have = ''.join(KIND[c[0]] for c in r)
                if have != want:
                    raise ValueError(f'{n.name}: row kinds {have}, table wants {want}')
    pos = 0x40 + len(order) * 0x80
    data, hz, ho, fz, fo, ko, to = [], [], [], [], [], [], []
    for n in order:
        data.append(pos)
        pos += len(n.rows) * (64 if n.type == 1 else 32 * n.cols if n.type == 2 else 0)
    for n in order:
        z = _nb(len(n.kids), 4)
        hz.append(z); ho.append(pos if z else 0); pos += z * 8
        z = _nb(len(n.rows), 5) if n.type == 1 else 0
        fz.append(z); fo.append(pos if z else 0); pos += z * 8
    ks = pos
    for n in order:
        ko.append(pos if n.kids else ks)
        pos += 4 * len(n.kids)
    pool = {}
    tail = bytearray()
    tbase = pos

    def put(s):
        at = tbase + len(tail)
        tail.extend(s.encode('cp1251') + b'\0')
        return at
    for n in order:
        to.append(put(n.types))
        for r in n.rows:
            for c in ([r[1]] if n.type == 1 else r):
                if c[0] == K_STR and c[1] not in pool:
                    pool[c[1]] = put(c[1])
    b = bytearray(tbase)
    struct.pack_into('<4s4I', b, 0, b'AZCF', len(order), 0x40, hz[0], ho[0])
    e = name.encode('cp1251')
    b[32:32 + len(e)] = e

    def wr(o, c):
        k, v = c
        if k == K_STR:
            struct.pack_into('<II', b, o, len(v.encode('cp1251')), pool[v])
        elif k in _PK:
            struct.pack_into(_PK[k], b, o, *v)
        elif k == K_FLOAT:
            struct.pack_into('<f', b, o, v)
        else:
            struct.pack_into('<I', b, o, v)
        struct.pack_into('<I', b, o + 16, k)
    for i, n in enumerate(order):
        o = 0x40 + i * 0x80
        e = n.name.encode('cp1251')
        if len(e) > 31:
            raise ValueError(f'name longer than 31 characters: {n.name}')
        b[o:o + len(e)] = e
        struct.pack_into('<11I', b, o + 32, n.type, n.cols, len(n.rows), to[i], data[i], ko[i], len(n.kids),
                         fz[i], fo[i], hz[i], ho[i])
        p = data[i]
        for r in n.rows:
            if n.type == 1:
                wr(p, r[1])
                e = r[0].encode('cp1251')
                b[p + 32:p + 32 + len(e)] = e
                p += 64
            else:
                for c in r:
                    wr(p, c)
                    p += 32
        if hz[i]:
            for s, (h, j) in enumerate(buckets([(k.name,) for k in n.kids], hz[i])):
                struct.pack_into('<II', b, ho[i] + s * 8, h, ix[id(n.kids[j])] if h else 0)
        if fz[i]:
            for s, (h, j) in enumerate(buckets([(r[0],) for r in n.rows], fz[i])):
                struct.pack_into('<II', b, fo[i] + s * 8, h, j)
        for j, k in enumerate(n.kids):
            struct.pack_into('<I', b, ko[i] + j * 4, ix[id(k)])
    return bytes(b + tail)


# ---------------------------------------------------------------- AZTX
def load_text(b):
    n, kr = struct.unpack_from('<2I', b, 0x40)
    out = []
    for i in range(n):
        o = kr + i * 0x30
        cnt, ip = struct.unpack_from('<2I', b, o + 32)
        out.append((cstr(b, o, 32), [b[so:so + ln].decode('cp1251') for ln, so in
                    (struct.unpack_from('<II', b, ip + j * 16) for j in range(cnt))]))
    return cstr(b, 32, 32), out


def dump_text(loc, entries):
    n, nb = len(entries), 16
    while nb < 3 * n:
        nb *= 2
    kr = 0x50 + nb * 8
    ip = kr + n * 0x30
    so = ip + 16 * sum(len(v) for _, v in entries)
    recs, items, strs = bytearray(), bytearray(), bytearray()
    for key, vals in entries:
        k = key.encode('cp1251')
        if len(k) > 31:
            raise ValueError(f'text key longer than 31 characters: {key}')
        recs += k.ljust(32, b'\0') + struct.pack('<4I', len(vals), ip + len(items), ghash((key,), nb), 0)
        for v in vals:
            e = v.encode('cp1251')
            items += struct.pack('<IIQ', len(e), so + len(strs), 0)
            strs += e + b'\0'
    h = bytearray(0x40)
    struct.pack_into('<4s4I', h, 0, b'AZTX', 1, 0x20, 0, 0x20)
    h[32:32 + len(loc)] = loc.encode()
    bt = b''.join(struct.pack('<II', a, kr + i * 0x30 if a else 0) for a, i in buckets([(k,) for k, _ in entries], nb))
    return bytes(h) + struct.pack('<4I', n, kr, nb, 0x50) + bt + bytes(recs + items + strs)
