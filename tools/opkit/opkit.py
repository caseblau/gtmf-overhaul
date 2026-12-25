r"""opkit - makes a Graviteam Tactics operation from one operation file (operation.json). Plain Python 3, no game tools.

  opkit.py new <folder> --id --sw LAT,LON --squares C,R --start "YYYY-MM-DD HH:MM" --turns N --packs --base
                                                  an empty operation file with the standing settings
  opkit.py templates <packs folder> [text]        formations that can be cloned, with their make-up
  opkit.py lines   <operation.json> road=FILE[:LAYER[:FIELD=VALUE,VALUE]] river=... rail=... woods=...
                                                  roads and rivers from GeoPackage or GeoJSON; crossings are worked out
  opkit.py ground  <ground.json> water=FILE[:LAYER[:FIELD=VALUE,VALUE]] marsh=... woods=... building=...
                                                  ponds, marsh, thick woods and buildings for the placement checks
  opkit.py check   <operation.json | x.campack2>  the engine's and the placement rules
  opkit.py preview <operation.json> [-o map.png] [--turn N]
  opkit.py fronts  <operation.json> gains.json [lines.csv]    the front of every turn from dated gains and dated front lines
  opkit.py view    <operation.json> [more ...] [-o map.html]    a map page: zoom, step through the turns, click a unit for its details
  opkit.py sheet   <operation.json> [-o units.html]  every unit with its place, evidence, recorded size and what the pack holds
  opkit.py build   <operation.json> [-o folder]   <id>_GER.campack2 and <id>_RUS.campack2, checked; writes nothing on an error
  opkit.py campaigns <campaigns.json> [-o folder]   every campaign in a folder of its own, all battles built, with its map picture
  opkit.py selftest <packs folder>                reading and writing finished packs gives back the same bytes

The format of operation.json is in README.md. `packs` there names the folder of finished .campack2 files that formations
are cloned from. Nothing here writes into the game folder.
"""
import argparse, hashlib, collections, concurrent.futures, contextlib, csv, datetime, glob, html, io, itertools, json, math, os, re, sqlite3, statistics, struct, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gtpack as P
from gtpack import Node, cell, fcc, unfcc

SQ = 1024.0
DEG = 111320.0                                  # metres in a degree, as the terrain tools count
GER, USSR = fcc('GER'), fcc('USSR')            # side codes, also the owner codes of the map nodes
# what the game can measure (manual 2026-12, chapter 2): own strength, allies, enemy strength, key points at the end, held, captured, reserves
GOALS = ('user_str', 'alied_str', 'enemy_str', 'pt_end', 'pt_hold', 'pt_capt', 'user_reserve', 'user_bgs2reserve')
SIDES = {'GER': (GER, 'GER', 'GER'), 'USSR': (USSR, 'USSR', 'RUS')}   # node owner, side field, pack suffix
# Kinds of link, read in the game's program (adv_opgame, 25 December 2026). Cost of a kilometre on the march: 1 without a road, less on a
# road, least on a highway, 2 over hard ground; for supply 2, less, least, 4. The program leaves NOWAY out of every search.
ROAD, HIGHWAY, HARD, NOWAY = 1, 2, 3, 4
HAMLET, HEIGHT, WOODS, VILLAGE = 1, 2, 16, 32
KINDS = {'hamlet': HAMLET, 'height': HEIGHT, 'village': VILLAGE}
# which platoon may stand in which slot of a battle group (every slot of nine finished operations)
# battle groups in which a platoon of another company is recorded: name of the group and the paper
LENT_ON_RECORD = {'pl_1pabr_mrb_g1': '12 August 1944, 04:40: 2nd Company with one rifle platoon of the 1st (Przymanowski, Studzianki, p.165, 166, 267)'}

SLOT = {'UNI': ('UNI', 'SUP'), 'COM': ('COMC', 'COM'), 'SUP': ('SUP', 'CTRL', 'SUPM'), 'STR': ('STR', 'SUPM'),
        'SCT': ('SCT', 'CTRL'), 'SUPM': ('SUPM',)}
TOP = ('p_ra_rgk', 'p_we_okh')                  # the two headquarters reserves: never removed
WEATHER = {'clear', 'cloudy', 'rain', 'fog', 'hvy_fog', 'snow', 'blizzard', 'windy'}       # the first four as in the finished operations; the others stand in the game's season tables, not seen in an operation yet
MONTH = [None, ('January', 'января'), ('February', 'февраля'), ('March', 'марта'), ('April', 'апреля'), ('May', 'мая'),
         ('June', 'июня'), ('July', 'июля'), ('August', 'августа'), ('September', 'сентября'), ('October', 'октября'),
         ('November', 'ноября'), ('December', 'декабря')]
MONTH_RU = [None, 'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь']


class OpError(Exception):
    pass


def fold(s):
    """text the game's 8-bit code page can hold: Polish and German letters without their marks"""
    for a, b in (('ł', 'l'), ('Ł', 'L'), ('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('Ä', 'Ae'), ('Ö', 'Oe'), ('Ü', 'Ue'), ('ß', 'ss')):
        s = s.replace(a, b)
    out = []
    for ch in s:
        try:
            ch.encode('cp1251')
            out.append(ch)
        except UnicodeEncodeError:
            out.append(''.join(c for c in unicodedata.normalize('NFKD', ch) if ord(c) < 128) or '?')
    return ''.join(out)


def two(v):
    """[English, Russian] from a pair or one text"""
    return [fold(v), fold(v)] if isinstance(v, str) else [fold(v[0]), fold(v[1] if len(v) > 1 and v[1] else v[0])]


def inside(poly, x, y):
    c = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def seg_dist(p, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    L = ax * ax + ay * ay
    t = 0 if not L else max(0, min(1, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / L))
    return math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * ay)


def dense(line, step):
    """points along a line, at most step apart"""
    out = []
    for a, b in zip(line, line[1:]):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return out + [tuple(line[-1])] if line else out


MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december']


def day_of(text):
    """'18 August 1944', 'late August 1944 (22 or 29)', 'mid December 1944' or 1944-08-18 -> date; of two days the earlier"""
    text = str(text)
    m = re.search(r'(\d{4})-(\d\d)-(\d\d)', text)
    if m:
        return datetime.date(*map(int, m.groups()))
    m = re.search(r'(?:(\d{1,2})\s+)?(' + '|'.join(MONTHS) + r')\s+(\d{4})(?:\s*\((\d{1,2})\b)?', text, re.I)
    if not m:
        return None
    low = text.lower()
    day = int(m.group(1) or m.group(4) or (5 if 'early' in low else 25 if 'late' in low else 15))
    return datetime.date(int(m.group(3)), MONTHS.index(m.group(2).lower()) + 1, day)


def line_dist(p, line):
    return min((seg_dist(p, a, b) for a, b in zip(line, line[1:])), default=1e9)


def crosses(a, b, c, d):
    o = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return (o(a, b, c) > 0) != (o(a, b, d) > 0) and (o(c, d, a) > 0) != (o(c, d, b) > 0)


# ================================================================ campaigns
def read_campaigns(path):
    """campaigns.json: {"texts": file with the campaign list} or {"campaigns": [...]}, and "picture", a finished campaign's .tga"""
    d = json.load(open(path, encoding='utf-8'))
    if 'texts' in d:
        d['campaigns'] = json.load(open(os.path.join(os.path.dirname(path), d['texts']), encoding='utf-8'))['campaigns']
    return d


def campaign_of(oid, path):
    if not os.path.exists(path):
        return None
    return next((c for c in read_campaigns(path)['campaigns'] if oid in c['operations']), None)


def campaign_picture(src, lat, lon):
    """the game's map of Europe (160 x 100, 32 bit) with the red spot moved. Scale read off its coast: Gibraltar, Skagen, Gdansk,
    Istanbul, the mouth of the Don; good to about 50 km"""
    b = bytearray(open(src, 'rb').read())
    w, h = struct.unpack_from('<HH', b, 12)
    if (w, h, b[16], b[2]) != (160, 100, 32, 2):
        raise OpError(f'{src}: not a 160 x 100 picture with 32 bits')
    down = b[17] & 0x20
    x0 = 18.4 + (lon + 5.4) * 2.23
    marks = [(36, 90), (41.1, 79), (47.2, 61), (54.4, 43.5), (57.7, 35.6), (70, 6)]
    (a, p), (c, q) = next(((m, n) for m, n in zip(marks, marks[1:]) if lat <= n[0]), marks[-2:])
    y0 = p + (lat - a) * (q - p) / (c - a)
    for y in range(h):
        for x in range(w):
            o = 18 + ((y if down else h - 1 - y) * w + x) * 4
            if b[o + 2] > b[o + 1] + 1:                       # the old spot; it lies on land
                b[o:o + 4] = bytes((185, 185, 185, 255))
            k = max(0.0, min(1.0, 5.2 - math.hypot(x - x0, y - y0)))
            if k:
                b[o:o + 4] = bytes(round(v * (1 - k) + n * k) for v, n in zip(b[o:o + 4], (0, 0, 255, 255)))
    return bytes(b)


# ================================================================ operation file
class Op:
    """operation.json; all coordinates are metres from the south-west corner of the map, x east, y north"""

    def __init__(self, path):
        self.dir = os.path.dirname(os.path.abspath(path))
        d = self.d = json.load(open(path, encoding='utf-8'))
        for k in ('id', 'chapter', 'packs', 'base', 'map', 'start', 'turns', 'german_ground', 'front', 'formations'):
            if k not in d:
                raise OpError(f'the operation file has no "{k}"')
        self.id = d['id']
        self.sw = d['map'].get('sw')
        near = os.path.join(self.dir, '..', 'campaigns.json')
        self.campaign = campaign_of(self.id, near)
        # the terrain: map.polygon is one name or path, or a list with the wanted terrain first and fallbacks after it.
        # With "terrains" in campaigns.json (the terrains that are built), the first of the list that is built is used.
        want = d['map'].get('polygon') or 'TODO'
        want = [want] if isinstance(want, str) else list(want)
        full = lambda n: n if '\\' in n or '/' in n else f'polygons\\{n}\\{n}.cfgpack'
        short = lambda n: os.path.splitext(n.replace('/', '\\').split('\\')[-1])[0]
        built = read_campaigns(near).get('terrains') if os.path.exists(near) else None
        pick = next((n for n in want if built is None or short(n) in built), None)
        self.terrain_note = None
        if pick is None:
            raise OpError(f'{self.id}: none of its terrains ({", ".join(short(n) for n in want)}) is in "terrains" of campaigns.json ({", ".join(built)})')
        if pick != want[0]:
            self.terrain_note = f'terrain {short(pick)} is used in place of {short(want[0])}, which is not in "terrains" of campaigns.json'
        self.polygon, self.terrain = full(pick), short(pick)
        squads = d.get('squads') and os.path.join(self.dir, d['squads'])
        if not squads and os.path.exists(near):
            got = read_campaigns(near).get('squads')
            squads = got and os.path.join(os.path.dirname(near), got)
        self.squads = squad_names(squads)
        self._metres(d)
        self.cols, self.rows = d['map']['squares']
        if self.cols % 2 or self.rows % 2:
            raise OpError('the map must have an even number of squares each way (a terrain cell is 2 x 2 squares)')
        self.W, self.H = self.cols * SQ, self.rows * SQ
        self.start = datetime.datetime.strptime(d['start'], '%Y-%m-%d %H:%M')
        self.turns, self.hours = int(d['turns']), int(d.get('hours_per_turn', 4))
        self.goals = {k: v for k, v in (d.get('goals') or {}).items() if not k.startswith('_')}
        for side, goals in self.goals.items():
            if side not in ('GER', 'USSR'):
                raise SystemExit(f'goals: unknown side {side}')
            for k, v in goals.items():
                full, edge, prim, points = v if len(v) == 4 else (None,) * 4
                if k not in GOALS or full not in (0, 1) or not 0 <= edge <= 1 or prim not in (0, 1) or points <= 0:
                    raise SystemExit(f'goals {side} {k}: {v} should be [value for full points 0 or 1, edge 0..1, 1 primary or 0 secondary, points]')
            if not any(v[2] for v in goals.values()):
                raise SystemExit(f'goals {side}: at least one must be primary')
        self.frozen = self.start.month in (12, 1, 2)       # marsh and ponds carry
        self.front, self.ground = d['front'], d['german_ground']
        # the front line is data for the side checks; it is drawn on the sketches and the map page only if asked for
        self.draw_front = bool(d.get('draw_front', d['map'].get('draw_front', False)))
        self.places = d.get('places', [])
        self.forms = d['formations']
        self.fours = None
        # ponds, marsh, thick woods and buildings, made by `ground`: map.ground, or ground.json beside the operation or one folder up
        self.land = {}
        for q in ([os.path.join(self.dir, d['map']['ground'])] if d['map'].get('ground') else
                  [os.path.join(self.dir, 'ground.json'), os.path.join(self.dir, '..', 'ground.json')]):
            if os.path.exists(q):
                raw = json.load(open(q, encoding='utf-8'))
                box = lambda rings: (min(v[0] for v in rings[0]), min(v[1] for v in rings[0]), max(v[0] for v in rings[0]), max(v[1] for v in rings[0]))
                self.land = {k: [(box(a), a) for a in raw.get(k, [])] for k in ('water', 'marsh', 'woods')}
                self.land['building'] = raw.get('building', [])
                break
        # trenches with side and date, made by `trenches`: map.trenches, or trenches.json beside the operation or one folder up.
        # Used are those recorded up to `before` days ahead of the start (evidence) and up to `after` days later (a hint only).
        self.works = {'fit': [], 'later': []}
        before, after = d['map'].get('trench_days', [60, 5])
        for q in ([os.path.join(self.dir, d['map']['trenches'])] if d['map'].get('trenches') else
                  [os.path.join(self.dir, 'trenches.json'), os.path.join(self.dir, '..', 'trenches.json')]):
            if os.path.exists(q):
                for w in json.load(open(q, encoding='utf-8')):
                    days = (datetime.date.fromisoformat(w['date']) - self.start.date()).days
                    if -before <= days <= after:
                        self.works['fit' if days <= 0 else 'later'].append(dict(w, days=days, pts=dense(w['line'], 60)))
                break
        self.by = {}
        for f in self.forms:
            if f['id'] in self.by:
                raise OpError(f'formation {f["id"]} is listed twice')
            if f.get('side') not in SIDES:
                raise OpError(f'{f["id"]}: side must be GER or USSR')
            for k in ('from', 'name'):
                if k not in f:
                    raise OpError(f'{f["id"]}: no "{k}"')
            self.by[f['id']] = f
            f.setdefault('groups', [])
        self.orders = {int(t): v for t, v in d.get('orders', {}).items()}
        lines = d['map'].get('lines', {})
        if isinstance(lines, str):
            lines = json.load(open(os.path.join(self.dir, lines), encoding='utf-8'))
        self.lines = lines
        # the front of each turn: worked out by `fronts` (fronts.json beside this file), else given in front_by_turn, else as at the start
        self.fronts = {1: dict(front=[self.front], ground=[self.ground], news=[])}
        extra = os.path.join(self.dir, 'fronts.json')
        if os.path.exists(extra):
            self.fronts.update({int(t): v for t, v in json.load(open(extra, encoding='utf-8')).items()})
        else:
            for t, l in d.get('front_by_turn', {}).items():
                l = [l] if isinstance(l[0][0], (int, float)) else l
                n = len(self.front)
                same = len(l) == 1 and self.ground[:n] == self.front    # the ground is the front closed round the map edge
                self.fronts[int(t)] = dict(front=l, ground=[l[0] + self.ground[n:]] if same else None, news=[])

    def pools(self, f):
        """for each battle group of a formation the formations it may call on: itself, its parent and the units that support it.
        A support unit stays whole and can serve any number of battle groups. A battle group has room for four names, so where a
        formation has more support than that, it is shared out over its battle groups."""
        def under(top):
            kids = [q for q in self.forms if q.get('parent') == top]
            return {top} | {i for q in kids for i in under(q['id'])}
        sup = list(f.get('support', []))
        for q in self.forms:
            for t in q.get('supports', []):
                if q['side'] == f['side'] and q['id'] != f['id'] and (t == f['id'] or t in self.by and not self.by[t]['groups'] and f['id'] in under(t)):
                    sup.append(q['id'])
        sup = [i for n, i in enumerate(sup) if i not in sup[:n] and i != f.get('parent')]
        out = []
        for k, g in enumerate(f['groups']):
            own = list(dict.fromkeys(g.get('support', []) + [a.split(':')[0] for a in g.get('attach', [])]))
            own = [i for i in own if i not in (f['id'], f.get('parent'))]
            rest = [i for i in sup if i not in own]
            fixed = [f['id']] + ([f['parent']] if f.get('parent') else [])
            if f.get('parent') and self.by.get(f['parent'], {}).get('empty') and len(own) + len(rest) > 2:
                fixed.pop()                                     # the parent is only a name: its place is worth more to a real unit
            room = max(0, 4 - len(fixed) - len(own))
            if len(rest) > room:
                rest = [rest[(k * room + i) % len(rest)] for i in range(room)]
            out.append(fixed + own + rest)
        return out

    def on(self, kind, x, y):
        """0 outside; inside an area of this kind of ground the distance to its edge, at least 1"""
        for (x0, y0, x1, y1), rings in self.land.get(kind, ()):
            if x0 <= x <= x1 and y0 <= y <= y1 and sum(inside(r_, x, y) for r_ in rings) % 2:
                return max(1.0, min(line_dist((x, y), r_ + r_[:1]) for r_ in rings))
        return 0

    def built(self, x, y):
        return any(abs(b[0] - x) <= b[2] and abs(b[1] - y) <= b[2] and math.hypot(b[0] - x, b[1] - y) <= b[2] for b in self.land.get('building', ()))

    def front_on(self, t):
        return self.fronts[max(k for k in self.fronts if k <= t)]

    def side_on(self, t, x, y):
        ground = self.front_on(t)['ground'] or [self.ground]
        return 'GER' if sum(inside(r, x, y) for r in ground) % 2 else 'USSR'

    def _metres(self, v):
        """turn every {"lat": .., "lon": ..} into metres, in place"""
        for k, x in (list(v.items()) if isinstance(v, dict) else enumerate(v)):
            if isinstance(x, dict) and set(x) == {'lat', 'lon'}:
                v[k] = self.metres(x['lat'], x['lon'])
            elif isinstance(x, (dict, list)):
                self._metres(x)

    def metres(self, lat, lon):
        if not self.sw:
            raise OpError('positions in latitude and longitude need map.sw, the [lat, lon] of the south-west corner')
        mid = self.d['map'].get('lat_mid') or self.sw[0] + self.d['map']['squares'][1] * SQ / 2 / DEG
        return [round((lon - self.sw[1]) * DEG * math.cos(math.radians(mid)), 1), round((lat - self.sw[0]) * DEG, 1)]

    def path(self, p):
        return p if os.path.isabs(p) else os.path.join(self.dir, p)

    def side_at(self, x, y):
        return 'GER' if inside(self.ground, x, y) else 'USSR'

    def clock(self, t):
        return self.start + datetime.timedelta(hours=self.hours * (t - 1))


# ================================================================ map graph
def crowded(op):
    """{inner square: turn} that really need four places, the others get two. A square needs them when, with two, a unit would
    stand more than map.max_shift (700 m) from its position at the start, or would find no free place on its own side within one
    square of where its orders and the front take it on a later turn. map.four_places names squares by hand."""
    if op.fours is not None:
        return op.fours
    need = {tuple(q): 0 for q in op.d['map'].get('four_places', [])}
    inner = lambda q: 0 < q[0] < op.cols - 1 and 0 < q[1] < op.rows - 1
    full, cap = Graph(op, 4), int(op.d.get('max_shift', 700))
    home = lambda p: (int(p[0] // SQ), int((op.H - p[1]) // SQ))
    best = {(j['f']['id'], j['what'], j['k']): j for j in place(op, full)}
    while True:                                                 # the start, with the very placing the build uses
        g, far = Graph(op, 2, need), []
        for j in place(op, g):
            b = best[j['f']['id'], j['what'], j['k']]
            if 'node' in b and (j['turn'] == 1 or b['shift'] <= cap) and j.get('shift', 9e9) > max(cap, b['shift'] + 1):
                n = full.nodes[b['node']]
                far += [q for q in ((n['x'], n['y']), home(j['at'])) if inner(q) and q not in need][:1]
        if not far:
            break
        need[collections.Counter(far).most_common(1)[0][0]] = 1
    path = walk(op, {k: (full.nodes[j['node']]['mx'], full.nodes[j['node']]['my'], j['turn']) for k, j in best.items() if 'node' in j})
    low = {(n['x'], n['y'], n['dx'], n['dy']) for n in Graph(op, 2, {}).nodes}
    base = [(n['x'], n['y'], n['dx'], n['dy']) in low for n in full.nodes]
    owner = {}
    for t in range(2, op.turns + 1):
        at = [(p[t - 1], op.by[k[0]]['side']) for k, p in path.items() if p[t - 1]]
        key = id(op.front_on(t))
        if key not in owner:
            owner[key] = [op.side_on(t, n['mx'], n['my']) for n in full.nodes]
        reach = [[k for d, k in sorted((math.hypot(n['mx'] - p[0], n['my'] - p[1]), k) for k, n in enumerate(full.nodes)
                                       if owner[key][k] == side and abs(n['mx'] - p[0]) < SQ and abs(n['my'] - p[1]) < SQ) if d <= SQ] for p, side in at]
        who = {}

        def seat(i, seen):
            for k in reach[i]:
                if k not in seen and (base[k] or (full.nodes[k]['x'], full.nodes[k]['y']) in need):
                    seen.add(k)
                    if k not in who or seat(who[k], seen):
                        who[k] = i
                        return True
            return False
        for i in range(len(at)):
            seen = set()
            while not seat(i, seen):
                stuck = {i} | {who[k] for k in seen if k in who}        # these units share too few places: open the square most of them want
                want = collections.Counter(q for u in stuck for q in {(full.nodes[k]['x'], full.nodes[k]['y']) for k in reach[u]} if inner(q) and q not in need)
                if not want:
                    break
                need[max(want, key=lambda q: (want[q], sum(home(at[u][0]) == q for u in stuck), q))] = t
                seen = set()
    op.fours = {q: t for q, t in need.items() if inner(q)}
    return op.fours


class Graph:
    def __init__(self, op, inner=None, fours=()):
        self.op = op
        inner = inner or op.d['map'].get('nodes_inner', 'auto')
        if inner not in (2, 4, 'auto'):
            raise OpError('map.nodes_inner must be "auto", 2 or 4')
        self.crowded = crowded(op) if inner == 'auto' else fours
        quarters = ((256, 256), (-256, -256), (-256, 256), (256, -256))   # dy counts southward
        self.nodes, by = [], collections.defaultdict(list)
        for y in range(op.rows):
            for x in range(op.cols):
                edge = x in (0, op.cols - 1) or y in (0, op.rows - 1)
                for dx, dy in quarters[:4 if edge or inner == 4 or (x, y) in self.crowded else 2]:
                    mx, my = x * SQ + 512 + dx, op.H - (y * SQ + 512 + dy)
                    by[x, y].append(len(self.nodes))
                    self.nodes.append(dict(x=x, y=y, dx=dx, dy=dy, edge=int(edge), mx=mx, my=my, side=op.side_at(mx, my),
                                           flags=0, kp=0, uid=-1, who=None, wet=not op.frozen and bool(op.on('water', mx, my))))
        self.by = by
        self.links, self.at = [], [[] for _ in self.nodes]
        for i, a in enumerate(self.nodes):
            for ddx in (-1, 0, 1):
                for ddy in (-1, 0, 1):
                    for j in by.get((a['x'] + ddx, a['y'] + ddy), ()):
                        d = math.hypot(a['mx'] - self.nodes[j]['mx'], a['my'] - self.nodes[j]['my'])
                        if j > i and d <= 1100:
                            self.at[i].append(len(self.links))
                            self.at[j].append(len(self.links))
                            self.links.append([i, j, d / 1000, 0])
        if max(map(len, self.at)) > 32:
            raise OpError('a node has more than 32 links')
        self._terrain()
        self._link_kinds()

    def nearest(self, x, y, ok):
        best = min(((math.hypot(n['mx'] - x, n['my'] - y), j) for j, n in enumerate(self.nodes) if ok(n)), default=None)
        return best

    def _terrain(self):
        for poly in self.op.lines.get('woods', []):
            for n in self.nodes:
                if inside(poly, n['mx'], n['my']):
                    n['flags'] |= WOODS
        for key in ('hamlet', 'height'):                           # marks only, without a name on the map: the node nearest the spot
            for x, y in self.op.lines.get(key, []):
                got = self.nearest(x, y, lambda n: True)
                if got and got[0] <= SQ / 2:
                    self.nodes[got[1]]['flags'] |= KINDS[key]
        for p in self.op.places:
            x, y = p['at']
            sq = self.by.get((int(x // SQ), int((self.op.H - y) // SQ)), ())
            for j in sq:
                self.nodes[j]['flags'] |= KINDS[p.get('kind', 'village')]
            if p.get('value'):
                # the points go to the side that holds the place at the start, and two places never share one node
                s = self.op.side_at(x, y)
                got = self.nearest(x, y, lambda n: not n['edge'] and n['side'] == s and not n['kp'])
                if not got or got[0] > SQ:
                    got = self.nearest(x, y, lambda n: not n['edge'] and not n['kp'])
                self.nodes[got[1]]['kp'] = int(p['value'])

    def _trace(self, line, kind):
        pts = []
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            k = max(1, int(math.hypot(x1 - x0, y1 - y0) / 60))
            pts += [(x0 + (x1 - x0) * s / k, y0 + (y1 - y0) * s / k) for s in range(k)]
        pts.append(tuple(line[-1]))
        chain = []
        for x, y in pts:
            c, r = int(x // SQ), int((self.op.H - y) // SQ)
            near = [(math.hypot(self.nodes[j]['mx'] - x, self.nodes[j]['my'] - y), j)
                    for a in (-1, 0, 1) for b in (-1, 0, 1) for j in self.by.get((c + a, r + b), ())]
            j = min(near)[1] if near and min(near)[0] < 700 else None
            if chain and chain[-1] == j:
                continue
            if len(chain) > 1 and chain[-2] == j:       # there and back across a border between two nodes
                chain.pop()
                continue
            chain.append(j)
        i = 0
        while i < len(chain) - 1:
            a = chain[i]
            step = 1
            if a is not None:
                to = {l[0] + l[1] - a: l for l in (self.links[k] for k in self.at[a])}
                for s in (3, 2, 1):
                    if i + s < len(chain) and None not in chain[i:i + s + 1] and chain[i + s] in to:
                        to[chain[i + s]][3] = kind
                        step = s
                        break
            i += step

    def _link_kinds(self):
        """road and highway: as traced. river: hard to cross except at a crossing. big_river: closed except at a crossing.
        soft: areas of wet ground, hard to cross without a road unless frozen. A railway is drawn but is no road for the game."""
        for l in self.op.lines.get('road', []):
            self._trace(l, ROAD)
        for l in self.op.lines.get('highway', []):
            self._trace(l, HIGHWAY)
        rivers = [(a, b, kind) for key, kind in (('big_river', NOWAY), ('river', HARD))
                  for l in self.op.lines.get(key, []) for a, b in zip(l, l[1:])]
        soft = [] if self.op.frozen else [((min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)), p)
                                          for p in self.op.lines.get('soft', [])]
        cross = self.op.lines.get('crossing', [])
        for l in self.links:
            if l[3]:
                continue
            a, b = ((self.nodes[k]['mx'], self.nodes[k]['my']) for k in l[:2])
            lo, hi = (min(a[0], b[0]), min(a[1], b[1])), (max(a[0], b[0]), max(a[1], b[1]))
            for c, d, kind in rivers:
                if max(c[0], d[0]) < lo[0] or min(c[0], d[0]) > hi[0] or max(c[1], d[1]) < lo[1] or min(c[1], d[1]) > hi[1]:
                    continue
                if crosses(a, b, c, d):
                    if not any(seg_dist(q, a, b) < 300 for q in cross):
                        l[3] = kind
                    break
            if soft and not l[3]:
                pts = [(a[0] + (b[0] - a[0]) * k / 10, a[1] + (b[1] - a[1]) * k / 10) for k in range(11)]
                if sum(any(m[0] <= x <= m[2] and m[1] <= y <= m[3] and inside(p, x, y) for m, p in soft) for x, y in pts) >= 5:
                    l[3] = HARD                                   # half the way or more through wet ground

    def front_nodes(self, side=None):
        out = set()
        for i, j, _, _ in self.links:
            a, b = self.nodes[i], self.nodes[j]
            if a['side'] != b['side'] and not a['edge'] and not b['edge']:
                out |= {i, j}
        return {k for k in out if side is None or self.nodes[k]['side'] == side}


def place(op, g):
    """every headquarters and battle group on the free node of its own side nearest its position; shortest moves first"""
    jobs = []
    for f in op.forms:
        turn = int(f.get('turn', 1))
        if f.get('hq'):
            jobs.append(dict(f=f, what='hq', k=0, at=f['hq'], turn=turn))
        for k, b in enumerate(f['groups']):
            jobs.append(dict(f=f, what='group', k=k, at=b['at'], turn=int(b.get('turn', turn))))
    pairs = []
    for i, j in enumerate(jobs):
        late = j['turn'] > 1
        for k, n in enumerate(g.nodes):
            if n['side'] == j['f']['side'] and (n['edge'] or not late) and not n['wet']:
                d = math.hypot(n['mx'] - j['at'][0], n['my'] - j['at'][1])
                pairs.append((late, d, i, k))
    pairs.sort()
    done = set()
    for late, d, i, k in pairs:
        if i in done or g.nodes[k]['who'] is not None:
            continue
        done.add(i)
        jobs[i].update(node=k, shift=d)
        g.nodes[k]['who'] = i
    return jobs


# ================================================================ template formations
class Library:
    def __init__(self, folder):
        self.files = {}
        for p in sorted(glob.glob(os.path.join(folder, '**', '*.campack2'), recursive=True)):
            self.files.setdefault(os.path.basename(p)[:-9], p)
        if not self.files:
            raise OpError(f'no .campack2 files under {folder}')
        self.packs = {}

    def pack(self, name):
        if name not in self.files:
            raise OpError(f'template pack {name} not found; there are: {", ".join(self.files)}')
        if name not in self.packs:
            self.packs[name] = Pack(self.files[name])
        return self.packs[name]

    def squads(self):
        s = set()
        for name in self.files:
            try:
                root = self.pack(name).root
            except (ValueError, struct.error):          # being written, or not an operation: matters only if a formation uses it
                continue
            for n in P.walk(root):
                if n.name == 'pool':
                    s |= {r[0][1] for r in n.rows}
        return s


class Pack:
    def __init__(self, path):
        self.items = P.read_pack(path)
        self.blob = {(n, l): d for n, _, l, d in self.items}
        self.name, self.root = P.load(self.blob['desc', 'loc_def'])
        self.text = {l: P.load_text(self.blob['text', 'loc_' + l])[1] for l in ('eng', 'rus')}
        self.T = {l: dict(v) for l, v in self.text.items()}
        self.camp = self.root.kids[0]
        self.res = self.root.kid('reserves')
        self.act = self.root.kid('act_platoons')
        self.members = collections.defaultdict(list)
        for a in self.act.kids:
            self.members[a.get('pool')].append(a)


def is_hq(p):
    return p.kid('slots') is None and p.get('code') & 0xfff == 0 and unfcc(p.get('real_type')) == 'CAMP'


def is_group(p):
    return p.kid('slots') is not None


def count(row):
    return row[1][1][0]


# ================================================================ build
class Build:
    def __init__(self, op):
        self.op, self.notes = op, []
        self.lib = Library(op.path(op.d['packs']))
        self.base = self.lib.pack(op.d['base'])
        self.known = self.lib.squads()
        self.g = Graph(op)
        self.jobs = place(op, self.g)
        lost = [j for j in self.jobs if 'node' not in j]
        if lost:
            raise OpError('no free node for ' + ', '.join(f'{j["f"]["id"]} {j["what"]}' for j in lost))
        self.text = {'eng': {}, 'rus': {}}
        self.uids, self.codes, self.names, self.made, self.ai = set(), set(), set(), {}, {}
        self.res, self.act = [], []
        self._reserves()
        self._formations()
        self._slots()

    # ---- text
    def say(self, key, pair):
        if len(key) > 31:
            raise OpError(f'text key longer than 31 characters: {key}')
        for l, v in zip(('eng', 'rus'), pair):
            self.text[l][key] = [fold(x) for x in (v if isinstance(v, list) else [v])]

    # ---- the two headquarters reserves with the air support
    def _reserves(self):
        air = self.op.d.get('air', {})
        for f in self.base.res.kids:
            if f.name not in TOP:
                continue
            self.res.append(f.copy())
            self.codes.add(f.get('code'))
            self.ai[f.name] = f.get('ai') if f.get('ai') != fcc('USER') else fcc('RGK' if 'ra' in f.name else 'OKH')
            side = 'USSR' if f.name == TOP[0] else 'GER'
            src = [p for p in self.base.members[f.name] if unfcc(p.get('real_type')) == 'AIR']
            want = air.get(side, [])
            if len(want) > len(src):
                self.notes.append(f'air support {side}: {len(want)} asked, the base pack has {len(src)}')
            for p, t in zip(src, want):
                q = p.copy()
                self.uids.add(q.get('uid'))
                self.names.add(q.name)
                self.act.append((q, dict(arrive=int(t))))

    def _code(self):
        c = next(c for c in range(1, 4096) if c not in self.codes)
        self.codes.add(c)
        return c

    def _high(self):
        """a free upper part for the unit numbers of one formation"""
        used = {u >> 12 for u in self.uids}
        h = 0x400 + 16 * len(self.res)
        while h in used:
            h += 1
        return h

    def _name(self, n):
        n = n[:31]
        k, m = 2, n
        while m in self.names:
            m = f'{n[:31 - len(str(k))]}{k}'
            k += 1
        self.names.add(m)
        return m

    # ---- formations
    def _formations(self):
        order, left = [], list(self.op.forms)
        while left:
            ready = [f for f in left if not f.get('parent') or f['parent'] in {o['id'] for o in order}]
            if not ready:
                raise OpError('parent formation missing or circular: ' + ', '.join(f['id'] for f in left))
            order += ready
            left = [f for f in left if f not in ready]
        for n, f in enumerate(order):
            self._formation(n, f)

    def _formation(self, n, f):
        fid, side = f['id'], f['side']
        try:
            pname, tname = f['from'].split(':')
        except (KeyError, ValueError):
            raise OpError(f'{fid}: "from" must be "<pack>:<formation>"')
        tp = self.lib.pack(pname)
        T = tp.res.kid(tname)
        if T is None:
            raise OpError(f'{fid}: no formation {tname} in {pname}')
        if T.get('side') != fcc(side):
            raise OpError(f'{fid}: template {tname} is on the other side')
        F = T.copy()
        F.name = 'p_' + fid
        names = two(f['name'])
        F.set('name', 'op_' + fid)
        self.say('op_' + fid, names)
        F.set('parent', 'p_' + f['parent'] if f.get('parent') else '')
        F.set('ext_code', int(re.sub(r'\D', '', f['name'] if isinstance(f['name'], str) else f['name'][0])[:4] or 0))
        F.set('code', self._code())
        ai = f.get('ai') or f'{side[0]}{n:02X}'
        if len(ai) > 4 or fcc(ai) in self.ai.values():
            raise OpError(f'{fid}: AI name {ai} is used twice or longer than 4 characters')
        self.ai[F.name] = fcc(ai)
        self.res.append(F)
        members = [] if f.get('empty') else tp.members[tname]
        keep, drop = f.get('keep'), f.get('drop')
        members = [p for p in members if is_hq(p) or is_group(p) or
                   (not keep or re.search(keep, p.name)) and not (drop and re.search(drop, p.name))]
        groups = [p for p in members if is_group(p)]
        want = f['groups']
        fresh = bool(want) and not groups                       # guns, Flak, engineers without a battle group of their own: make one a company
        if fresh:
            lead = [p for p in members if unfcc(p.get('real_type')) == 'COMC']
            some = next((p for v in tp.members.values() for p in v if is_group(p) and p.get('side') == fcc(side)), None)
            if len(lead) < len(want) or some is None:
                raise OpError(f'{fid}: {len(want)} battle groups, but the template {tname} has {len(lead)} companies with a command platoon' +
                              ('' if lead else '; such a unit fights through its observers, see "supports"'))
            for c in lead[:len(want)]:
                line = [p for p in members if p is not c and not is_hq(p) and p.get('code') & 0xff0 == c.get('code') & 0xff0
                        and unfcc(p.get('real_type')) in ('SUP', 'SUPM', 'STR', 'UNI', 'SCT')][:7]
                if not line:
                    raise OpError(f'{fid}: the company of {c.name} has only its command, too little for a battle group')
                b = some.copy()
                b.name = c.name + '_group'
                b.set('str_sprite', line[0].get('str_sprite'))
                b.set('bg', line[0].get('real_type'))
                b.kid('slots').rows = [[cell(P.K_STR, x.name), cell(P.K_UINT, fcc(o))] for x, o in
                                       [(c, 'COM')] + [(x, unfcc(x.get('real_type'))) for x in line]]
                groups.append(b)
        if f.get('hq') and not any(is_hq(p) for p in members):
            raise OpError(f'{fid}: template {tname} has no headquarters')
        hi, made, tmap, calls = self._high(), [], {}, self.op.pools(f)
        plain = [p for p in members if not is_group(p)]
        for p in plain + [groups[min(k, len(groups) - 1)] for k in range(len(want))]:
            q = p.copy()
            tail = self._tail(p.name, tname)
            gk = None
            if is_group(p):
                gk = sum(1 for m in made if is_group(m[0]))
                tail = f'g{gk + 1}'
                q.set('code', 0xf01 + gk)
            q.name = self._name(f'{fid}_{tail}')
            if gk is None:
                tmap[p.name] = q.name
            code = q.get('code') & 0xfff
            u = hi << 12 | code
            while u in self.uids:
                u += 0x1000
            self.uids.add(u)
            q.set('uid', u)
            info = dict(f=f, tpl=p, tform=tname, group=gk)
            made.append((q, info))
            self._platoon_text(f, names, p, q, gk, tp, want)
            pools = ['p_' + i for i in (calls[gk] if gk is not None else [fid])]
            for k, slot in enumerate(('pool', 'pool2', 'pool3', 'pool4')):
                q.set(slot, pools[k] if k < len(pools) and (k == 0 or is_group(q)) else '')
            if f.get('strength') and q.get('params')[0]:
                q.set('params', f['strength'])
        self.made[fid] = dict(members=[m[0] for m in made], tmap=tmap, tform=tname, tpack=pname)
        for q, info in made:
            if info['group'] is not None:
                info['group'] = want[info['group']]
            for old, new in f.get('swap', {}).items():
                for r in (q.kid('pool').rows if q.kid('pool') else []):
                    if r[0][1] == old:
                        r[0] = cell(P.K_STR, new)
        self._vehicles(f, [q for q, _ in made if not is_group(q)])
        # platoons that lost all their squads are left out
        for q, info in made:
            pool = q.kid('pool')
            if not is_group(q):
                if not pool or not pool.rows:
                    self.made[fid]['members'].remove(q)
                    continue
                total = sum(count(r) for r in pool.rows)
                if q.get('max_squads') < total:
                    q.set('max_squads', total)
                for r in pool.rows:
                    if r[0][1] not in self.known:
                        raise OpError(f'{fid}: squad {r[0][1]} is in none of the template packs')
            self.act.append((q, info))

    @staticmethod
    def _tail(name, tform):
        pre = tform[2:] + '_'
        return name[len(pre):] if name.startswith(pre) else re.sub(r'^(ra|we|wer)_', '', name)

    def _platoon_text(self, f, names, p, q, gk, tp, want):
        old = p.get('name')
        if gk is not None:
            g = want[gk]
            lab = two(g['name']) if g.get('name') else [f'{gk + 1}/{names[0]}', f'{gk + 1}/{names[1]}']
            up = self.op.by[f['parent']]['name'] if f.get('parent') else None
            up = two(up) if up else None
            key = 'op_' + q.name
            q.set('name', key[:31])
            self.say(key[:31], [[f'{up[i]}, {lab[i]}' if up else lab[i], lab[i]] for i in (0, 1)])
            return
        if old not in tp.T['eng']:
            return                                      # a name of the game's own text files
        key = ('op_' + q.name)[:31]
        q.set('name', key)
        out = []
        own = tp.T['eng'].get('op_' + f['from'].split(':')[-1][2:], [''])[0]
        # observers and sappers of another unit that serve in this formation keep that unit's name, as in the game's own packs
        guest = re.search(r'_fo_\w+_\d+$|_sb_', p.name) and own and ', ' in tp.T['eng'][old][0] and tp.T['eng'][old][0].split(', ')[0] != own
        for l, nm in zip(('eng', 'rus'), names):
            v = list(tp.T[l].get(old, tp.T['eng'][old]))
            if guest:
                pass
            elif len(v) > 1:
                v = [v[0], nm]
            elif ', ' in v[0]:
                v = [f'{nm}, {v[0].split(", ", 1)[1]}']
            out.append(v)
        self.say(key, out)

    def _vehicles(self, f, plats):
        """bring the number of squads / vehicles of a kind to the wanted figure, command vehicles counted"""
        for name, want in f.get('vehicles', {}).items():
            rx = re.compile('^' + re.escape(name) + r'(_[bcr]?com)?$')
            rows = [(p, r, not rx.match(r[0][1]).group(1)) for p in plats if p.kid('pool')
                    for r in p.kid('pool').rows if rx.match(r[0][1])]
            if not rows:
                raise OpError(f'{f["id"]}: no {name} in the template to count')
            have = sum(count(r) for _, r, _ in rows)

            def put(r, n):
                r[1] = cell(P.K_ARR, (n,) + tuple(r[1][1][1:]))
            while have > want:
                line = [x for x in rows if x[2] and count(x[1]) > 0] or [x for x in rows if count(x[1]) > 0]
                p, r, _ = max(line, key=lambda x: (count(x[1]), rows.index(x)))
                put(r, count(r) - 1)
                have -= 1
            while have < want:
                line = [x for x in rows if x[2]]
                p, r, _ = min(line or rows, key=lambda x: count(x[1]))
                if count(r) >= 5:
                    self.notes.append(f'{f["id"]}: {have} {name} instead of {want}; the template has too few platoons')
                    break
                put(r, count(r) + 1)
                have += 1
            for p in plats:
                if p.kid('pool'):
                    p.kid('pool').rows = [r for r in p.kid('pool').rows if count(r) > 0]

    # ---- battle group slots: every slot names a platoon of this operation, once
    def _slots(self):
        plat = {q.name: q for q, _ in self.act}
        taken = set()
        jobs = []
        for q, info in self.act:
            if not is_group(q):
                continue
            fid = info['f']['id']
            m = self.made[fid]
            pools = [q.get(k)[2:] for k in ('pool', 'pool2', 'pool3', 'pool4') if q.get(k)]
            for r in q.kid('slots').rows:
                old, new = r[0][1], ''
                if old:
                    for o in pools:
                        if o in self.made and self.made[o]['tpack'] == m['tpack'] and old in self.made[o]['tmap']:
                            new = self.made[o]['tmap'][old]
                            break
                if new and (new in taken or new not in plat):
                    new = ''
                if new:
                    taken.add(new)
                r[0] = cell(P.K_STR, new)
                if not new and (old or unfcc(r[1][1]) == 'SCT'):     # an open scout slot takes an artillery observer
                    jobs.append((q, r, pools))
        # what is still open: the command first, then the platoons of the same company
        rank = {'COM': 0, 'UNI': 1, 'STR': 1, 'SUPM': 1, 'SCT': 2, 'SUP': 3}
        for q, r, pools in sorted(jobs, key=lambda j: rank[unfcc(j[1][1][1])]):
            role = unfcc(r[1][1])
            coy = next((plat[x[0][1]].get('code') & 0xff0 for x in q.kid('slots').rows
                        if unfcc(x[1][1]) == 'COM' and x[0][1]), None)
            best = None
            for o, pool in enumerate(pools if role in ('SCT', 'SUP') else pools[:1]):
                mem = self.made[pool]['members'] if pool in self.made else []
                for p in mem:
                    t = unfcc(p.get('real_type'))
                    if p.name in taken or p.name not in plat or is_group(p) or t not in SLOT[role]:
                        continue
                    if role in ('SCT', 'SUP') and o and t not in ('CTRL', 'SCT'):
                        continue
                    key = [SLOT[role].index(t), o, coy is not None and p.get('code') & 0xff0 != coy, p.get('code')]
                    if role == 'COM':           # a company that still has platoons to lead
                        line = [x for x in mem if x.get('code') & 0xff0 == p.get('code') & 0xff0 and x.name not in taken
                                and unfcc(x.get('real_type')) in ('UNI', 'STR', 'SUPM')]
                        key.insert(0, not line)
                    if best is None or key < best[0]:
                        best = (key, p)
            if best:
                r[0] = cell(P.K_STR, best[1].name)
                taken.add(best[1].name)
            elif role == 'COM':
                raise OpError(f'{q.name}: no command platoon left for this battle group; use fewer groups or a larger template')

        self._attach(plat, taken)
        self._signs(plat)

    def _signs(self, plat):
        """the picture every battle group and headquarters shows on the operation map: a group that of its main arm (its tanks when it is led by a tank command,
        else the kind most of its platoons are, so a rifle company with one mortar platoon stays infantry), a headquarters the flag of its level.
        The game turns the picture into the sign of the chosen set (its tables tm_remap and tm_remap_bg)."""
        def arm(p):
            t, s = unfcc(p.get('real_type')), p.get('str_sprite') or ''
            guns = ' '.join(r[0][1] for r in p.kid('pool').rows)
            if t == 'SCT':
                return 'scouts'
            if t in ('STR', 'SUPM'):
                return t
            if re.search(r'mortar|_pm38|_mt\d|_gr42|_grw', guns) or s == 'plu_mortars':
                return 'mortars'
            return 'rifles' if s in ('plu_rifles', 'plu_smg', 'pl_sdkfz251') and t == 'UNI' else re.sub(r'pl_(zis3|m30|lefh|c17s_howit)$', 'artillery', s)
        rank = ['STR', 'SUPM', 'scouts', 'rifles', 'plu_saps', 'pl_pak40', 'pl_53k', 'artillery', 'pl_flak36', 'mortars']
        level = [(r'\bCoy\b|\bcoy\b', 'plu_commander'), (r'\b(Bn|MRB)\b|^I+/|dug-in StuG|reserve$|Aslt Guns$', 'plu_bn'), (r'Rgt|Regt|artillery$|(RR|AR|GR|TR|LAR|HAR|MtrR|HowR|PzGR|SPGR)\b', 'plu_rgt'),
                 (r'Bde\b', 'plu_bde'), (r'\b(RC|TC)\b|Corps', 'plu_corp'), (r'\b(RD|GD)\b|Div\b', 'plu_div')]
        for q, info in self.act:
            if is_hq(q):
                name = two(info['f']['name'])[0]
                key = info['f'].get('sign') or next((k for r, k in level if re.search(r, name)), None)
                if key:
                    q.set('str_sprite', key)
                continue
            if not is_group(q):
                continue
            mem = [plat[r[0][1]] for r in q.kid('slots').rows if r[0][1] in plat]
            lead = [p for p in mem if unfcc(p.get('real_type')) in ('COM', 'COMC')][:1]
            line = [p for p in mem if unfcc(p.get('real_type')) not in ('COM', 'COMC', 'CTRL', 'CAMP', 'REP')]
            if not line:
                continue
            kinds = collections.Counter(arm(p) for p in line)
            tanks = [a for a in ('STR', 'SUPM') if a in kinds] if lead and 'tank' in (lead[0].get('str_sprite') or '') else []
            main = tanks[0] if tanks else min(kinds, key=lambda a: (-kinds[a], rank.index(a) if a in rank else 99))
            of = collections.Counter(p.get('str_sprite') for p in line if arm(p) == main)
            q.set('str_sprite', 'plu_mortars' if main == 'mortars' else of.most_common(1)[0][0])

    def _attach(self, plat, taken):
        """platoons of other units inside battle groups: the ones asked for with "attach", then for every artillery unit one observer
        in a battle group that may call on it, as in the game's own operations, so that its guns take part"""
        groups = [(q, info['f'], [q.get(k)[2:] for k in ('pool', 'pool2', 'pool3', 'pool4') if q.get(k)]) for q, info in self.act if is_group(q)]
        seen, kept = collections.Counter(), set()
        unit = {p.name: o for o, m in self.made.items() for p in m['members']}

        def spare(q, f, asked):
            """the row of a full battle group to give up: a second observer of a unit, else a scout platoon lent by another unit,
            for a platoon asked for by hand any observer or scout"""
            riding = collections.Counter(unit.get(r[0][1]) for g, _, _ in groups for r in g.kid('slots').rows
                                         if r[0][1] in plat and unfcc(plat[r[0][1]].get('real_type')) == 'CTRL')
            best = None
            for r in q.kid('slots').rows:
                p = plat.get(r[0][1])
                if p is None or p.name in kept or unfcc(r[1][1]) != 'SCT':
                    continue
                kind, home = unfcc(p.get('real_type')), unit[p.name]
                rank = 0 if kind == 'CTRL' and riding[home] > 1 else 1 if kind == 'SCT' and home != f['id'] else 2 if asked else None
                if rank is not None and (best is None or rank < best[0]):
                    best = (rank, r)
            return best and best[1]

        def ride(q, f, p, asked=False):
            kind = unfcc(p.get('real_type'))
            rows = q.kid('slots').rows
            r = next((r for r in rows if not r[0][1] and kind in SLOT[unfcc(r[1][1])]), None)
            if r is None:
                if len(rows) < 8:
                    r = [None, None]
                    scouts = [i for i, x in enumerate(rows) if unfcc(x[1][1]) == 'SCT'] if kind == 'CTRL' else []
                    rows.insert(scouts[-1] + 1 if scouts else len(rows), r)      # observers right behind the scouts, as in the game's own groups
                else:
                    r = spare(q, f, asked)
                    if r is None:
                        return False
                    taken.discard(r[0][1])
                r[1] = cell(P.K_UINT, fcc('SCT' if kind == 'CTRL' else kind))
            r[0] = cell(P.K_STR, p.name)
            taken.add(p.name)
            kept.add(p.name)
            return True

        def free(o, kinds):
            return [p for p in self.made[o]['members'] if p.name in plat and p.name not in taken and unfcc(p.get('real_type')) in kinds] if o in self.made else []
        for q, f, _ in groups:
            k = seen[f['id']]
            seen[f['id']] += 1
            for o in f['groups'][k].get('attach', []):
                o, _, one = o.partition(':')                    # "unit:platoon" names the platoon, else the first free one
                got = free(o, ('SUP', 'SUPM', 'STR', 'UNI')) or free(o, ('CTRL', 'SCT'))
                if one:
                    # a named platoon may be of any kind, an observer too
                    got = [p for p in free(o, ('SUP', 'SUPM', 'STR', 'UNI', 'CTRL', 'SCT')) if p.name == f'{o}_{one}']
                    if not got:                                 # an observer that already rides in another battle group changes over
                        got = [p for p in self.made.get(o, {}).get('members', []) if p.name == f'{o}_{one}' and p.name in plat and p.name not in kept and unfcc(p.get('real_type')) == 'CTRL']
                        for r in (r for g, _, _ in groups for r in g.kid('slots').rows if got and r[0][1] == got[0].name):
                            r[0] = cell(P.K_STR, '')
                    if not got:
                        raise OpError(f'{q.name}: {o} has no free platoon {one} to attach')
                if not got:                                     # all of them stand in the unit's own battle groups: lend the last one of the fullest
                    lend = [(len(v), v[-1]) for g, h, _ in groups if h['id'] == o for v in
                            [[r for r in g.kid('slots').rows if r[0][1] in plat and r[0][1] not in kept
                              and unit[r[0][1]] == o and unfcc(plat[r[0][1]].get('real_type')) in ('SUP', 'SUPM', 'STR', 'UNI')]] if len(v) > 1]
                    if not lend:
                        raise OpError(f'{q.name}: {o} has no platoon left to attach')
                    row = max(lend, key=lambda x: x[0])[1]
                    got = [plat[row[0][1]]]
                    row[0] = cell(P.K_STR, '')
                if not ride(q, f, got[0], True):
                    raise OpError(f'{q.name}: no room for a platoon of {o}, a battle group has at most 8; attach fewer')
        fights = {unit for unit, m in self.made.items() if any(p.name in taken for p in m['members'])}
        for o in self.made:
            if o in fights or all('_fo_' in p.name for p in free(o, ('CTRL',))):       # observers of corps guns inside a division wait in its reserve, as in the game
                continue
            for q, f, pools in sorted((g for g in groups if o in g[2]), key=lambda g: sum(bool(r[0][1]) for r in g[0].kid('slots').rows)):
                if ride(q, f, free(o, ('CTRL',))[0]):
                    break

    # ---- one side's pack
    def side(self, side):
        op, g, base = self.op, self.g, self.base
        own, foe = side, 'USSR' if side == 'GER' else 'GER'
        root = base.root.copy()
        camp = root.kids[0]
        oid = f'{op.id}_{SIDES[side][2]}'
        c0, r0 = op.d['map'].get('first_cell', [1, 1])
        bcd = lambda n: int(str(n), 16)
        for k, v in dict(chap_id=op.d['chapter'], polygon=op.polygon,
                         camp_area=(c0, r0, c0 + op.cols // 2 - 1, r0 + op.rows // 2 - 1), user_side=SIDES[own][1], enemy_side=SIDES[foe][1],
                         date_beg=bcd(op.start.strftime('%Y%m%d')), time_beg=bcd(op.start.strftime('%H%M')), turns=op.turns,
                         hours_per_turn=op.hours, op_id=oid, shared=oid, op_num=1 if side == 'GER' else 0, block_user_ctrl=False).items():
            camp.set(k, v)
        goals = op.goals.get(side)
        if goals:
            # the game's newer count: own objectives for a side in place of the general weights (bits 0x3000000 of features)
            for k in ('score_wei_base', 'score_wei_ext_01', 'score_wei_ext_02'):
                camp.set(k, (0.0,) * 4)
            camp.set('score_bonus', (0, 0, 0, 0))
            camp.set('camp_params', (1.0, 1.0, 0.0, 0.0))
            camp.set('features', camp.get('features') | 0x3000000)
            for k in GOALS:
                camp.set('ns_' + k, tuple(float(x) for x in goals.get(k, (0, 0, 0, 0))))
        root.kid('reserves').kids = res = [f.copy() for f in self.res]
        for f in res:
            f.set('ai', self.ai[f.name] if f.get('side') == fcc(SIDES[foe][1]) else 'USER')
        # platoons and where they stand
        where = {}
        for j in self.jobs:
            where[j['f']['id'], j['what'], j['k']] = j
        occupied, acts, pos = {}, [], []
        for q0, info in self.act:
            q = q0.copy()
            q.set('ai', self.ai[q.get('pool')] if q.get('side') == fcc(SIDES[foe][1]) else 'USER')
            u, xy, turn = q.get('uid'), (-1, -1, -1), (1,)
            if 'arrive' in info:
                turn = (info['arrive'], 1)
            else:
                f, j = info['f'], None
                if is_group(q):
                    j = where[f['id'], 'group', next(k for k, b in enumerate(f['groups']) if b is info['group'])]
                elif is_hq(info['tpl']) and f.get('hq'):
                    j = where[f['id'], 'hq', 0]
                if j:
                    n = g.nodes[j['node']]
                    occupied[j['node']] = u
                    xy, turn = (n['x'], n['y'], j['node']), (j['turn'],)
            acts.append(q)
            pos.append([cell(P.K_ARR, (u,) + xy), cell(P.K_ARR, turn)])
        group_kinds(acts)
        root.kid('act_platoons').kids = acts
        root.kid('plat_pos').rows = pos
        rows = []
        for i, n in enumerate(g.nodes):
            # as in the game's own operations: units come in from the map edge, but no way leads back out to it
            go = [k for k in g.at[i] if n['edge'] or not g.nodes[g.links[k][0] + g.links[k][1] - i]['edge']]
            ids = go + [-1] * (32 - len(go))
            rows.append([cell(P.K_ARR, (n['x'], n['y'], len(go), n['edge'])),
                         cell(P.K_ARR, (SIDES[n['side']][0], 0, 0, n['flags'] | n['kp'] << 11)),
                         cell(P.K_ARR, (occupied.get(i, -1), -1, -1, -1)), cell(P.K_VEC, (n['dx'], 0, n['dy'])), cell(P.K_VEC, 0)]
                        + [cell(P.K_ARR, ids[k:k + 4]) for k in range(0, 32, 4)])
        root.kid('mg_nodes').rows = rows
        root.kid('mg_links').rows = [[cell(P.K_ARR, (i, j, 1 if g.nodes[i]['edge'] != g.nodes[j]['edge'] else 2, k)), cell(P.K_VEC, c)]
                                     for i, j, c, k in g.links]
        # ... and a row for every battle group and headquarters it binds: (marker, (its number, side of the line))
        root.kid('tac_limits').rows = [[cell(P.K_STR, b['name']), cell(P.K_ARR, (q0.get('uid'), b['flag'][info['f']['id']], 0, 0))]
                                       for b in limits(op) if b['name'] for q0, info in self.act if info.get('f') and info['f']['id'] in b['flag']
                                       and (is_group(q0) or is_hq(info['tpl']))]     # the game binds battle groups and headquarters only
        text = {l: dict(v) for l, v in self.text.items()}

        def say(key, pair):
            for l, v in zip(('eng', 'rus'), pair):
                text[l][key] = [fold(x) for x in (v if isinstance(v, list) else [v])]
        marks = []
        for k, p in enumerate(op.places):
            nm, h = two(p['name']), p.get('kind') == 'height'
            key = f'op_tm_{k:02d}'
            say(key, [('h. ', 'выс. ')[i] + nm[i] if h else nm[i] for i in (0, 1)])
            x, y = p['at'][0], op.H - p['at'][1]
            marks.append([cell(P.K_VEC, (x % 2048, 0, y % 2048)), cell(P.K_VEC, (130 if h else 40 + 14 * len(nm[0]), 0, 110)),
                          cell(P.K_ARR, (c0 + int(x // 2048), r0 + int(y // 2048), 2 if h else 3 if p.get('value', 0) >= 4 or p.get('main') else 1, 1)),
                          cell(P.K_STR, key)])
        # boundaries: a marker gives the line, as in the game's operations of 17 July (new version) and October 1941
        bound = [b for b in limits(op) if b['name']]
        for b in bound:
            x, y = min(max(b['mid'][0], 1), op.W - 1), op.H - min(max(b['mid'][1], 1), op.H - 1)
            marks.append([cell(P.K_VEC, (x % 2048, 0, y % 2048)), cell(P.K_VEC, (500, 0, 25, math.atan2(b['u'][0], -b['u'][1]))),
                          cell(P.K_ARR, (c0 + int(x // 2048), r0 + int(y // 2048), 3, 2)), cell(P.K_STR, b['name'])])
        root.kid('tac_markers').rows = marks
        # weather and briefing of every turn
        w = op.d.get('weather', 'clear')
        w = w if isinstance(w, list) else [w] * (op.turns + 1)
        if len(w) != op.turns + 1:
            raise OpError(f'weather needs {op.turns + 1} entries: the start of every turn and the end of the last')
        if set(w) - WEATHER:
            raise OpError(f'weather {", ".join(sorted(set(w) - WEATHER))} is not known to the game: use ' + ', '.join(sorted(WEATHER)))
        shown = sketch_turns(op, side)
        root.kid('frames').rows = [[cell(P.K_STR, f'brief_{t:02d}' if t in shown else ''), cell(P.K_STR, w[t - 1]), cell(P.K_STR, w[t])] +
                                   [cell(P.K_UINT, v) for v in ((op.clock(t).date() - op.start.date()).days, t - 1, 0, 0)]
                                   for t in range(1, op.turns + 1)]
        # posture of the computer's side
        rows = []
        for f in op.forms:
            if f['side'] != foe or f.get('empty'):
                continue
            a, sd = self.ai['p_' + f['id']], fcc(SIDES[foe][1])
            # As the game's own scripted operation: every formation starts on HOLD and never gets an attack stance here.
            # A script order sets the stance itself, with its target (attack = ATAK, recon = PICK, move = MOVE, retreat = RET);
            # an attack stance without a target would let the computer choose where to attack.
            # On the first turn without an order the formation is put on DEF, which ends the order and keeps it where it is.
            given = {t: {o[0] for o in os_ if o[1] == f['id']} for t, os_ in op.orders.items()}
            rows.append(('HOLD', a, 1, sd))
            for t in range(2, op.turns + 1):
                if given.get(t - 1) and not given.get(t):
                    rows.append(('DEF', a, t, sd))
        root.kid('ai_orders').rows = [[cell(P.K_ARR, fcc(k)), cell(P.K_ARR, (a, t, sd))] for k, a, t, sd in rows]
        # planned fire: off-map guns or aircraft of a side on one square and turn, the same rows in both packs, as in the game's
        # Kolomak and Andreevka (1943): (kind, column, row from the north, 0x1000003), (0, turn, side that fires)
        root.kid('ai_orders').rows += [[cell(P.K_ARR, (fcc(FIRE[k]), int(x // 1024), int((op.H - y) // 1024), 0x1000003)), cell(P.K_ARR, (0, t, fcc(SIDES[s][1])))]
                                       for t, k, s, x, y in fires(op)]
        Texts(op).fill(side, say)
        keep = {}
        for l in text:                      # names of the base pack that its unused pool list still points to
            src = dict(base.text[l])
            keep[l] = [(k, src[k]) for k in ('spec_syms_freq',) if k in src] + list(text[l].items())
            pool = P.load(base.blob['div_pool', 'loc_def'])[1]
            for n in P.walk(pool):
                if n.type == 1 and n.rows and any(r[0] == 'name' for r in n.rows):
                    k = n.get('name')
                    if k in src and k not in text[l]:
                        text[l][k] = src[k]
                        keep[l].append((k, src[k]))
        script = Script(op, self.ai, text['eng'], side, shown).data(say)
        for l in text:
            have = {k for k, _ in keep[l]}
            keep[l] += [(k, v) for k, v in text[l].items() if k not in have]
        new = {('desc', 'loc_def'): P.dump(base.name, root), ('scripts', 'loc_def'): script,
               ('text', 'loc_eng'): P.dump_text('loc_eng', keep['eng']), ('text', 'loc_rus'): P.dump_text('loc_rus', keep['rus'])}
        items = [(n, k, l, new.get((n, l), d)) for n, k, l, d in base.items]
        have = {l for n, _, l, _ in items if n == 'text'}
        kind = next(k for n, k, l, _ in items if n == 'text')
        at = max(i for i, it in enumerate(items) if it[0] == 'text') + 1
        # the game's own packs carry 13 languages; where no translation is given the English text stands in
        items[at:at] = [('text', kind, l, P.dump_text(l, keep['eng'])) for l in LANGS if l not in have]
        return oid, P.pack_bytes(items)


TANK_SIGNS = ('pl_t34', 'pl_t70', 'pl_pz3', 'pl_pz4', 'pl_pz5', 'pl_tiger', 'pl_mk', 'pl_kv', 'pl_is')


def group_kinds(acts):
    """What a battle group is for the game (bg): tanks TNK (German) or TANK (Soviet), guns SUP, assault guns SUPM, scouts SCT, infantry and engineers UNI."""
    by = {a.name: a for a in acts}
    for g in acts:
        if not is_group(g):
            continue
        kinds = collections.Counter(unfcc(by[n].get('real_type')) for n, _ in g.kid('slots').table() if n in by)
        kinds = collections.Counter({k: v for k, v in kinds.items() if k in ('UNI', 'SUP', 'SUPM', 'SCT', 'STR')})
        sign = g.get('str_sprite') or ''
        if sign.startswith(TANK_SIGNS):
            kind = 'TNK' if g.get('side') == GER else 'TANK'
        elif sign in ('plu_commander', 'plu_saps') or not kinds:
            kind = 'UNI'
        elif kinds['UNI'] and sign.startswith('plu_') and sign != 'plu_mortars':
            kind = 'SCT' if kinds['SCT'] > kinds['UNI'] else 'UNI'
        else:
            kind = kinds.most_common(1)[0][0]
        g.set('bg', kind)


# ================================================================ briefings
UNIT_RULES_STOP = True       # True: a mixed battle group, a group without commander and a formation without vehicles stop the build
# squads that carry others: lorries, cars and carriers of the game and of the 1944 mod
TRANSPORT = re.compile(r'opel_blitz|zis5|gazmm|gaz66|landrover$|jwillys|sdkfz25|m3a1_scout|btr60|m113|kubel|schwimm|stude')
LANGS = ['loc_ukr', 'loc_rus', 'loc_eng', 'loc_bul', 'loc_ger', 'loc_dut', 'loc_ita', 'loc_fra', 'loc_spa', 'loc_bra', 'loc_por', 'loc_pol', 'loc_cze']
STAMP = re.compile(r'^\s*\d{1,2}[:.]\d{2}(\s*(h|ч\.?))?\s*,\s*\d{1,2}\.?\s+[^\s.,]+\s*(\d{4}\s*(г\.?)?)?\s*[.:]\s*')


FIRE = {'arty': 'ARTY', 'bomb': 'BOMB'}


def fires(op):
    """"fire": {"turn": [["arty" or "bomb", "GER" or "USSR" (who fires), x, y], ...]}, metres from the SW corner"""
    out = []
    for t, v in (op.d.get('fire') or {}).items():
        for k, s, x, y in v:
            if k not in FIRE or s not in SIDES or not 1 <= int(t) <= op.turns or not (1024 <= x < op.W - 1024 and 1024 <= y < op.H - 1024):
                raise OpError(f'fire on turn {t}: {k} {s} {x}, {y} is not possible (kind arty or bomb, side, turn 1 to {op.turns}, inside the outer ring)')
            out.append((int(t), k, s, x, y))
    return sorted(out)


def limits(op):
    """the boundaries as the game enforces them (read in its program, routine 1800da5e0): a boundary is ONE straight line
    across the whole map, given by a marker (a point and an angle), and a row for every platoon it binds, with the side of
    the line that platoon must keep to. The computer then never chooses a target node on the other side.
    A drawn boundary is usually bent, so for each formation named in "between" (or "keeps": binds one side only) the
    straight line is chosen among the drawn line's own pieces and its chord: the one nearest to the drawn line that leaves
    every group and every order target of that formation, and of all under it, on its own side. A formation for which no
    such line exists is not bound, so a boundary never stops an order of the plan.
    Returns [dict(name, own, mid, u, flag={formation id: 0 or 1}, tops=[ids], loose=[ids not bound], bend=metres)]."""
    out, n = [], 0
    for k, b in enumerate(op.d.get('boundaries', [])):
        line = [tuple(q[:2]) for q in b.get('line', [])]
        if len(line) < 2 or b.get('drawn_only'):
            continue
        own = two(b.get('name', f'boundary {k + 1}'))[0]

        def beside(x, y):                                          # > 0: right of the drawn line, by its nearest piece
            best = None
            for (ax, ay), (bx, by) in zip(line, line[1:]):
                L2 = (bx - ax) ** 2 + (by - ay) ** 2 or 1
                t = min(max(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / L2, 0), 1)
                d = math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))
                if best is None or d < best[0]:
                    best = (d, (x - ax) * (by - ay) - (y - ay) * (bx - ax))
            return best[1]
        cands = []
        for (ax, ay), (bx, by) in [(line[0], line[-1])] + list(zip(line, line[1:])):
            L = math.hypot(bx - ax, by - ay)
            if L >= 200:
                u = ((bx - ax) / L, (by - ay) / L)
                right = lambda x, y, a=(ax, ay), u=u: (x - a[0]) * u[1] - (y - a[1]) * u[0]
                cands.append(dict(mid=((ax + bx) / 2, (ay + by) / 2), u=u, right=right, bend=max(abs(right(x, y)) for x, y in line)))
        cands.sort(key=lambda c: c['bend'])
        tops = list(dict.fromkeys(list(b.get('between', [])) + list(b.get('keeps', []))))
        under, pts = collections.defaultdict(list), collections.defaultdict(list)
        for f in op.forms:
            q = f
            while q and q['id'] not in tops:
                q = op.by.get(q.get('parent'))
            if not q:
                continue
            under[q['id']].append(f['id'])
            here = [g['at'][:2] for g in f.get('groups', []) if isinstance(g.get('at'), (list, tuple))]
            if isinstance(f.get('hq'), (list, tuple)):
                here.append(f['hq'][:2])
            pts[q['id']] += [(v, True) for v in here]
            pts[q['id']] += [((o[2], o[3]), False) for os_ in op.orders.values() for o in os_ if len(o) == 4 and o[1] == f['id']]
        chosen, loose = {}, []
        for top in tops:
            start = [beside(*v) for v, first in pts[top] if first]
            if not start:
                continue
            keep = 0 if sum(v > 0 for v in start) * 2 >= len(start) else 1      # the game: 0 keeps to the right, 1 to the left
            fit = next((j for j, c in enumerate(cands)
                        if all((c['right'](*v) > (-150 if first else 0)) if keep == 0 else (c['right'](*v) < (150 if first else 0))
                               for v, first in pts[top])), None)
            if fit is None:
                loose.append(top)
            else:
                chosen.setdefault(fit, {}).update({fid: keep for fid in under[top]})
        for j, flag in sorted(chosen.items()):
            n += 1
            out.append(dict(name=f'bnd_{n:02d}', own=own, mid=cands[j]['mid'], u=cands[j]['u'], flag=flag, bend=cands[j]['bend'],
                            tops=[t for t in tops if t in flag], loose=[]))
        if loose or not chosen:
            out.append(dict(name=None, own=own, flag={}, tops=[], loose=loose, bend=0))
    return out


def drawn_sketches(op):
    """sketches drawn by hand, ready-made: {"ready": true, "GER": {"1": [items], "4": [items]}, "USSR": {...}}, named by
    "sketch": {"file": "..."} or found as drawn-briefings/<battle>/sketches.json two folders above the operation.
    A found file counts only with "ready": true. Items, in the map's metres with y from the south edge:
    {"line": [[x, y], ...], "col": "ff0000", "w": 1, "dash": false, "head": false}, {"area": [[x, y], ...], "col": "0000ff"},
    {"text": [x, y], "en": "...", "ru": "...", "size": 1.0, "col": "292929"} with x, y the middle of the name."""
    if not hasattr(op, '_drawn'):
        named = op.d.get('sketch', {}).get('file')
        if named:
            path = [os.path.join(op.dir, named)]
            if not os.path.exists(path[0]):
                raise OpError(f'{op.id}: the sketch file {named} is not there')
        else:
            path = [os.path.join(op.dir, '..', '..', 'drawn-briefings', n, 'sketches.json') for n in (os.path.basename(op.dir), op.id)]
        op._drawn = {}
        for q in path:
            if os.path.exists(q):
                d = json.load(open(q, encoding='utf-8'))
                if named or d.get('ready') is True:
                    # sizes on the screen: the game's own sketches use text_scale 0.5 to 0.7 and a line_scale of 1.5 on a tall map
                    op._drawn_scale = (float(d.get('text_scale', 0.6)), float(d.get('line_scale', 1.4)))
                    op._drawn = {sd: {int(t): v for t, v in d[sd].items()} for sd in ('GER', 'USSR') if d.get(sd)}
                break
    return op._drawn


def sketch_turns(op, side):
    """the turns that get a new sketch: the first, and every turn on which the plan changes (an order to a new target).
    "sketch": {"turns": [1, 4, 9]} in the operation file names them by hand."""
    sk = op.d.get('sketch', {})
    if drawn_sketches(op).get(side):
        return sorted(t for t in drawn_sketches(op)[side] if 1 <= t <= op.turns)
    if sk.get('turns'):
        return sorted({1} | {int(t) for t in sk['turns'] if 1 <= int(t) <= op.turns})
    both = sk.get('both_plans', False)
    out, last = [1], {}
    for t in range(1, op.turns + 1):
        new = 0
        for o in op.orders.get(t, []):
            if len(o) != 4 or o[1] not in op.by or not (both or op.by[o[1]]['side'] == side):
                continue
            sq = (int(o[2] // SQ), int(o[3] // SQ))
            new += last.get(o[1]) != sq
            last[o[1]] = sq
        # the game redraws on about half of the turns: here when two or more formations get a new target,
        # or one after three turns with the same sketch. Orders in between are drawn on the sketch before.
        if t > 1 and (new >= 2 or new and t - out[-1] >= 4):
            out.append(t)
    return out


class Texts:
    # the order kinds the game's program knows, and the stance each one sets: attack ATAK, recon PICK, move MOVE, retreat RET
    VERB = {'attack': ('attack towards', 'атака, направление:'), 'move': ('move to', 'выдвижение в район:'),
            'recon': ('probe towards', 'разведка боем, направление:'), 'retreat': ('fall back to', 'отход в район:')}
    WIND = [('east', 'к востоку'), ('north-east', 'к северо-востоку'), ('north', 'к северу'), ('north-west', 'к северо-западу'),
            ('west', 'к западу'), ('south-west', 'к юго-западу'), ('south', 'к югу'), ('south-east', 'к юго-востоку')]

    def __init__(self, op):
        self.op = op

    def where(self, x, y, l):
        if not self.op.places:
            return f'{x / 1000:.0f}/{y / 1000:.0f}'
        p = min(self.op.places, key=lambda p: math.hypot(p['at'][0] - x, p['at'][1] - y))
        d = math.hypot(p['at'][0] - x, p['at'][1] - y)
        nm = two(p['name'])[l]
        if p.get('kind') == 'height':
            nm = ('h. ', 'выс. ')[l] + nm
        if d < 1200:
            return nm
        w = self.WIND[round(math.degrees(math.atan2(y - p['at'][1], x - p['at'][0])) / 45) % 8][l]
        return (f'{nm} ({d / 1000:.0f} km {w})', f'{nm} ({d / 1000:.0f} км {w})')[l]

    def tasks(self, t, side, l):
        got = collections.OrderedDict()
        for kind, fid, x, y in self.op.orders.get(t, []):
            f = self.op.by[fid]
            if f['side'] == side:
                got.setdefault((kind, self.where(x, y, l)), []).append(two(f['name'])[l])
        return [f'{", ".join(v)} - {self.VERB[k][l]} {w}' for (k, w), v in got.items()]

    def when(self, t, l):
        c = self.op.clock(t)
        return f'{c:%H:%M}, {c.day} {MONTH[c.month][l]}'

    def fill(self, side, say):
        op, d = self.op, self.op.d.get('text', {})
        foe = 'USSR' if side == 'GER' else 'GER'
        c = op.start
        date = [f'{MONTH[c.month][0]} {c.day}, {c.year}', f'{c.day} {MONTH[c.month][1]} {c.year}']
        title = two(d.get('title', op.id))
        for key, s in (('op_name', 'USSR'), ('op_name1', 'GER')):
            sub = two(d.get('forces', {}).get(s, ''))
            say(key, [f'{title[l]}\n\x06{date[l]}\n{chr(4 if s == "USSR" else 7)}{sub[l]}' for l in (0, 1)])
        camp = op.campaign
        name = two(camp['title'] if camp else d.get('chapter', op.d['chapter']))
        name = [re.sub(r',?\s+%s,?\s+%d$' % (m, c.year), '', v, flags=re.I) for v, m in zip(name, (MONTH[c.month][0], r'\w+'))]
        month = (f'{MONTH[c.month][0]}, {c.year}', f'{MONTH_RU[c.month]} {c.year} г.')
        say('op_chap', [f'{name[l]}\n\x06{month[l]}\n\x06' + ('USSR - Germany', 'СССР - Германия')[l] for l in (0, 1)])
        last = camp and op.id == camp['operations'][-1]
        # the game keeps the story of one historical unit here (shown with that unit), not the outcome of the campaign
        story = d.get('unit_story')
        say('op_hist_bkgnd', [['', two(story)[l]] if story else [''] for l in (0, 1)])
        hand = d.get('briefings', {})
        full = {'GER': [[], []], 'USSR': [[], []]}
        for s in ('GER', 'USSR'):
            back = two(d.get('background', {}).get(s, title))
            if camp and op.id == camp['operations'][0] and camp.get('introduction', {}).get(s):
                back = two(camp['introduction'][s])             # the campaign opens with its introduction
            for b in camp.get('between_battles', []) if camp else []:
                if b['before'] == op.id:
                    back = [f'{x}\n\n{y}' for x, y in zip(two(b['text']), back)]
            end = self.closing(s)
            for l in (0, 1):
                full[s][l].append(back[l])
                for t in range(1, op.turns + 1):
                    # only what was written for this side and turn; the game prints date, hour and turn itself,
                    # never lists the script, and a quiet turn has no text
                    h = hand.get(str(t), {}).get(s)
                    full[s][l].append(STAMP.sub('', two(h)[l], count=1) if h else '')
                full[s][l].append(end[l])                       # after the last turn: what happened then
        say('op_canvas', full['USSR'])
        say('op_canvas1', full['GER'])

    def closing(self, side):
        op, d, camp = self.op, self.op.d.get('text', {}), self.op.campaign
        c = d.get('closing')
        if isinstance(c, dict):
            c = c.get(side)
        if not c and camp and op.id == camp['operations'][-1]:
            c = camp.get('historical_outcome')
        return two(c) if c else ['', '']


# ================================================================ briefing sketches and the computer's orders (AZSC)
class Script:
    NAMES = 'break brush call commit_lines commit_text dump font line line_scale line_style log order pen polygon ret text text_color text_scale'.split()
    OP = {n: i for i, n in enumerate(NAMES)}
    COL = {'GER': 0xff3333ff, 'USSR': 0xffff0000}

    SIZE = {'corps': 1.4286, 'division': 1.0, 'regiment': 0.7143, 'battalion': 0.5714}

    def __init__(self, op, ai, eng, side='GER', shown=None):
        self.op, self.ai, self.side = op, ai, side
        self.shown = shown or list(range(1, op.turns + 1))
        self.both = op.d.get('sketch', {}).get('both_plans', False)
        kids = collections.defaultdict(list)
        for f in op.forms:
            if f.get('parent'):
                kids[f['parent']].append(f)
        self.rank = {}
        for f in op.forms:                                         # size of a name by its rank, as the game writes them
            lv = f.get('level')
            if lv in ('army', 'corps') or any(kids.get(q['id']) for q in kids.get(f['id'], [])):
                self.rank[f['id']] = 'corps'
            elif lv == 'division' or kids.get(f['id']):
                self.rank[f['id']] = 'division'
            else:
                self.rank[f['id']] = 'battalion' if lv == 'battalion' else 'regiment'

    def i(self, name, *args):
        return (self.OP[name], list(args))

    def pt(self, x, y):
        return [(0, x / self.op.W), (0, y / self.op.H)]           # lines count y from the south edge

    def stroke(self, pts, col, width=0.003774, head=0.0, dash=False):
        # the first value of pen: 3 = a dashed line, as in the game's own sketches
        return [self.i('pen', (3, 3) if dash else (4, 0), (4, col), (0, width)), self.i('line_style', (3, 1), (0, 0.0), (3, 1), (0, head)),
                self.i('line', *[v for p in pts for v in self.pt(*p)])]

    def dashed(self, pts, col):
        return self.stroke(pts, col, dash=True)

    def area(self, pts, col):
        return [self.i('brush', (4, col)), self.i('polygon', *[v for q in pts for v in self.pt(*q)])]

    def label(self, say, key, name, x, y, size, anchor=0, col=0xff333333, fixed=False):
        """a name with its left end (anchor 0) or its middle (anchor 1) at x, y; text boxes count y from the north edge"""
        op, nm = self.op, two(name)
        say(key, nm)
        k = size / 0.7143
        w, h = (0.075 * len(nm[0]) + 0.03) * k / op.cols, 0.018 * k
        cx = x / op.W + (0 if anchor else w / 2)
        cx, cy = min(max(cx, w / 2), 1 - w / 2), min(max(1 - y / op.H, h), 1 - h)
        for k in range(1, 1 if fixed else 9):                      # names do not lie on each other; a hand-placed name stays
            if not any(abs(cx - bx) < (w + bw) / 2 and abs(cy - by) < h + bh for bx, by, bw, bh in self.boxes):
                break
            cy = min(max(cy + (2 * h if k % 2 else -2 * h) * ((k + 1) // 2), h), 1 - h)
        self.boxes.append((cx, cy, w, h))
        return [self.i('text_color', (4, col)), self.i('text', (2, key), (0, cx - w / 2), (0, cy - h), (0, cx + w / 2), (0, cy + h), (0, size), (4, 0), (3, 3))]

    def place(self, f, t, follow):
        """where a formation stands on turn t: the middle of its groups, or the target of its last order before t"""
        here = [b['at'] for b in f.get('groups', []) if isinstance(b.get('at'), (list, tuple)) and int(b.get('turn', f.get('turn', 1))) <= t]
        if not here:
            return None
        p = [sum(v[k] for v in here) / len(here) for k in (0, 1)]
        if follow:
            for u in range(1, t):
                for o in self.op.orders.get(u, []):
                    if len(o) == 4 and o[1] == f['id']:
                        p = [o[2], o[3]]
        return p

    def draw(self, t, say):
        """the plan of one side: areas and names of the formations, start lines and arrows of the orders, objectives,
        heights and boundaries. Of the other side only where its divisions stood at the start, unless "both_plans" is set."""
        op, out, texts = self.op, [], []
        self.boxes = []
        ready = drawn_sketches(op).get(self.side, {}).get(t)
        if ready is not None:                                      # drawn by hand: taken as it is, in its own order
            rgb = lambda it, d: 0xff000000 | int(str(it.get('col', d)), 16)
            for k, it in enumerate(ready):
                if 'line' in it:
                    out += self.stroke(it['line'], rgb(it, '000000'), width=0.003774 * float(it.get('w', 1)),
                                       head=0.0264 if it.get('head') else 0.0, dash=bool(it.get('dash')))
                elif 'area' in it:
                    out += self.area(it['area'], rgb(it, '000000'))
                elif 'text' in it:
                    texts += self.label(say, f'opb_d{t:02d}_{k:03d}', [it['en'], it.get('ru') or it['en']], it['text'][0], it['text'][1],
                                        float(it.get('size', 1.0)), anchor=1, col=rgb(it, '333333'), fixed=True)
            return out + texts + [self.i('commit_lines'), self.i('commit_text'), self.i('ret')]
        C, BLACK = self.COL, 0xff000000
        nxt = min((u for u in self.shown if u > t), default=op.turns + 1)
        for line, s, off in ((l, s, o) for l in (op.front_on(t)['front'] if op.draw_front else []) for s, o in (('GER', -90), ('USSR', 90))):
            side = []
            for a, b in zip(line, line[1:]):
                L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
                nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
                mid = ((a[0] + b[0]) / 2 + nx * 150, (a[1] + b[1]) / 2 + ny * 150)
                k = off if op.side_on(t, *mid) == 'USSR' else -off
                side += [(a[0] + nx * k, a[1] + ny * k), (b[0] + nx * k, b[1] + ny * k)]
            clamp = lambda p: (min(max(p[0], 0), op.W), min(max(p[1], 0), op.H))
            out += self.stroke([clamp(p) for p in side], C[s], dash=s != self.side)
        for k, b in enumerate(op.d.get('boundaries', [])):       # boundaries between formations: thin black lines
            if b.get('side') in (None, self.side) or self.both:
                out += self.stroke([tuple(p) for p in b['line']], BLACK, width=0.00132)
                if b.get('name'):
                    q = b['line'][len(b['line']) // 2]
                    texts += self.label(say, f'opb_bnd_{k:02d}', b['name'], q[0] + 120, q[1] + 160, self.SIZE['battalion'])
        # where everybody stands
        spot, div, corps = {}, collections.defaultdict(list), collections.defaultdict(list)
        for f in op.forms:
            mine = f['side'] == self.side
            p = self.place(f, t, mine or self.both)
            if p is None:
                continue
            spot[f['id']] = p
            top = f
            while self.rank[top['id']] not in ('division', 'corps') and top.get('parent') in op.by:
                top = op.by[top['parent']]
            if self.rank[top['id']] in ('division', 'corps'):
                div[top['id']].append(p)
            while top.get('parent') in op.by:                      # the corps above: only its name, in the middle of its troops
                top = op.by[top['parent']]
                if self.rank[top['id']] == 'corps':
                    corps[top['id']].append(p)
        for fid, ps in corps.items():
            if True:
                texts += self.label(say, 'opb_' + fid[:26], op.by[fid].get('short') or op.by[fid]['name'], sum(p[0] for p in ps) / len(ps),
                                    sum(p[1] for p in ps) / len(ps) + (900 if op.by[fid]['side'] == 'USSR' else -900), self.SIZE['corps'], anchor=1)
        for fid, ps in div.items():                                # a division: a dashed oval round its regiments, with its name
            f = op.by[fid]
            if self.rank[fid] == 'corps' or (len(ps) == 1 and self.rank[fid] != 'division'):
                continue                                           # corps troops and lone units get no oval
            cx, cy = sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)
            rx = min(max(max(abs(p[0] - cx) for p in ps) + 300, 520), 2400)
            ry = min(max(max(abs(p[1] - cy) for p in ps) + 300, 420), 2400)
            cx, cy = min(max(cx, rx), op.W - rx), min(max(cy, ry), op.H - ry)
            out += self.stroke([(cx + rx * math.cos(a * math.pi / 18), cy + ry * math.sin(a * math.pi / 18)) for a in range(37)], C[f['side']], dash=True)
            texts += self.label(say, 'opb_' + fid[:26], f.get('short') or f['name'], cx, cy + ry - 150, self.SIZE['division' if len(ps) > 1 or self.rank[fid] == 'division' else 'regiment'], anchor=1)
        named = set()
        for f in op.forms:                                         # own regiments: a small sign where they stand
            if f['id'] not in spot or (f['id'] in div and self.rank[f['id']] == 'division' and len(div[f['id']]) > 1) or not (f['side'] == self.side or self.both):
                continue
            p, c, r = spot[f['id']], C[f['side']], 130
            if f.get('arm') == 'tank':
                out += self.area([(p[0] + r, p[1]), (p[0], p[1] + r * .6), (p[0] - r, p[1]), (p[0], p[1] - r * .6)], c)
            else:
                out += self.stroke([(p[0] + r * math.cos(a * math.pi / 8), p[1] + r * math.sin(a * math.pi / 8)) for a in range(17)], c)
        flags, moved = {}, set()
        for u in range(t, nxt):                                    # the orders until the next sketch
            for o in op.orders.get(u, []):
                if len(o) != 4 or o[1] not in spot or not (op.by[o[1]]['side'] == self.side or self.both):
                    continue
                kind, fid, x, y = o
                f, p = op.by[fid], spot[fid]
                c, L = C[f['side']], math.hypot(x - p[0], y - p[1])
                if L < 500:
                    continue
                ux, uy = (x - p[0]) / L, (y - p[1]) / L
                a0, R = math.atan2(uy, ux), 330
                if kind == 'attack' and fid not in moved:          # start line: an arc that bulges towards the objective
                    out += self.stroke([(p[0] + R * math.cos(a0 + d * math.pi / 180), p[1] + R * math.sin(a0 + d * math.pi / 180)) for d in range(-80, 81, 10)], c)
                s0 = (p[0] + ux * R, p[1] + uy * R) if fid not in moved else tuple(p)
                moved.add(fid)
                spot[fid] = [x, y]                                 # a later order in this sketch starts where this one ends
                mid = ((s0[0] + x) / 2 + (y - s0[1]) * .08, (s0[1] + y) / 2 - (x - s0[0]) * .08)
                curve = [((1 - k) ** 2 * s0[0] + 2 * k * (1 - k) * mid[0] + k * k * x, (1 - k) ** 2 * s0[1] + 2 * k * (1 - k) * mid[1] + k * k * y)
                         for k in (j / 24 for j in range(25))]
                out += self.stroke(curve, c, head=0.0264, dash=kind != 'attack')
                if fid not in named and not (fid in div and self.rank[fid] == 'division'):   # only formations with a task are named
                    named.add(fid)
                    texts += self.label(say, 'opb_' + fid[:26], f.get('short') or f['name'], p[0] + 170, p[1] - 60, self.SIZE[self.rank[fid]])
                if kind == 'attack' and op.places:
                    k, pl = min(enumerate(op.places), key=lambda e: math.hypot(e[1]['at'][0] - x, e[1]['at'][1] - y))
                    if math.hypot(pl['at'][0] - x, pl['at'][1] - y) < 700:
                        flags[k] = 'USSR' if f['side'] == 'GER' else 'GER'
        for k, pl in enumerate(op.places):
            x, y = pl['at'][:2]
            if k in flags:                                         # an objective: the flag of the side that holds it, and its name
                c = C[flags[k]]
                out += self.stroke([(x, y), (x, y + 420)], c)
                out += self.area([(x, y + 420), (x + 300, y + 320), (x, y + 220)], c)
            if pl.get('kind') == 'height':                         # heights: a small triangle and the number
                out += self.area([(x - 90, y - 60), (x + 90, y - 60), (x, y + 100)], C[op.side_on(t, x, y)])
            if k in flags or pl.get('kind') == 'height':
                texts += self.label(say, f'opb_pl_{k:02d}', pl['name'], x + 130, y - 110, self.SIZE['battalion'])
        for k, e in enumerate(op.d.get('sketch', {}).get('ways_out', [])):   # where a road leaves the map: a black arrow and the town's name
            x, y = e['at'][:2]
            dx, dy = (-1 if x < SQ else 1 if x > op.W - SQ else 0), (-1 if y < SQ else 1 if y > op.H - SQ else 0)
            if not (dx or dy):
                dy = 1
            a = (min(max(x, 60), op.W - 60), min(max(y, 60), op.H - 60))
            out += self.stroke([(a[0] - dx * 520, a[1] - dy * 520), a], BLACK, width=0.00132, head=0.0191)
            texts += self.label(say, f'opb_way_{k:02d}', e['name'], a[0] - dx * 560 - (560 if dx > 0 else 0), a[1] - dy * 620, self.SIZE['battalion'])
        return out + texts + [self.i('commit_lines'), self.i('commit_text'), self.i('ret')]

    def data(self, say):
        op, i = self.op, self.i
        keys = [f'brief_{t:02d}' for t in self.shown]             # a sketch only where the plan changes
        fn = {f'draw_brief_{t:02d}': self.draw(t, say) for t in self.shown}
        ox, oy = -(op.W / 2 + 1024), -(op.H / 2 + 1024)
        sk = op.d.get('sketch', {})
        ts, ls = getattr(op, '_drawn_scale', (0.4, 1.0)) if drawn_sketches(op).get(self.side) else (0.4, 1.0)
        ts, ls = float(sk.get('text_scale', ts)), float(sk.get('line_scale', ls))
        fn['settings'] = [i('font', (2, 'handw')), i('line_scale', (0, op.W), (0, op.H), (0, ls), (0, ox), (0, oy)),
                          i('text_scale', (0, op.W), (0, op.H), (0, ts), (0, ox), (0, oy)), i('ret')]
        for k in keys:
            fn[k] = [None] * 3
        fn['at_start'] = [i('log', (2, 'at_start()')), i('dump'), i('break')]
        fn['at_end'] = [i('log', (2, 'at_end()')), i('dump'), i('break')]
        fn['turn_any'] = [i('log', (2, 'turn_any()')), i('break')]
        for t in range(1, op.turns + 1):
            rows = [i('order', (2, k), (2, unfcc(self.ai['p_' + f])), (3, int(x // SQ)), (3, int((op.H - y) // SQ)))
                    for k, f, x, y in op.orders.get(t, [])]
            fn[f'turn_{t:02d}'] = [i('log', (2, f'turn_{t:02d}()')), *rows, i('break')]
        start, pos = {}, 0
        for k, v in fn.items():
            start[k] = pos
            pos += len(v)
        for k in keys:
            fn[k] = [i('call', (4, start['settings'])), i('call', (4, start['draw_' + k])), i('break')]
        ins = [x for v in fn.values() for x in v]
        args = list(dict.fromkeys(v for _, a in ins for t, v in a if t == 2))
        names = sorted(fn)
        strs = args + names + self.NAMES
        ix = {s: k for k, s in reversed(list(enumerate(strs)))}
        tags, vals, irec = bytearray(), bytearray(), bytearray()
        for o, a in ins:
            irec += struct.pack('<HHI', o, len(a), len(tags))
            for t, v in a:
                tags.append(t)
                vals += struct.pack('<f', v) if t == 0 else struct.pack('<I', ix[v]) if t == 2 else struct.pack('<i', v) if t == 3 else struct.pack('<I', v)
        ftab = struct.pack(f'<{len(names)}I', *[start[n] for n in names])
        ioff = 0x30 + len(ftab)
        toff = ioff + len(irec)
        soff = toff + len(tags) + len(vals)
        sidx, sdat = bytearray(), bytearray()
        for s in strs:
            e = s.encode('cp1251')
            sidx += struct.pack('<HH', 4 * len(strs) + len(sdat), len(e))
            sdat += e + b'\0'
        if 4 * len(strs) + len(sdat) > 65535:
            raise OpError('too much text in the sketches')
        return struct.pack('<4s11I', b'AZSC', len(args), len(args) + len(names), len(self.NAMES), 0x30, len(names), ioff, len(ins),
                           toff, len(tags), soff, len(strs)) + ftab + irec + tags + vals + sidx + sdat


def read_script(b):
    h = struct.unpack_from('<12I', b, 0)
    strs = [b[h[10] + o:h[10] + o + l].decode('cp1251') for o, l in (struct.unpack_from('<HH', b, h[10] + 4 * i) for i in range(h[11]))]
    names = strs[h[1]:h[2]]
    start = dict(zip(names, struct.unpack_from(f'<{h[5]}I', b, h[4])))
    orders, unended = [], []
    ends = sorted(start.values()) + [h[7]]
    for n, s in start.items():
        if re.match(r'turn_\d+$', n):
            for i in range(s, next(e for e in ends if e > s)):
                o, k, a = struct.unpack_from('<HHI', b, h[6] + 8 * i)
                if strs[h[2] + o] == 'order':
                    v = struct.unpack_from('<4I', b, h[8] + h[9] + 4 * a)
                    orders.append((int(n[5:]), strs[v[0]], strs[v[1]], v[2], v[3]))
            if strs[h[2] + o] not in ('break', 'ret'):
                unended.append(int(n[5:]))
    return names, orders, sorted(unended)


# ================================================================ checks
def check_pack(path, squads=None):
    """[(level, text)] for a finished pack: 'error' = the game crashes or a formation is unusable, 'note' = worth a look"""
    if ('desc', 'loc_def') not in {(n, l) for n, _, l, _ in P.read_pack(path)}:
        return [('error', 'this pack holds no operation (no desc entry)')]
    pk = Pack(path)
    out = []
    err, note = (lambda s: out.append(('error', s))), (lambda s: out.append(('note', s)))
    root = pk.root
    if any(root.kid(k) is None for k in ('reserves', 'act_platoons', 'mg_nodes', 'mg_links', 'plat_pos', 'frames', 'ai_orders')):
        return [('error', 'this pack has no operation map or no units on it')]
    forms = {f.name: f for f in pk.res.kids}
    acts = pk.act.kids
    names = {a.name: a for a in acts}
    nodes = root.kid('mg_nodes').table()
    links = root.kid('mg_links').table()
    turns = pk.camp.get('turns')
    user = pk.camp.get('user_side')
    c0, r0, c1, r1 = pk.camp.get('camp_area')
    cols, rows = (c1 - c0 + 1) * 2, (r1 - r0 + 1) * 2
    # a battle group is one company: its commander, its own platoons, then what is attached.
    # In the game's own 53 operations (game-study/battle-groups): of 1,478 groups led by a company commander 7.8 % hold a line
    # platoon of another line company and 1.5 % two or more; 2 % of all groups have no commander; own platoons stand first in 90 %.
    plat_ = {a.name: a for a in acts if not is_group(a)}
    kind_ = lambda q: unfcc(q.get('real_type'))
    no_com, mixed, late, led_bn = [], [], [], 0
    for a in acts:
        if not is_group(a):
            continue
        rows_ = [(unfcc(sl), plat_.get(nm)) for nm, sl in a.kid('slots').table()]
        com = next((q for sl, q in rows_ if sl == 'COM' and q is not None), None)
        if com is None:
            if any(q is not None for _, q in rows_):
                no_com.append(a.name)
            continue
        if kind_(com) != 'COMC':                               # a battalion staff with its heavy company, as the game has them
            led_bn += 1
            continue
        coy, home = com.get('code') & 0xff0, com.get('pool')
        own = lambda q: q.get('pool') == home and q.get('code') & 0xff0 == coy
        line = [q for _, q in rows_ if q is not None and q is not com and kind_(q) in ('UNI', 'STR')]
        other = [q for q in line if q.get('pool') == home and not own(q) and q.get('code') & 0xf00 and q.get('code') & 0x0f0]
        if other and a.name not in LENT_ON_RECORD:
            mixed.append(f'{a.name} ({com.name} leads {", ".join(q.name for q in other)})')
        order = [own(q) for _, q in rows_ if q is not None and q is not com and kind_(q) not in ('CTRL', 'SCT')]
        if order != sorted(order, reverse=True):
            late.append(a.name)
    # errors once the units of the five battles pass them (24 December: notes, by word of the build thread)
    fault = err if UNIT_RULES_STOP else note
    if no_com:
        fault(f'{len(no_com)} battle groups have no commander: {", ".join(no_com[:6])}{" ..." if len(no_com) > 6 else ""}')
    if mixed:
        fault(f'{len(mixed)} battle groups mix line platoons of different companies (a group is one company with its own commander and '
            f'platoons, then attached heavy weapons and observers): {"; ".join(mixed[:30])}{" ..." if len(mixed) > 30 else ""}')
    if late:
        note(f'{len(late)} battle groups list an attached platoon before the company\'s own: {", ".join(late[:6])}{" ..." if len(late) > 6 else ""}')
    # motorised platoons need vehicles, and the game keeps them in the reserve of the formation (its "pool"), not in the platoon:
    # in its own operations 83 % of the wheeled platoons find trucks there, with a median of 1.6 trucks a platoon (lower quarter 0.9)
    stock = {f.name: sum(r[1][0] for r in (f.kid('pool').table() if f.kid('pool') else []) if TRANSPORT.search(r[0])) for f in pk.res.kids}
    need, inside = collections.defaultdict(collections.Counter), collections.Counter()
    for q in plat_.values():
        if unfcc(q.get('mobility')) != 'WHEL':
            continue
        if any(TRANSPORT.search(r[0]) for r in q.kid('pool').table()):
            inside[q.get('pool')] += 1
        else:
            need[q.get('pool')][kind_(q)] += 1
    word = dict(UNI='line', COMC='company commanders', COM='battalion commanders', CTRL='observers', SUP='heavy weapons', SCT='scouts', CAMP='headquarters and supply')
    bare = {f: k for f, k in need.items() if not stock.get(f)}
    if bare:
        n = sum(sum(k.values()) for k in bare.values())
        worst = sorted(bare.items(), key=lambda x: -sum(x[1].values()))
        fault(f'{n} motorised platoons in {len(bare)} formations have no vehicles, because the reserve of their formation holds none: ' +
            '; '.join(f'{f} ({", ".join(f"{v} {word.get(k, k)}" for k, v in k_.most_common(4))})' for f, k_ in worst[:30]) + (' ...' if len(worst) > 30 else ''))
    thin = [f'{f} ({stock[f]} for {sum(k.values())})' for f, k in need.items() if stock.get(f) and stock[f] < 0.9 * sum(k.values())]
    if thin:
        note(f'{len(thin)} formations hold fewer vehicles than 0.9 for each motorised platoon (the game: median 1.6): {", ".join(thin[:6])}{" ..." if len(thin) > 6 else ""}')
    # boundaries: every row names a marker and a platoon, and the platoon starts on the side it is held to
    if root.kid('tac_limits') is not None and root.kid('tac_limits').rows:
        marks = {r[3]: r for r in root.kid('tac_markers').table()}
        pos_ = {r[0][0]: r for r in root.kid('plat_pos').table()}
        lost, wrong, n = set(), 0, 0
        for name, (uid, flag, _, _) in root.kid('tac_limits').table():
            m, q = marks.get(name), pos_.get(uid)
            if m is None or q is None:
                lost.add(name if m is None else f'platoon {uid}')
                continue
            n += 1
            if q[0][3] < 0:
                continue
            nd = nodes[q[0][3]]
            dx = nd[0][0] * 1024 + 512 + nd[3][0] - ((m[2][0] - c0) * 2048 + m[0][0])
            dz = nd[0][1] * 1024 + 512 + nd[3][2] - ((m[2][1] - r0) * 2048 + m[0][2])
            side_ = -math.cos(m[1][3]) * dx + math.sin(m[1][3]) * dz          # the game's test; z counts from the north
            wrong += (side_ if not flag & 1 else -side_) < -150
        if lost:
            err(f'boundary rows without their marker or platoon: {", ".join(sorted(lost)[:6])}')
        note(f'boundaries: {len({r[0] for r in root.kid("tac_limits").table()})} lines bind {n} platoon rows' +
             (f'; {wrong} platoons start on the wrong side of their line' if wrong else ''))
    if len(names) != len(acts):
        err('two platoons have the same name')
    uids = collections.Counter(a.get('uid') for a in acts)
    for u, n in uids.items():
        if n > 1:
            err(f'unit number {u} is used {n} times')
    for t in TOP:
        if t not in forms:
            note(f'the headquarters reserve {t} is missing')
    for f in forms.values():
        if f.get('parent') and f.get('parent') not in forms:
            err(f'{f.name}: its parent {f.get("parent")} is not in the operation')
    # map
    if {(n[0][0], n[0][1]) for n in nodes} != {(x, y) for x in range(cols) for y in range(rows)}:
        err(f'the map graph does not cover the {cols} x {rows} squares of the area')
    seen = set()
    for k, (l, c) in enumerate(links):
        if not (0 <= l[0] < len(nodes) and 0 <= l[1] < len(nodes)):
            err(f'link {k} leads to a node that does not exist')
        if frozenset(l[:2]) in seen:
            err(f'link {k} is there twice')
        seen.add(frozenset(l[:2]))
    out_links, bad = 0, []
    for i, n in enumerate(nodes):
        ids = [v for c in n[5:] for v in c if v >= 0]
        if len(ids) != n[0][2] or any(k >= len(links) or i not in links[k][0][:2] for k in ids):
            bad.append(i)
        elif not n[0][3]:
            out_links += any(nodes[sum(links[k][0][:2]) - i][0][3] for k in ids)
    if bad:
        err(f'{len(bad)} nodes have a wrong list of links: ' + ', '.join(map(str, bad[:8])) + (' ...' if len(bad) > 8 else ''))
    if out_links:
        note(f'{out_links} inner nodes have a way out to the map edge squares; in the game\'s own operations units only come in from there')
    if links and not any(l[0][3] == ROAD for l in links):
        note('no road links: neighbours cannot join a battle along a road')
    # positions
    pos = {r[0][0]: r for r in root.kid('plat_pos').table()}
    if set(pos) != set(uids):
        err('the list of positions and the list of platoons do not name the same units')
    on, by_uid = {}, {a.get('uid'): a for a in acts}
    for u, (p, t) in pos.items():
        if p[3] < 0 or u not in by_uid:
            continue
        a = by_uid[u]
        if p[3] >= len(nodes) or nodes[p[3]][0][:2] != (p[1], p[2]):
            err(f'{a.name}: its square and its node do not agree')
            continue
        on.setdefault(p[3], []).append(a)
        n = nodes[p[3]]
        if u not in n[2]:
            err(f'{a.name}: stands on node {p[3]}, but the node does not list it')
        if n[1][0] != (GER if a.get('side') == fcc('GER') else USSR):
            err(f'{a.name}: stands on enemy ground')
        if t[0] > 1 and not n[0][3]:
            err(f'{a.name}: arrives on turn {t[0]}, but not on a map edge square')
        if t[0] > turns:
            err(f'{a.name}: arrives on turn {t[0]}, but the operation ends with turn {turns}')
    for i, n in enumerate(nodes):
        who = [u for u in n[2] if u > 0]
        if len(who) > 1:
            err(f'node {i}: {len(who)} units on one spot, ' + ', '.join(by_uid[u].name for u in who if u in by_uid) + '; only one can fight, and opening the operation can crash')
        for u in who:
            if u not in pos or pos[u][0][3] != i:
                err(f'node {i} lists unit {u}, which does not stand there')
    come = sorted(pos[a.get('uid')][1][0] for v in on.values() for a in v if is_group(a) and pos[a.get('uid')][1][0] > 1)
    last = [t for t in come if t > turns - 3]
    if last:
        note(f'{len(last)} of {len(come)} later battle groups arrive on the last three turns')
    air = sorted(t[0] for u, (p, t) in pos.items() if p[3] < 0 and u in by_uid and unfcc(by_uid[u].get('real_type')) == 'AIR')
    if air and air[-1] > turns:
        note(f'{sum(t > turns for t in air)} aircraft units arrive after the last turn')
    if len(air) > 2 and (air.count(1) > 0.6 * len(air) or air.count(turns) > 0.6 * len(air)):
        note(f'{air.count(1)} of {len(air)} aircraft units come on turn 1, {air.count(turns)} on the last turn: spread them')
    # battle groups
    slot_of = {}
    placed = {a.name for v in on.values() for a in v}
    hq_ok = {a.get('pool') for v in on.values() for a in v if is_hq(a)}
    first = {}
    for a in acts:
        if a.get('uid') in pos and pos[a.get('uid')][0][3] >= 0 and is_hq(a):
            first[a.get('pool')] = min(first.get(a.get('pool'), 99), pos[a.get('uid')][1][0])
    # observer teams of another unit (platoons named <holder>_fo_<unit>_<no>) sit in the formation of the division or corps they serve
    teams = collections.Counter(a.get('pool') for a in acts if not is_group(a) and re.search(r'_fo_\w+_\d+$', a.name))
    for h, n in sorted(teams.items()):
        if h not in forms:
            continue
        if h not in hq_ok:
            note(f'{h} holds {n} observer teams of other units but has no headquarters on the map, so no battle group can draw them; '
                 'leave them in the artillery unit and let the regiments name it')
            continue
        deaf = [a.name for a in acts if is_group(a) and a.name in placed and (a.get('pool') == h or (a.get('pool') in forms and forms[a.get('pool')].get('parent') == h))
                and h not in [a.get(k) for k in ('pool', 'pool2', 'pool3', 'pool4')]]
        if deaf:
            note(f'{h} holds {n} observer teams of other units, but {len(deaf)} battle groups of it and its regiments do not name it and cannot draw them: ' +
                 ', '.join(deaf[:6]) + (' ...' if len(deaf) > 6 else ''))
    stray = collections.Counter()
    other, loose = [], []                       # the game's own operations have both, so they load; ours should not
    for a in acts:
        for k in ('pool', 'pool2', 'pool3', 'pool4'):
            if a.get(k) and a.get(k) not in forms:
                err(f'{a.name}: draws from {a.get(k)}, which is not in the operation')
        f = forms.get(a.get('pool'))
        if f and a.get('ai') != f.get('ai') and f.name not in TOP:
            if a.get('side') != user:
                other.append(a.name)
        if a.get('side') == user and unfcc(a.get('ai')) != 'USER':
            if f and unfcc(f.get('ai')) == 'USER':
                stray[f.name] += 1
            else:
                loose.append(a.name)
        if is_group(a):
            rs = a.kid('slots').rows
            if len(rs) > 8:
                note(f'{a.name}: {len(rs)} slots; the game\'s own battle groups have at most 8')
            if a.name in placed and not any(r[0][1] for r in rs):
                err(f'{a.name}: an empty battle group stands on the map')
            pools = {a.get(k) for k in ('pool', 'pool2', 'pool3', 'pool4')}
            odd = [r[0][1] for r in rs if r[0][1] in names and names[r[0][1]].get('pool') not in pools]
            if odd:
                note(f'{a.name}: draws platoons of formations it does not name: ' + ', '.join(odd[:3]))
            if not any(unfcc(r[1][1]) == 'COM' and r[0][1] for r in rs):
                note(f'{a.name}: battle group without a command platoon')
            for r in rs:
                s = r[0][1]
                if not s:
                    continue
                if s not in names:
                    err(f'{a.name}: a slot names {s}, which is not in the operation (crash on loading)')
                    continue
                if s in slot_of:
                    err(f'{s}: in two battle groups, {slot_of[s]} and {a.name}')
                slot_of[s] = a.name
                if s in placed:
                    err(f'{s}: in the battle group {a.name} and on the map as well')
            if a.name in placed:
                if a.get('pool') not in hq_ok:
                    err(f'{a.name}: its formation has no headquarters on the map (unusable, can crash)')
                elif first[a.get('pool')] > pos[a.get('uid')][1][0]:
                    err(f'{a.name}: arrives before the headquarters of its formation')
        else:
            pool = a.kid('pool')
            n = sum(count(r) for r in pool.rows) if pool else 0
            if n > a.get('max_squads'):
                err(f'{a.name}: {n} squads, only {a.get("max_squads")} allowed')
    for k, n in stray.items():
        err(f'{k}: {n} platoons are not under the player though their formation is, so they stay out of the player\'s battles')
    for l, why in ((other, 'have not the AI name of their formation, so its orders do not reach them'), (loose, 'are on the player\'s side but under the computer, as allies')):
        if l:
            note(f'{len(l)} platoons {why}: ' + ', '.join(l[:4]) + (' ...' if len(l) > 4 else ''))
    # battles start between battle groups that are neighbours; one step away they meet on the first move
    nb = collections.defaultdict(set)
    for l, _ in links:
        nb[l[0]].add(l[1])
        nb[l[1]].add(l[0])
    held = {k: nodes[k][1][0] for k in on if k in nb and any(is_group(a) for a in on[k])}
    close = {k for k in held for j in set().union(*(nb[i] for i in nb[k])) if held.get(j, held[k]) != held[k]}
    touch = {k for k in held for j in nb[k] if held.get(j, held[k]) != held[k]}
    note(f'{len(touch)} battle groups touch the enemy at the start, {len(close)} are within one move')
    if held and not close:
        note('no battle group is within one move of the enemy: nothing will happen on the first turns')
    for k in on:
        if not nodes[k][0][3] and any(nodes[j][1][0] != nodes[k][1][0] and not nodes[j][0][3] for j in nb[k]):
            for a in on[k]:
                if is_hq(a):
                    note(f'{a.name}: headquarters at the front line')
    # units that can never take part, and first battles with a single unit a side
    ways = collections.defaultdict(set)
    for k, (l, c) in enumerate(links):
        if l[3] != NOWAY:
            ways[l[0]].add(l[1])
            ways[l[1]].add(l[0])
    part, best = {}, 0                               # the parts of the map that hang together, the largest is the map
    for i in range(len(nodes)):
        if i not in part:
            todo, part[i] = [i], i
            for k in todo:
                for m in ways[k]:
                    if m not in part:
                        part[m] = i
                        todo.append(m)
            if len(todo) > best:
                best, main = len(todo), i
    cut = [a.name for k in on if part[k] != main for a in on[k]]
    if cut:
        err(f'{len(cut)} units cannot reach the rest of the map, no way leads there: ' + ', '.join(cut[:6]))
    idle_bg = [a.name for a in acts if is_group(a) and a.name not in placed]
    if idle_bg:
        note(f'{len(idle_bg)} battle groups never come onto the map: ' + ', '.join(idle_bg[:4]) + (' ...' if len(idle_bg) > 4 else ''))
    by_sq = collections.defaultdict(list)
    for k in held:
        if any(is_group(a) and pos[a.get('uid')][1][0] == 1 for a in on[k]):
            by_sq[nodes[k][0][:2]].append(held[k])
    meet = [(i, j) for i in held for j in ways[i] if i < j and held.get(j, held[i]) != held[i]]
    thin = []
    for i, j in meet:
        x, y = nodes[j][0][:2]
        n = collections.Counter(q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in by_sq.get((x + dx, y + dy), ()))
        if n[GER] < 2 or n[USSR] < 2:
            thin.append(on[i][0].name + ' against ' + on[j][0].name)
    if thin:
        note(f'{len(thin)} of {len(meet)} first contacts have only one battle group on a side near enough to fight: ' + ', '.join(thin[:4]) + (' ...' if len(thin) > 4 else ''))
    named = collections.defaultdict(list)
    for f in forms.values():
        if f.name not in TOP and f.get('name') in pk.T['eng']:
            named[f.get('side'), pk.T['eng'][f.get('name')][0]].append(f.name)
    for (_, nm), v in named.items():
        if len(v) > 1:
            note(f'{len(v)} formations are called "{nm}": ' + ', '.join(v))
    kp = [i for i, n in enumerate(nodes) if n[1][3] >> 11]
    km2 = cols * rows * 1.048576
    if not kp:
        err('no key point: the operation cannot be won')
    elif len(kp) > max(6, 0.16 * km2):
        note(f'{len(kp)} key points on {km2:.0f} km2; the game has about {0.085 * km2:.0f}')
    if squads:
        gone = collections.Counter(r[0][1] for a in acts for k in ('pool',) if a.kid(k) for r in a.kid(k).rows if r[0][1] and count(r) and r[0][1] not in squads)
        if gone:
            err(f'{len(gone)} squads are not in the squad tables of the mod: ' + ', '.join(f'{k} ({n} platoons)' for k, n in gone.most_common(8)))
    called = {a.get(k) for a in acts if is_group(a) for k in ('pool', 'pool2', 'pool3', 'pool4')}
    over = {f.get('parent') for f in forms.values()}
    has = {a.get('pool') for a in acts if not is_group(a)}
    alone = [n for n in forms if n in has and n not in called | over and n not in TOP]
    if alone:
        note(f'{len(alone)} formations can be used by nobody, no battle group names them: ' + ', '.join(alone[:12]) + (' ...' if len(alone) > 12 else ''))
    split = []                                      # the game rings together the battle groups that share a name in pool..pool4
    for n, f in forms.items():
        if n in has:
            below = [a for a in acts if is_group(a) and (a.get('pool') == n or forms.get(a.get('pool')) is not None and forms[a.get('pool')].get('parent') == n)]
            if len(below) > 1 and not any(a.get('pool') != n for a in below):
                continue
            if below and not set.intersection(*({a.get(k) for k in ('pool', 'pool2', 'pool3', 'pool4')} - {''} for a in below)):
                split.append(n)
    if split:
        note(f'{len(split)} formations do not light up as a whole in the game, their battle groups share no name: ' + ', '.join(split[:10]) + (' ...' if len(split) > 10 else ''))
    fights = {r[0][1] for a in acts if is_group(a) for r in a.kid('slots').rows}
    out_ = sorted({a.get('pool') for a in acts if not is_group(a) and not is_hq(a)} - {a.get('pool') for a in acts if a.name in fights} - over - set(alone) - set(TOP))
    if out_ and fights:
        note(f'{len(out_)} formations have no platoon in any battle group, so they do not fight at the start: ' + ', '.join(out_[:12]) + (' ...' if len(out_) > 12 else ''))
    # turns, texts, scripts
    frames = root.kid('frames').table()
    if frames and frames[0][3] != 0:
        err('the first turn must be on day 0')
    if len(frames) != turns:
        err(f'{len(frames)} turn rows for {turns} turns')
    fns, orders, unended = read_script(pk.blob['scripts', 'loc_def'])
    ids = {unfcc(a.get('ai')) for a in acts}
    for r in frames:
        if r[0] and r[0] not in fns:
            err(f'no sketch {r[0]}')
    if not frames or not frames[0][0]:
        err('the first turn has no sketch')
    side_txt = pk.T['eng'].get('op_canvas1' if unfcc(user) == 'GER' else 'op_canvas', [])
    if len(side_txt) != turns + 2:
        err(f'the briefing text has {len(side_txt)} entries; the game wants {turns + 2}: the opening, one for each turn, and the closing text')
    else:
        if not side_txt[-1].strip():
            note('no closing text after the last turn (what happened historically)')
        stamped = [t for t in range(1, turns + 1) if STAMP.match(side_txt[t])]
        if stamped:
            note(f'{len(stamped)} turn texts start with a date and hour; the game prints its own line with date, hour and turn above each text')
    langs = {l for n, _, l, _ in pk.items if n == 'text'}
    if len(langs) < len(LANGS):
        note(f'text in {len(langs)} of the game\'s {len(LANGS)} languages')
    loose = collections.Counter()
    for k, a in root.kid('ai_orders').table():
        k = k if isinstance(k, (tuple, list)) else (k, 0, 0, 0)
        if a[2] != user and unfcc(k[0]) in ('ATAK', 'FREE', 'PICK') and not k[3]:
            loose[unfcc(k[0])] += 1
    if loose:
        note('stances that let the computer choose its own targets: ' + ', '.join(f'{n} {k}' for k, n in loose.items()) +
             '; the game uses them only in operations without script orders')
    if unended:
        note(f'the orders of {len(unended)} turns have no end mark ("break"); harmless, but the game\'s own have one: turn ' + ', '.join(map(str, unended[:8])) + (' ...' if len(unended) > 8 else ''))
    ring, kinds, lost = {}, collections.Counter(), []
    twin = path.replace('_GER.campack2', '_\0').replace('_RUS.campack2', '_GER.campack2').replace('_\0', '_RUS.campack2')
    known = set()                                   # the script serves both sides; in each pack the player's units are called USER
    if twin != path and os.path.exists(twin):
        known = ids | {unfcc(a.get('ai')) for a in Pack(twin).act.kids}
    for t, k, a, x, y in orders:
        if not (0 <= x < cols and 0 <= y < rows):
            err(f'turn {t}: the order to {a} points off the map')
        elif k == 'attack' and (x in (0, cols - 1) or y in (0, rows - 1)):
            ring[t, a] = 1
        kinds[k] += 1
        if known and a not in known:
            lost.append(f'turn {t} {a}')
    if orders:
        note('orders: ' + ', '.join(f'{n} {k}' for k, n in kinds.most_common()) + ('; recon is an attacking order too (stance PICK in the game\'s program), it does not keep a unit out of battle' if kinds.get('recon') else ''))
    if lost:
        err(f'{len(lost)} orders reach nobody, no platoon has that AI name: ' + ', '.join(lost[:4]) + (' ...' if len(lost) > 4 else ''))
    if ring:
        note(f'{len(ring)} attacks aim at the outer ring of squares, where nothing can be fought over: ' +
             ', '.join(f'turn {t} {a}' for t, a in list(ring)[:4]) + (' ...' if len(ring) > 4 else ''))
    idle = {unfcc(a[0]) for k, a in root.kid('ai_orders').table() if a[0] and a[2] != user and unfcc(a[0]) not in ids}
    if idle:
        note(f'posture rows for {len(idle)} AI names without a platoon here (left over from the template)')
    miss = [f.get('name') for f in forms.values() if f.get('name') not in pk.T['eng']]
    if miss:
        note('no name text for ' + ', '.join(miss))
    return out


EVIDENCE = {'R', 'V', 'E'}
HQ_BACK = {'regiment': 1500, 'artillery': 3500, 'division': 2500}
SPLIT = {'regiment': 1700, 'artillery': 1700, 'battalion': 800}       # how far a battle group may stand from the nearest other of its unit; 1700 lets places in neighbouring squares count as together


def check_op(op, g, jobs):
    """the placement rules, on the operation file"""
    out = []
    err, note = (lambda s: out.append(('error', s))), (lambda s: out.append(('note', s)))
    cap, unmarked, ground = int(op.d.get('max_shift', 700)), [], collections.defaultdict(list)
    if op.terrain_note:
        note(op.terrain_note)
    trench = {'fit': op.works['fit'] + [dict(w, pts=dense(w['line'], 60), days=0) for w in op.d.get('defences', [])], 'later': op.works['later']}
    ahead, inside_ = collections.defaultdict(list), collections.defaultdict(list)
    for j in jobs:
        f = j['f']
        what = 'headquarters' if j['what'] == 'hq' else f'battle group {j["k"] + 1}'
        x, y = j['at']
        if not (0 <= x <= op.W and 0 <= y <= op.H):
            err(f'{f["id"]}: {what} lies off the map')
        elif op.side_at(x, y) != f['side'] and j['turn'] == 1:
            note(f'{f["id"]}: {what} lies on enemy ground')
        if 'node' not in j:
            err(f'{f["id"]}: no free place for {what}')
            continue
        if j['shift'] > cap:
            note(f'{f["id"]}: {what} stands {j["shift"]:.0f} m from its position')
        n = g.nodes[j['node']]
        ev = (f.get('hq_evidence') if j['what'] == 'hq' else f['groups'][j['k']].get('evidence')) or '?'
        who = f'{f["id"]} {what} ({ev})'
        if 0 <= x <= op.W and 0 <= y <= op.H and op.on('water', x, y) and not op.frozen:
            ground['position given in water (the unit is placed beside it)'].append(who)
        if op.on('marsh', n['mx'], n['my']) and not op.frozen:
            ground['in marsh' if f.get('arm') != 'tank' else 'armour in marsh'].append(who) if j['what'] == 'group' or f.get('arm') == 'tank' else ground['headquarters in marsh'].append(who)
        if op.built(n['mx'], n['my']):
            ground['on a building'].append(who)
        if f.get('arm') == 'tank' and op.on('woods', n['mx'], n['my']) > 100:
            ground['armour more than 100 m inside thick woods'].append(who)
        if f.get('level') == 'artillery' and j['what'] == 'group' and op.on('woods', n['mx'], n['my']) > 100:
            ground['guns more than 100 m inside thick woods'].append(who)
        if j['turn'] == 1 and j['what'] == 'group':
            me = (n['mx'], n['my'])
            mine = line_dist(me, op.front)
            for cls, works in trench.items():
                near = [q for w in works if w['side'] == f['side'] for q in w['pts'] if math.dist(q, me) < 600]
                if near:
                    gap = min(line_dist(q, op.front) for q in near) - mine
                    if gap > 150:
                        ahead[cls].append(f'{who}, {gap:.0f} m')
                if any(math.dist(q, me) < 80 for w in works if w['side'] != f['side'] for q in w['pts']):
                    inside_[cls].append(who)
        if (j['f']['hq_evidence'] if j['what'] == 'hq' and 'hq_evidence' in f else
                j['f']['groups'][j['k']].get('evidence') if j['what'] == 'group' else None) not in EVIDENCE:
            unmarked.append(f'{f["id"]} {what}')
        if j['what'] == 'hq' and j['turn'] == 1:
            n = g.nodes[j['node']]
            d = line_dist((n['mx'], n['my']), op.front)
            if d < HQ_BACK[f.get('level', 'regiment')]:
                note(f'{f["id"]}: headquarters only {d:.0f} m behind the front')
    for k, v in ground.items():
        note(f'{k}: {len(v)} units: ' + ', '.join(v[:8]) + (' ...' if len(v) > 8 else ''))
    wet = sum(1 for n in g.nodes if n['wet'])
    if wet:
        note(f'{wet} places lie in a pond or river; units are kept off them')
    if not op.land:
        note('no ground.json: units are not checked against water, marsh, woods and buildings (see `opkit.py ground`)')
    # an attack ordered at a square with no enemy in it, while one stands in the square beside it, starts a fight no neighbour can join
    # checked on the first turn only, when every place is known
    stand = collections.defaultdict(set)
    for j in jobs:
        if 'node' in j and j['turn'] == 1:
            stand[j['f']['side']].add((g.nodes[j['node']]['x'], g.nodes[j['node']]['y']))
    beside = []
    for o in op.orders.get(1, []):
        if o[0] == 'attack' and o[1] in op.by and 0 <= o[2] < op.W and 0 <= o[3] < op.H:
            goal, foes = (int(o[2] // SQ), int((op.H - o[3]) // SQ)), stand['GER' if op.by[o[1]]['side'] == 'USSR' else 'USSR']
            if goal not in foes and any(max(abs(q[0] - goal[0]), abs(q[1] - goal[1])) == 1 for q in foes):
                beside.append(f'{o[1]} (square {goal[0] + 1}/{goal[1] + 1})')
    if beside:
        note(f'{len(beside)} attacks of turn 1 aim at a square with no enemy in it while one stands in the next square; aim at the enemy\'s own square, '
             'or the fight may start alone (from the game\'s program, not seen in play): ' + ', '.join(beside))
    if unmarked:
        note(f'{len(unmarked)} positions without evidence (R recorded, V village or sector, E estimate): ' + ', '.join(unmarked[:6]) +
             (' ...' if len(unmarked) > 6 else ''))
    # what the person asked for on every map: headquarters behind their own units, every formation in a sector of its own
    at = collections.defaultdict(lambda: dict(hq=None, group=[]))
    for j in jobs:
        if j['turn'] == 1 and 'node' in j:
            n = g.nodes[j['node']]
            q = (n['mx'], n['my'])
            if j['what'] == 'hq':
                at[j['f']['id']]['hq'] = q
            else:
                at[j['f']['id']]['group'].append(q)
    for fid, a in at.items():
        if a['hq'] and a['group']:
            mine, own = line_dist(a['hq'], op.front), [line_dist(q, op.front) for q in a['group']]
            if mine <= min(own):
                err(f'{fid}: the headquarters stands in front of its battle groups ({mine:.0f} m from the front, they {min(own):.0f} m)')
            elif mine < statistics.median(own):
                note(f'{fid}: the headquarters stands in front of some of its battle groups')
    # groups of one unit stand together: a regiment within 1500 m, a battalion within 800 m, unless the file says why not (`apart`)
    split = collections.defaultdict(list)
    for j in jobs:
        if j['what'] == 'group' and j['turn'] == 1 and 'node' in j:
            split[j['f']['id']].append((j['k'], (g.nodes[j['node']]['mx'], g.nodes[j['node']]['my'])))
    for fid, l in split.items():
        f = op.by[fid]
        far = SPLIT.get(f.get('level', 'regiment'))
        if far is None or len(l) < 2:
            continue
        lone = [(k, min(math.dist(q, r) for k2, r in l if k2 != k)) for k, q in l]
        lone = [f'group {k + 1} stands {d:.0f} m from the nearest other' for k, d in lone if d > far and not f['groups'][k].get('apart')]
        if lone:
            note(f'{fid}: split up, ' + ', '.join(lone) + f'; groups of one {f.get("level", "regiment") if f.get("level") == "battalion" else "regiment"} belong within {far} m. '
                 'Move it, or give the group "apart" with the recorded reason')
    line = [fid for fid, a in at.items() if len(a['group']) > 1 and op.by[fid].get('arm') != 'tank']
    for x, y in itertools.combinations(line, 2):
        if op.by[x]['side'] != op.by[y]['side']:
            continue
        p, q = (list(itertools.combinations(at[k]['group'], 2)) for k in (x, y))
        if any(crosses(*u, *v) for u in p for v in q) or any(seg_dist(c, *u) < 400 for u in p for c in at[y]['group']) or \
                any(seg_dist(c, *u) < 400 for u in q for c in at[x]['group']):
            note(f'{x} and {y}: their battle groups are mixed, give each its own sector')
    for cls, works in trench.items():
        if not works:
            continue
        when = sorted({w['date'] for w in works if w.get('date')})
        lead = ('' if cls == 'fit' else 'hint only, these trenches were recorded after the start and may not have been dug yet: ') + \
            f'by the trenches recorded {", ".join(when) or "for the date"}, '
        if ahead[cls]:
            note(lead + f'{len(ahead[cls])} battle groups stand more than 150 m in front of the foremost trench of their own side within 600 m: ' + ', '.join(ahead[cls]))
        if cls == 'later':       # a trench seen later may have changed hands since the start
            continue
        if inside_[cls]:
            note(lead + f'{len(inside_[cls])} battle groups stand in a trench of the other side: ' + ', '.join(inside_[cls]))
        for side, name in (('GER', 'German'), ('USSR', 'Soviet')):
            pts = [q for w in works if w['side'] == side for q in w['pts'] if 0 <= q[0] < op.W and 0 <= q[1] < op.H]
            wrong = [q for q in pts if op.side_at(*q) != side and line_dist(q, op.front) > 200]
            if len(wrong) * 60 >= 1000:
                sq = collections.Counter((int(q[0] // SQ) + 1, int((op.H - q[1]) // SQ) + 1) for q in wrong)
                note(lead + f'{len(wrong) * 60 / 1000:.1f} of {len(pts) * 60 / 1000:.0f} km of {name} trench lie more than 200 m inside the other side\'s ground '
                     'on the first turn: lost since they were recorded, or the front line or the side given to the trench is wrong there; most in squares ' + ', '.join(f'{c}/{r}' for (c, r), _ in sq.most_common(6)))
    for w in op.d.get('defences', []):
        nm = two(w.get('name', 'defences'))[0]
        day = datetime.date.fromisoformat(w['date']) if w.get('date') else None
        if day is None or abs((day - op.start.date()).days) > 3:
            err(f'{nm}: recorded {w.get("date", "without a date")}, not evidence for {op.start.date()}; leave it out')
        wrong = sum(op.side_at(*q) != w['side'] for q in w['line'])
        if wrong * 2 > len(w['line']):
            err(f'{nm}: {w["side"]} defences on enemy ground')
    note(f'{len(g.crowded)} of {(op.cols - 2) * (op.rows - 2)} inner squares need four places, the others have two: ' +
         ', '.join(f'{q[0] + 1}/{q[1] + 1}' + (f' (turn {t})' if t > 1 else '') for q, t in sorted(g.crowded.items())) + '; column/row from the top left')
    size = [f['id'] for f in op.forms if f.get('hq') and not f.get('size')]
    if size:
        note(f'{len(size)} formations without a recorded or estimated size: ' + ', '.join(size[:6]) + (' ...' if len(size) > 6 else ''))
    called = {i for f in op.forms for v in op.pools(f) for i in v}
    over = {f['parent'] for f in op.forms if f.get('parent')}
    alone = [f['id'] for f in op.forms if not f['groups'] and not f.get('empty') and f['id'] not in called | over]
    if alone:
        note(f'{len(alone)} units can be used by nobody, no battle group may call on them; say in "supports" whom they support: ' + ', '.join(alone))
    stand = [f['id'] for f in op.forms if f.get('stand_in')]
    if stand:
        note(f'{len(stand)} stand-ins to replace when a better template exists: ' + ', '.join(stand))
    for f in op.forms:
        if f['groups'] and not f.get('hq'):
            err(f'{f["id"]}: battle groups but no headquarters position')
        for k in ('support', 'supports', 'attach'):
            for i in {i.split(':')[0] for w in [f, *f['groups']] for i in w.get(k, [])}:
                if i not in op.by:
                    err(f'{f["id"]}: {k} {i} is not in the operation')
                elif op.by[i]['side'] != f['side']:
                    err(f'{f["id"]}: {k} {i} is on the other side')
        if any(len(v) > 4 for v in op.pools(f)):
            err(f'{f["id"]}: a battle group calls on at most four formations, itself and its parent counted')
        if not f.get('empty') and not f.get('hq'):
            note(f'{f["id"]}: no headquarters position, so it will not be on the map')
    for t, os_ in op.orders.items():
        for o in os_:
            if len(o) != 4 or o[1] not in op.by:
                err(f'turn {t}: order {o} names no formation')
                continue
            if o[0] not in Texts.VERB:
                err(f'turn {t}: order {o}: use attack, recon, move or retreat')
            f = op.by[o[1]]
            come = min([int(b.get('turn', f.get('turn', 1))) for b in f['groups']] or [int(f.get('turn', 1))])
            if t < come:
                note(f'turn {t}: {o[1]} has an order but arrives on turn {come}')
            if not (0 <= o[2] < op.W and 0 <= o[3] < op.H):
                err(f'turn {t}: the order to {o[1]} points off the map')
        if t > op.turns:
            err(f'orders for turn {t}, but the operation has {op.turns} turns')
    outer = lambda x, y: not (SQ <= x < op.W - SQ and SQ <= y < op.H - SQ)
    far = [f'turn {t} {o[1]}' for t, v in sorted(op.orders.items()) for o in v if len(o) == 4 and o[0] != 'move' and outer(o[2], o[3])]
    if far:
        note(f'{len(far)} attacks aim at the outer ring of squares, where nothing can be fought over: ' + ', '.join(far[:6]) + (' ...' if len(far) > 6 else ''))
    own, long_way = [], []
    where = {f['id']: [tuple(b['at'][:2]) for b in f.get('groups', []) if isinstance(b.get('at'), (list, tuple))] for f in op.forms}
    # sketches drawn by hand
    for sd, by_turn in drawn_sketches(op).items():
        if 1 not in by_turn:
            err(f'drawn sketches of {sd}: turn 1 has none')
        for t, items in sorted(by_turn.items()):
            if not 1 <= t <= op.turns:
                note(f'drawn sketch of {sd} for turn {t}: the operation has {op.turns} turns, it is left out')
            bad = collections.Counter()
            for it in items:
                kind = [k for k in ('line', 'area', 'text') if k in it]
                pts = [] if len(kind) != 1 else [it['text']] if kind[0] == 'text' else it[kind[0]]
                ok = len(kind) == 1 and all(isinstance(q, (list, tuple)) and len(q) == 2 for q in pts)
                if not ok:
                    bad['is not one line, area or text with points [x, y]'] += 1
                    continue
                if kind[0] == 'text' and not str(it.get('en', '')).strip():
                    bad['text without "en"'] += 1
                if len(pts) < {'line': 2, 'area': 3, 'text': 1}[kind[0]]:
                    bad[f'{kind[0]} with too few points'] += 1
                if any(not (0 <= q[0] <= op.W and 0 <= q[1] <= op.H) for q in pts):
                    bad['point outside the map'] += 1
                try:
                    int(str(it.get('col', '0')), 16)
                except ValueError:
                    bad['colour is not six hex digits'] += 1
            for why, n in bad.items():
                err(f'drawn sketch of {sd}, turn {t}: {n} item(s): {why}')
            n_text = sum('text' in it for it in items)
            if n_text > 56:
                note(f'drawn sketch of {sd}, turn {t}: {n_text} names; the game\'s fullest sketch has 56')
    # boundaries between formations: nobody is ordered across his own
    def side_of(line, x, y):
        best = None
        for (ax, ay), (bx, by) in zip(line, line[1:]):
            L2 = (bx - ax) ** 2 + (by - ay) ** 2 or 1
            k = min(max(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / L2, 0), 1)
            d = math.hypot(x - ax - k * (bx - ax), y - ay - k * (by - ay))
            if best is None or d < best[0]:
                best = (d, (bx - ax) * (y - ay) - (by - ay) * (x - ax))
        return best[1]
    held = collections.defaultdict(list)
    for b in limits(op):
        if b['name']:
            held[b['own']] += b['tops']
        if b['loose']:
            note(f'boundary {b["own"]}: no straight line keeps every group and order of {", ".join(b["loose"])} on its side, so the game '
                 f'does not hold {"it" if len(b["loose"]) == 1 else "them"} to this boundary (the game knows only straight lines across the whole map)')
        elif not b['name']:
            note(f'boundary {b["own"]}: binds nobody (no formation of "between" or "keeps" stands on the map)')
    if held:
        note('boundaries the game will hold: ' + '; '.join(f'{k}: {", ".join(v)}' for k, v in held.items()))
    crossed = []
    for b in op.d.get('boundaries', []):
        line = [tuple(q[:2]) for q in b.get('line', [])]
        if len(line) < 2:
            err(f'boundary {two(b.get("name", "?"))[0]}: a line needs at least two points')
            continue
        tops = set(b.get('between', []))
        for q in tops - set(op.by):
            err(f'boundary {two(b.get("name", "?"))[0]}: no formation {q}')
        for f in op.forms:
            up, q = False, f
            while q:
                up |= q['id'] in tops
                q = op.by.get(q.get('parent'))
            if not up or not where.get(f['id']):
                continue
            c = [sum(v[k] for v in where[f['id']]) / len(where[f['id']]) for k in (0, 1)]
            s0 = side_of(line, *c)
            crossed += [f'turn {t} {f["id"]}' for t, v in sorted(op.orders.items()) for o in v
                        if len(o) == 4 and o[1] == f['id'] and s0 * side_of(line, o[2], o[3]) < 0]
    if crossed:
        note(f'{len(crossed)} orders send a formation across its boundary: ' + ', '.join(crossed[:6]) + (' ...' if len(crossed) > 6 else ''))
    # briefing texts
    txt, tx = op.d.get('text', {}), Texts(op)
    for sd in ('GER', 'USSR'):
        if not tx.closing(sd)[0].strip():
            note(f'no closing text for the {sd} player: add "closing" to the texts (what happened after the last turn)')
    stamped = sum(1 for v in txt.get('briefings', {}).values() for h in v.values() if h and STAMP.match(two(h)[0]))
    if stamped:
        note(f'{stamped} turn texts start with a date and hour; the game prints its own, so the tool takes them off')
    if any(o[0] == 'recon' for v in op.orders.values() for o in v if o):
        note('recon orders: in the game this is an attacking order too (stance PICK), not a way to keep a unit out of battle')
    for t, v in sorted(op.orders.items()):
        for o in v:
            if len(o) != 4 or o[1] not in op.by:
                continue
            goal, now = (o[2], o[3]), where.get(o[1])
            if o[0] == 'attack' and 0 <= o[2] < op.W and 0 <= o[3] < op.H:
                lines_ = op.front_on(min(t, op.turns))['front'] or [op.front]
                deep = min((seg_dist(goal, p, q) for l in lines_ for p, q in zip(l, l[1:])), default=0)
                if deep > 300 and op.side_on(min(t, op.turns), *goal) == op.by[o[1]]['side']:
                    own.append(f'turn {t} {o[1]} ({deep:.0f} m)')
                if now and min(math.dist(goal, p) for p in now) > 3072:
                    long_way.append(f'turn {t} {o[1]} ({min(math.dist(goal, p) for p in now) / 1024:.1f})')
            where[o[1]] = [goal]
    if long_way:
        note(f'{len(long_way)} attacks aim more than three squares away in one turn; split them over the turns: ' + ', '.join(long_way[:6]) + (' ...' if len(long_way) > 6 else ''))
    if own:
        note(f'{len(own)} attacks aim well inside ground the side already holds on that turn; give a move there, or aim at the enemy: ' + ', '.join(own[:6]) + (' ...' if len(own) > 6 else ''))
    for s_, l in op.d.get('air', {}).items():
        if any(not 1 <= int(t) <= op.turns for t in l):
            err(f'air support {s_}: turns {l}, but the operation has {op.turns} turns')
    kps = [p for p in op.places if p.get('value')]
    for p in kps:
        if outer(*p['at']):
            note(f'key point {two(p["name"])[0]} lies in the outer ring of squares; the game gets it on the nearest inner square')
    for a in range(len(kps)):
        for b in range(a):
            d = math.hypot(kps[a]['at'][0] - kps[b]['at'][0], kps[a]['at'][1] - kps[b]['at'][1])
            if d < 1000:                                       # the game: 41 % of its key points lie in neighbouring squares
                note(f'key points {two(kps[a]["name"])[0]} and {two(kps[b]["name"])[0]} are only {d:.0f} m apart')
    odd = [f'{two(p["name"])[0]} ({p["value"]})' for p in kps if p['value'] not in (2, 4, 8)]
    if odd:                                                    # measured in 47 of the game's operations: only these three marks occur
        err(f'the worth of a key point is 2, 4 or 8 in the game, nothing else: {", ".join(odd)}')
    if not kps:
        err('no place has a "value", so the operation has no key point')
    brief = op.d.get('text', {}).get('briefings', {})
    for s_ in SIDES:
        miss = [t for t in range(1, op.turns + 1) if not brief.get(str(t), {}).get(s_)]
        if miss:
            note(f'{s_}: {len(miss)} of {op.turns} turns have no briefing text' + ('' if len(miss) == op.turns else f' ({miss[0]} to {miss[-1]})'))
        if not op.d.get('text', {}).get('background', {}).get(s_):
            note(f'{s_}: no background text')
    river = sum(math.dist(p, q) for l in op.lines.get('river', []) for p, q in zip(l, l[1:])) / 1000
    if river > 3 * (len(op.lines.get('crossing', [])) + 1):
        note(f'{river:.0f} km of river with {len(op.lines.get("crossing", []))} crossings: everywhere else crossing takes twice as long and supply four times as much, add missing bridges and fords')
    if not op.lines.get('road'):
        note('no roads given: neighbours cannot join a battle along a road')
    return out


# ================================================================ preview
def preview(op, g, jobs, out, turn=1):
    from PIL import Image, ImageDraw, ImageFont
    S = max(48, min(120, 1700 // max(op.cols, op.rows)))
    M, B = 34, 96
    W, H = op.cols * S + 2 * M, op.rows * S + 2 * M + B
    im = Image.new('RGB', (W, H), '#f4f1e8')
    d = ImageDraw.Draw(im)

    def font(n, bold=False):
        for p in (('arialbd.ttf' if bold else 'arial.ttf'), '/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if bold else '')):
            try:
                return ImageFont.truetype(p, n)
            except OSError:
                pass
        return ImageFont.load_default()
    XY = lambda x, y: (M + x / SQ * S, M + (op.H - y) / SQ * S)
    ov = Image.new('RGB', (W, H), '#f4f1e8')
    od = ImageDraw.Draw(ov)
    od.rectangle([M, M, W - M, M + op.rows * S], fill='#f7e3de')
    od.polygon([XY(*p) for p in op.ground], fill='#dfe5ee')
    for p in op.lines.get('woods', []):
        od.polygon([XY(*q) for q in p], fill='#cfdcc0')
    im.paste(ov)
    for k in range(op.cols + 1):
        d.line([M + k * S, M, M + k * S, M + op.rows * S], fill='#c9c4b5')
    for k in range(op.rows + 1):
        d.line([M, M + k * S, W - M, M + k * S], fill='#c9c4b5')
    small = font(max(11, S // 7))
    for k in range(op.cols):
        d.text((M + (k + .5) * S, M / 2), str(k), font=small, fill='#666', anchor='mm')
    for k in range(op.rows):
        d.text((M / 2, M + (k + .5) * S), str(k), font=small, fill='#666', anchor='mm')
    for key, c, w in (('big_river', '#7aa7d9', 8), ('river', '#7aa7d9', 4), ('rail', '#555', 2), ('road', '#b08a4a', 2), ('highway', '#8a4a1a', 4)):
        for l in op.lines.get(key, []):
            d.line([XY(*q) for q in l], fill=c, width=w)
    for n in g.nodes:
        x, y = XY(n['mx'], n['my'])
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill='#aaa38f')
    d.line([XY(*p) for p in op.front], fill='#222', width=4, joint='curve')
    col = {'GER': '#2f4f8f', 'USSR': '#b3261e'}
    for w in op.d.get('defences', []):
        d.line([XY(*p) for p in w['line']], fill=col[w['side']], width=2)
    lab, taken = [], []
    f1 = font(max(11, S // 8))
    for j in jobs:
        if 'node' not in j:
            continue
        n = g.nodes[j['node']]
        x, y = XY(n['mx'], n['my'])
        r, c = S * .11, col[j['f']['side']]
        late = j['turn'] > turn
        if j['what'] == 'hq':
            d.rectangle([x - r, y - r, x + r, y + r], fill='#fff', outline=c, width=2)
            d.line([x - r, y - r, x + r, y + r], fill=c, width=2)
        else:
            d.ellipse([x - r, y - r, x + r, y + r], fill='#fff' if late else c, outline=c, width=2)
        t = j['f'].get('short') or two(j['f']['name'])[0]
        lab.append((x, y, r, (t if isinstance(t, str) else t[0]) + (f' t{j["turn"]}' if j['turn'] > 1 else ''), c))
        taken.append((x - r, y - r, x + r, y + r))
    for x, y, r, t, c in lab:
        w, h = d.textlength(t, font=f1), f1.size + 2
        spots = [(x - w / 2, y + r + 1), (x - w / 2, y - r - h - 1), (x + r + 2, y - h / 2), (x - r - 2 - w, y - h / 2)]
        hit = lambda b: sum(max(0, min(b[2], q[2]) - max(b[0], q[0])) * max(0, min(b[3], q[3]) - max(b[1], q[1])) for q in taken)
        a, b = min(spots, key=lambda s: (hit((s[0], s[1], s[0] + w, s[1] + h)) + (1e4 if s[0] < 0 or s[0] + w > W else 0)))
        taken.append((a, b, a + w, b + h))
        d.text((a, b), t, font=f1, fill=c, stroke_width=2, stroke_fill='#fbf9f3')
    for p in op.places:
        x, y = XY(*p['at'])
        d.text((x, y - S * .1), two(p['name'])[0], font=font(max(13, S // 6), bool(p.get('value'))), fill='#3b3320', anchor='mm', stroke_width=2, stroke_fill='#f4f1e8')
        if p.get('value'):
            d.regular_polygon((x, y - S * .3, 7), 5, fill='#c8901a')
    for kind, fid, x, y in op.orders.get(turn, []):
        g0 = next((g.nodes[j['node']] for j in jobs if j['f']['id'] == fid and j['what'] == 'group' and 'node' in j), None)
        if g0:
            a, b = XY(g0['mx'], g0['my']), XY(x, y)
            d.line([a, b], fill=col[op.by[fid]['side']], width=3)
            an = math.atan2(b[1] - a[1], b[0] - a[0])
            d.polygon([b] + [(b[0] - 13 * math.cos(an + s), b[1] - 13 * math.sin(an + s)) for s in (.45, -.45)], fill=col[op.by[fid]['side']])
    y = M + op.rows * S + 34
    ti = two(op.d.get('text', {}).get('title', op.id))[0]
    c = op.clock(turn)
    d.text((M, y), f'{ti}, {c.day} {MONTH[c.month][0]} {c.year}, {c:%H:%M} (turn {turn} of {op.turns})', font=font(20, True), fill='#222')
    d.text((M, y + 28), 'Filled circle: battle group. Ring with tN: arrives on turn N. Crossed box: headquarters. Dots: places a unit can stand on. '
           'Star: key point. Arrow: order of this turn.', font=font(13), fill='#444')
    im.save(out)
    return out


# ================================================================ command line
def report(rows, head):
    e = [t for k, t in rows if k == 'error']
    n = [t for k, t in rows if k == 'note']
    print(f'{head}: {len(e)} errors, {len(n)} notes')
    for t in e:
        print('  ERROR', t)
    for t in n[:40]:
        print('  note ', t)
    if len(n) > 40:
        print(f'  ... and {len(n) - 40} more notes')
    return not e


def cmd_new(a):
    sw = [float(v) for v in a.sw.split(',')]
    c, r = (int(v) for v in a.squares.split(','))
    os.makedirs(a.folder, exist_ok=True)
    out = os.path.join(a.folder, 'operation.json')
    if os.path.exists(out):
        raise OpError(f'{out} exists already')
    W, H = c * SQ, r * SQ
    d = dict(id=a.id, chapter=a.chapter or a.id, packs=a.packs, base=a.base,
             map=dict(polygon=f'polygons\\{a.polygon or "TODO"}\\{a.polygon or "TODO"}.cfgpack', sw=sw, squares=[c, r], first_cell=[1, 1],
                      nodes_inner='auto', lines='lines.json'),
             start=a.start, turns=a.turns, hours_per_turn=4, weather='clear', front=[[0, H / 2], [W, H / 2]],
             german_ground=[[0, H / 2], [W, H / 2], [W, 0], [0, 0]], air=dict(GER=[], USSR=[]), defences=[], places=[], formations=[], orders={},
             text=dict(title=['', ''], chapter=['', ''], forces=dict(GER=['', ''], USSR=['', '']),
                       background=dict(GER=['', ''], USSR=['', '']), briefings={}))
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(a.folder, 'lines.json'), 'w', encoding='utf-8') as fh:
        json.dump({}, fh)
    print('wrote', out, '- the front is a placeholder across the middle')


def wkb(b):
    """lines and outer rings of a GeoPackage geometry"""
    flags = b[3]
    o = 8 + (0, 32, 48, 48, 64)[flags >> 1 & 7]

    def one(o):
        e = '<' if b[o] else '>'
        t = struct.unpack_from(e + 'I', b, o + 1)[0]
        dim = 2 + {0: 0, 1: 1, 2: 1, 3: 2}[t % 10000 // 1000]
        t, o, out = t % 1000, o + 5, []

        def ring(o):
            n = struct.unpack_from(e + 'I', b, o)[0]
            v = struct.unpack_from(e + 'd' * n * dim, b, o + 4)
            return [list(v[i:i + 2]) for i in range(0, len(v), dim)], o + 4 + 8 * n * dim
        if t == 1:
            return [], o + 8 * dim
        if t == 2:
            r, o = ring(o)
            return [r], o
        n = struct.unpack_from(e + 'I', b, o)[0]
        o += 4
        for k in range(n):
            if t == 3:
                r, o = ring(o)
                out += [r] if k == 0 else []
            else:
                r, o = one(o)
                out += r
        return out, o
    return one(o)[0]


def read_layer(spec):
    """FILE[:LAYER[:FIELD=VALUE,VALUE]] -> lines or outlines"""
    m = re.match(r'(.+?\.(?:gpkg|geojson|json))(?::([^:]*))?(?::(\w+)=(.*))?$', spec, re.I)
    if not m:
        raise OpError(f'{spec}: give FILE.gpkg:LAYER:FIELD=VALUE or FILE.geojson')
    path, layer, field, vals = m.groups()
    vals = vals.split(',') if vals else None
    if not os.path.exists(path):
        raise OpError(f'{path} not found')
    if path.lower().endswith('.gpkg'):
        db = sqlite3.connect('file:' + os.path.abspath(path).replace('?', '%3f') + '?mode=ro&immutable=1', uri=True)
        have = [r[0] for r in db.execute('select table_name from gpkg_contents')]
        layer = layer or have[0]
        if layer not in have:
            raise OpError(f'{path} has no layer {layer}; there are: ' + ', '.join(have))
        geom = db.execute('select column_name from gpkg_geometry_columns where table_name=?', (layer,)).fetchone()[0]
        if field and field not in [r[1] for r in db.execute(f'pragma table_info("{layer}")')]:
            raise OpError(f'{layer} has no field {field}')
        q = f'select "{geom}" from "{layer}"' + (f' where "{field}" in ({",".join("?" * len(vals))})' if vals else '')
        return [l for (b,) in db.execute(q, vals or []) if b for l in wkb(b)]
    out = []
    for f in json.load(open(path, encoding='utf-8'))['features']:
        if vals and str(f['properties'].get(field)) not in vals:
            continue
        t, c = f['geometry']['type'], f['geometry']['coordinates']
        out += {'LineString': lambda: [c], 'MultiLineString': lambda: c, 'Polygon': lambda: c[:1],
                'MultiPolygon': lambda: [p[0] for p in c]}.get(t, list)()
    return [[list(p[:2]) for p in l] for l in out]


def thin(l, tol):
    """leave out points that lie within tol of the line (Douglas-Peucker)"""
    keep, todo = {0, len(l) - 1}, [(0, len(l) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        d, k = max((seg_dist(l[i], l[a], l[b]), i) for i in range(a + 1, b))
        if d > tol:
            keep.add(k)
            todo += [(a, k), (k, b)]
    return [[round(v) for v in l[i]] for i in sorted(keep)]


def cut(a, b, c, d):
    """where the segments ab and cd cross"""
    rx, ry, sx, sy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if den:
        t, u = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den, ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / den
        if 0 <= t <= 1 and 0 <= u <= 1:
            return [round(a[0] + t * rx), round(a[1] + t * ry)]


def cmd_ground(a):
    """ponds and rivers, marsh, thick woods (areas with their clearings) and buildings (centre and radius), in the map's metres"""
    out = {'water': [], 'marsh': [], 'woods': [], 'building': []}
    for s_ in a.layers:
        kind, _, spec = s_.partition('=')
        if kind not in out:
            raise OpError(f'{s_}: start with water=, marsh=, woods= or building=')
        m = re.match(r'(.+?\.(?:gpkg|geojson|json))(?::([^:]*))?(?::(\w+)=(.*))?$', spec, re.I)
        if m and not m.group(1).lower().endswith('.gpkg'):          # GeoJSON: keep the holes of an area
            areas = []
            for f in json.load(open(m.group(1), encoding='utf-8'))['features']:
                if m.group(4) and str(f['properties'].get(m.group(3))) not in m.group(4).split(','):
                    continue
                t, c = f['geometry']['type'], f['geometry']['coordinates']
                areas += [c] if t == 'Polygon' else c if t == 'MultiPolygon' else []
        else:
            areas = [[l] for l in read_layer(spec)]
        for rings in areas:
            rings = [[[round(float(v[0]), 1), round(float(v[1]), 1)] for v in r_] for r_ in rings if len(r_) > 3]
            if not rings:
                continue
            if all(abs(v[0]) <= 180 and abs(v[1]) <= 90 for v in rings[0]):
                raise OpError(f'{spec}: positions must be in the map\'s metres, not degrees')
            if kind == 'building':
                xs, ys = [v[0] for v in rings[0]], [v[1] for v in rings[0]]
                out[kind].append([round(sum(xs) / len(xs)), round(sum(ys) / len(ys)), max(4, round(max(max(xs) - min(xs), max(ys) - min(ys)) / 2))])
            else:
                out[kind].append([thin(r_, 4) if len(r_) > 40 else [[round(v[0]), round(v[1])] for v in r_] for r_ in rings])
    with open(a.file, 'w', encoding='utf-8') as fh:
        json.dump(out, fh)
    print(f'{a.file}: ' + ', '.join(f'{len(v)} {k}' for k, v in out.items()))


def layer_rows(path, layer, fields):
    """lines of a layer with the wanted fields of each"""
    if path.lower().endswith('.gpkg'):
        db = sqlite3.connect('file:' + os.path.abspath(path).replace('?', '%3f') + '?mode=ro&immutable=1', uri=True)
        have = [r[0] for r in db.execute('select table_name from gpkg_contents')]
        layer = layer or have[0]
        if layer not in have:
            raise OpError(f'{path} has no layer {layer}; there are: ' + ', '.join(have))
        geom = db.execute('select column_name from gpkg_geometry_columns where table_name=?', (layer,)).fetchone()[0]
        cols = [c for c in fields if c in [r[1] for r in db.execute(f'pragma table_info("{layer}")')]]
        for row in db.execute(f'select "{geom}"' + ''.join(f', "{c}"' for c in cols) + f' from "{layer}"'):
            if row[0]:
                yield wkb(row[0]), dict(zip(cols, row[1:]))
        return
    for f in json.load(open(path, encoding='utf-8'))['features']:
        t, c = f['geometry']['type'], f['geometry']['coordinates']
        yield ([c] if t == 'LineString' else c if t == 'MultiLineString' else []), f['properties']


def cmd_trenches(a):
    """trench lines with side and date of record, in the map's metres; [SIDE@DATE=]FILE[:LAYER]"""
    out, left = [], collections.Counter()
    for s_ in a.layers:
        m = re.match(r'(?:(GER|USSR)@(\d{4}-\d\d-\d\d)=)?(.+?\.(?:gpkg|geojson|json))(?::(.+))?$', s_, re.I)
        if not m or not os.path.exists(m.group(3)):
            raise OpError(f'{s_}: give [GER@1944-08-18=]FILE.gpkg:LAYER or FILE.geojson, and the file must exist')
        seen = []
        for lines, p in layer_rows(m.group(3), m.group(4), ('side', 'recorded', 'kind', 'certainty')):
            side = m.group(1) or {'g': 'GER', 's': 'USSR', 'u': 'USSR', 'r': 'USSR'}.get(str(p.get('side') or '?')[0].lower())
            day = m.group(2) or day_of(p.get('recorded'))
            kind = str(p.get('kind') or 'trench').lower()
            why = ('side not known' if not side or 'front line' in str(p.get('side')).lower() else 'no date' if not day else
                   'not a fighting trench' if not ('trench' in kind or 'rifle pit' in kind) or 'communication' in kind or 'unread' in kind else
                   'uncertain' if str(p.get('certainty')).lower() == 'low' else None)
            if why:
                left[why] += 1
                continue
            for l in lines:
                seen.extend(l[:1])
                if len(l) > 1:
                    out.append(dict(side=side, date=str(day), line=thin(l, 5) if len(l) > 8 else [[round(v[0]), round(v[1])] for v in l]))
        if seen and all(abs(v[0]) <= 180 and abs(v[1]) <= 90 for v in seen):
            raise OpError(f'{s_}: positions must be in the map\'s metres, not degrees')
    with open(a.file, 'w', encoding='utf-8') as fh:
        json.dump(out, fh)
    n = collections.Counter((w['date'], w['side']) for w in out)
    print(f'{a.file}: ' + ', '.join(f'{d} {s_} {c}' for (d, s_), c in sorted(n.items())) + ('; left out: ' + ', '.join(f'{c} {k}' for k, c in left.items()) if left else ''))


def cmd_lines(a):
    op = Op(a.file)
    name = op.d['map'].get('lines')
    name = name if isinstance(name, str) else 'lines.json'
    new = collections.defaultdict(list)
    for s in a.layers:
        kind, _, spec = s.partition('=')
        if kind not in ('road', 'rail', 'river', 'woods'):
            raise OpError(f'{s}: start with road=, rail=, river= or woods=')
        for l in read_layer(spec):
            if all(abs(x) <= 180 and abs(y) <= 90 for x, y in l):
                l = [op.metres(y, x) for x, y in l]
            if kind == 'woods':
                area = abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(l, l[1:] + l[:1]))) / 2
                if area >= 40000 and any(0 <= x <= op.W and 0 <= y <= op.H for x, y in l):
                    new[kind].append([[min(max(x, 0), op.W), min(max(y, 0), op.H)] for x, y in thin(l, 25)])
                continue
            part = []
            for p, q in zip(l, l[1:]):              # only the parts on the map
                if all(0 <= v[0] <= op.W and 0 <= v[1] <= op.H for v in (p, q)):
                    part = part or [p]
                    part.append(q)
                elif part:
                    new[kind].append(thin(part, 15))
                    part = []
            if part:
                new[kind].append(thin(part, 15))
    lines = {**op.lines, **new}
    seg = lambda k: [(p, q) for l in lines.get(k, []) for p, q in zip(l, l[1:])]
    way, cross = seg('road') + seg('rail'), []
    for c, d in seg('river'):
        for p, q in way:
            if max(p[0], q[0]) < min(c[0], d[0]) or min(p[0], q[0]) > max(c[0], d[0]) or max(p[1], q[1]) < min(c[1], d[1]) or min(p[1], q[1]) > max(c[1], d[1]):
                continue
            x = cut(p, q, c, d)
            if x and all(math.hypot(x[0] - o[0], x[1] - o[1]) > 100 for o in cross):
                cross.append(x)
    for l in lines.get('road', []):                 # a road that stops at the bank is a ford or a bridge the tracing missed
        for e in (l[0], l[-1]):
            if any(seg_dist(e, *r) < 100 for r in seg('river')) and all(math.dist(e, o) > 300 for o in cross):
                cross.append(e)
    old = [c for c in op.lines.get('crossing', []) if all(math.hypot(c[0] - o[0], c[1] - o[1]) > 100 for o in cross)]
    lines['crossing'] = old + cross
    with open(os.path.join(op.dir, name), 'w', encoding='utf-8') as fh:
        json.dump(lines, fh)
    if op.d['map'].get('lines') != name:
        raw = json.load(open(a.file, encoding='utf-8'))
        raw['map']['lines'] = name
        with open(a.file, 'w', encoding='utf-8') as fh:
            json.dump(raw, fh, ensure_ascii=False, indent=1)
    km = lambda k: sum(math.dist(p, q) for p, q in seg(k)) / 1000
    print(f'{name}: roads {km("road"):.0f} km, railways {km("rail"):.0f} km, rivers {km("river"):.0f} km, '
          f'{len(lines["crossing"])} crossings, {len(lines.get("woods", []))} woods')


ARMS = {'53k43': '45 mm guns', '53k': '45 mm guns', 'atg': 'AT guns', 'atg_old': 'AT guns (older)', 'zis3': '76 mm guns', 'div_gun': 'divisional guns',
        'pp27': '76 mm infantry guns', 'm30_m38': '122 mm howitzers', 'maxim': 'machine guns', 'mt50': '50 mm mortars', 'mt82': '82 mm mortars',
        'ptr': 'AT rifles', 'dshk': 'heavy AA machine guns', 'ba64': 'armoured cars', 'jwillys': 'jeeps', 'm42': '45 mm guns M42', 'su85m': 'SU-85M',
        'su76m': 'SU-76M', 'su122': 'SU-122', 'su152': 'SU-152', 'is2': 'IS-2', 't34_42': 'T-34-76', 't34_42l_uztm': 'T-34-76 (UZTM)', 't70_42': 'T-70',
        'pz4gl': 'Pz IV', 'stug3f8': 'StuG III'}


def contents(plats):
    """(squads of men, equipment lines) of some platoons"""
    sq = collections.Counter()
    for p in plats:
        for r in (p.kid('pool').rows if p.kid('pool') else []):
            sq[re.sub(r'^(rn_)?(rkka|wer)_', '', re.sub(r'_[bcr]?com$', '', r[0][1]))] += count(r)
    men = re.compile(r'(^|_)(com_|squad|team|corr|com$)')
    return sum(v for k, v in sq.items() if men.search(k)), [f'{v} × {ARMS.get(k, k)}' for k, v in sorted(sq.items()) if not men.search(k)]


def cmd_view(a):
    data = [battle(p) for p in a.file]
    if a.background:                                # picture tiles of the operational map; they are published beside the page as map/<folder>/
        with open(os.path.join(a.background, 'tiles.json'), encoding='utf-8') as fh:
            of = json.load(fh)['of']
        for d in data:
            d['bg'] = next((v for k, v in of.items() if d['key'].startswith(k)), '')
    first = Op(a.file[0])
    page = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'view.html'), encoding='utf-8').read()
    page = page.replace('<!--BGROUPS-->', __import__('bgroups').fragment())      # the drawing of a battle group, shared with the unit map page
    out = a.out or os.path.join(first.dir, f'{first.id}_map.html')
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write(page.replace('/*DATA*/', json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')))
    print('wrote', out)


def walk(op, spots):
    """where the map page shows each unit on every turn: its start, then the goals of its orders, but never on enemy ground;
    headquarters keep 1.5 km from the front. spots: {(formation, 'hq' | 'group', number): (x, y, turn of arrival)}"""
    grid = [(x * 256.0 + 128, y * 256.0 + 128) for x in range(int(op.W // 256)) for y in range(int(op.H // 256))]
    out, size = {k: [] for k in spots}, {f['id']: max(1, len(f['groups'])) for f in op.forms}
    own, dist = {}, {}
    for t in range(1, op.turns + 1):
        st = op.front_on(t)
        key = id(st)
        lines = [thin(l, 60) for l in st['front']]
        taken = []
        for (fid, what, k), (x, y, come) in spots.items():
            side = op.by[fid]['side']
            p = (x, y)
            if t < come:
                out[fid, what, k].append(None)
                continue
            goal = next(((o[2], o[3]) for u in range(t - 1, 0, -1) for o in reversed(op.orders.get(u, [])) if o[1] == fid), None)
            if goal and what == 'group':
                a = k / size[fid] * 2 * math.pi + .6
                r = 330 if size[fid] > 1 else 0
                p = (min(max(goal[0] + math.cos(a) * r, 150), op.W - 150), min(max(goal[1] + math.sin(a) * r, 150), op.H - 150))
            elif what == 'hq' and out[fid, what, k] and out[fid, what, k][-1]:
                p = out[fid, what, k][-1]
            back = 1500 if what == 'hq' else 250
            if t > 1 and (op.side_on(t, *p) != side or what == 'hq' and min(line_dist(p, l) for l in lines) < 1000):
                if (key, side) not in own:
                    own[key, side] = [q for q in grid if op.side_on(t, *q) == side]
                for q in sorted(own[key, side], key=lambda q: math.dist(p, q)):
                    if (key, q) not in dist:
                        dist[key, q] = min(line_dist(q, l) for l in lines)
                    if dist[key, q] >= back and all(math.dist(q, z) > 380 for z in taken):
                        p = q
                        break
            taken.append(p)
            out[fid, what, k].append([round(p[0]), round(p[1])])
    return out


def on_nodes(op, path, nodes):
    """the way of `walk` with every unit standing on a node of its own: the nearest free one, on its own side where there is one.
    Only for the map page; walk itself also decides where a square gets four nodes and stays as it is"""
    out, start = {i: [] for i in path}, {}
    for t in range(1, op.turns + 1):
        here = {i: tuple(w[t - 1]) for i, w in path.items() if w[t - 1]}
        for i, p in here.items():
            start.setdefault(i, p)
        full = {}
        last = lambda i: out[i][-1] if out[i] else None
        still = [i for i, p in here.items() if t > 1 and path[i][t - 2] and tuple(path[i][t - 2]) == p and last(i)]      # who does not move keeps its node
        for i in [i for i, p in here.items() if start[i] == p] + still + list(here):      # who stands at its start, who stays, who has moved
            if i in full.values():
                continue
            p = here[i]
            if start[i] != p and i in still:
                p = tuple(last(i))
            side = op.by[i[0]]['side']
            free = sorted((n for n in nodes if n not in full), key=lambda n: math.dist(n, p))
            full[free[0] if start[i] == p and t == 1 else next((n for n in free[:60] if op.side_on(t, *n) == side), free[0])] = i
        at = {i: n for n, i in full.items()}
        for i in path:
            out[i].append(list(at[i]) if i in at else None)
    return out


def battle(path):
    """what the map page shows of one operation"""
    op = Op(path)
    b = Build(op)
    g, txt = b.g, Texts(op)
    plat = {q.name: q for q, _ in b.act}
    spot = {(j['f']['id'], j['what'], j['k']): j for j in b.jobs}
    group = collections.defaultdict(list)
    for q, info in b.act:
        if is_group(q):
            group[info['f']['id']].append(q)

    def stand(fid, what, k, ev):
        j = spot.get((fid, what, k))
        if not j or 'node' not in j:
            return None
        n = g.nodes[j['node']]
        return dict(at=[n['mx'], n['my']], sq=[n['x'], n['y']], where=txt.where(n['mx'], n['my'], 0), ev=ev, path=path[fid, what, k], turn=j['turn'], shift=round(j['shift']),
                    km=round(line_dist((n['mx'], n['my']), op.front) / 1000, 1) if j['turn'] == 1 else None)
    calls = {f['id']: op.pools(f) for f in op.forms}
    helps = lambda i: [two(op.by[q].get('short') or op.by[q]['name'])[0] for q, v in calls.items() if q != i and any(i in x for x in v)]
    label = lambda i: two(op.by[i]['name'])[0]
    links = {f['id']: set() for f in op.forms}                  # support links, both ways
    for q, v in calls.items():
        up, i = {q}, q
        while op.by.get(i, {}).get('parent'):
            i = op.by[i]['parent']
            up.add(i)
        for i in {i for x in v for i in x if i in links} - up:
            links[q].add(i)
            links[i].add(q)
    links = {k: sorted(v) for k, v in links.items()}
    path = walk(op, {i: (g.nodes[j['node']]['mx'], g.nodes[j['node']]['my'], j['turn']) for i, j in spot.items() if 'node' in j})
    path = on_nodes(op, path, [(round(n['mx']), round(n['my'])) for n in g.nodes])
    forms = []
    for f in op.forms:
        mem = [p for p in b.made[f['id']]['members'] if not is_group(p)]
        men, arms = contents(mem)
        gs = []
        for k, w in enumerate(f['groups']):
            at = stand(f['id'], 'group', k, w.get('evidence'))
            if at:
                m, have = contents([plat[r[0][1]] for r in group[f['id']][k].kid('slots').rows if r[0][1] in plat])
                gs.append(dict(at, calls=[label(i) for i in calls[f['id']][k][1:]], has=([f'{m} squads'] if m else []) + have))
        nm = two(f['name'])[0]
        forms.append(dict(id=f['id'], parent=f.get('parent') or '', links=links[f['id']], side=f['side'], name=nm, short=two(f.get('short') or f['name'])[0], up=two(op.by[f['parent']]['name'])[0] if f.get('parent') else '',
                          kind='tank' if f.get('arm') == 'tank' else 'artillery' if f.get('level') == 'artillery' else 'foot', size=f.get('size', ''),
                          stand=f.get('stand_in', ''), game=f'{len(mem)} platoons, {men} squads' if mem else 'name only', arms=arms, helps=helps(f['id']),
                          hq=stand(f['id'], 'hq', 0, f.get('hq_evidence')), groups=gs))
    text = op.d.get('text', {})
    clock = lambda t: f'{op.clock(t).day} {MONTH[op.clock(t).month][0]}, {op.clock(t):%H:%M}'
    briefs = {t: {s: two(h)[0] for s, h in v.items() if h} for t, v in text.get('briefings', {}).items()}
    camp = op.campaign and two(op.campaign['title'])[0]
    sketch = {s: {t: [{k: v for k, v in i.items() if k != 'ru'} for i in l] for t, l in v.items()} for s, v in drawn_sketches(op).items()}
    return dict(sketch=sketch or None, camp=camp or '', key=op.id.replace('_', '-').lower(), title=f'{two(text.get("title", op.id))[0]}, {op.start.day} {MONTH[op.start.month][0]} {op.start.year}', W=op.W, H=op.H, turns=op.turns,
                clocks=[clock(t) for t in range(1, op.turns + 1)], ground=op.ground, front=op.front, fronts={t: v for t, v in op.fronts.items() if t > 1 or v['news']},
                lines={k: v for k, v in op.lines.items() if k != 'crossing'}, nodes=[[n['mx'], n['my']] for n in g.nodes],
                places=[dict(name=two(p['name'])[0], at=p['at'], value=p.get('value', 0)) for p in op.places],
                draw_front=op.draw_front, defences=[dict(side=w['side'], line=w['line']) for w in op.d.get('defences', [])], forms=forms, orders=op.orders,
                goals={f'{t}:{o[2]}:{o[3]}': txt.where(o[2], o[3], 0) for t, v in op.orders.items() for o in v}, briefs=briefs,
                bt=__import__('bgroups').table(op, b), open=[t for _, t in check_op(op, g, b.jobs) + [('note', n) for n in b.notes]])


def contour(f, W, H):
    """closed outlines of the cells above one half; f[row][col] counts from the south-west corner; the map border is followed exactly"""
    nr, nc, c = len(f), len(f[0]), W / len(f[0])
    g = lambda r, k: f[r][k] if 0 <= r < nr and 0 <= k < nc else 0.0
    out = lambda r, k: not (0 <= r < nr and 0 <= k < nc)
    nxt = {}

    def pt(a, b):
        (r1, k1), (r2, k2) = a, b
        t = (0.5 - g(*a)) / (g(*b) - g(*a))
        if out(*a) or out(*b):
            t = 0.5
        return (min(max((k1 + (k2 - k1) * t + .5) * c, 0), W), min(max((r1 + (r2 - r1) * t + .5) * c, 0), H))
    for r in range(-1, nr):
        for k in range(-1, nc):
            q = [(r, k), (r, k + 1), (r + 1, k + 1), (r + 1, k)]
            on = [g(*x) > 0.5 for x in q]
            cuts = [(i, on[i]) for i in range(4) if on[i] != on[(i + 1) % 4]]
            # walk with the held ground on the left: leave through an edge that goes from held to free
            for i, held in cuts:
                if held:
                    j = next(m for m, h in ((n % 4, on[n % 4]) for n in range(i + 3, i, -1)) if not h and (m, False) in cuts)
                    nxt[(q[i], q[(i + 1) % 4])] = (q[(j + 1) % 4], q[j])
    rings = []
    while nxt:
        e, n = nxt.popitem()
        ring = [e]
        while n in nxt:
            ring.append(n)
            n = nxt.pop(n)
        rings.append([pt(*x) for x in ring])
    return rings


def smooth(own, times=2):
    for _ in range(times):
        for turn in (0, 1):
            own = [[(r[max(k - 1, 0)] + 2 * r[k] + r[min(k + 1, len(r) - 1)]) / 4 for k in range(len(r))] for r in own]
            own = [list(x) for x in zip(*own)]
    return own


def cmd_fronts(a):
    """the front at the start of every turn: the first one, moved by dated gains and by dated front lines from maps"""
    op = Op(a.file)
    c = 128.0
    nc, nr = int(op.W / c), int(op.H / c)
    mid = [[((k + .5) * c, (r + .5) * c) for k in range(nc)] for r in range(nr)]
    own = [[1.0 if inside(op.ground, *p) else 0.0 for p in row] for row in mid]
    news = []

    def when(v):
        day, _, hour = v.partition(' ')
        m = re.match(r'(\d\d?):(\d\d)', hour)
        h = m.groups() if m else ({'morning': 8, 'noon': 12, 'day': 14}.get(hour, 20), 0)      # a map without an hour shows the evening
        return datetime.datetime.strptime(day, '%Y-%m-%d') + datetime.timedelta(hours=int(h[0]), minutes=int(h[1]))
    for path in a.files:
        if path.lower().endswith('.json'):
            for e in json.load(open(path, encoding='utf-8')):
                if e['side'] not in SIDES:
                    raise OpError(f'{path}: side must be GER or USSR: {e}')
                at = op.metres(e['at']['lat'], e['at']['lon']) if isinstance(e['at'], dict) else e['at']
                news.append((when(e['time']), 'gain', e['side'], at, float(e.get('radius', 450)), e.get('name', ''), e.get('source', '')))
        else:
            rows, lines = list(csv.DictReader(open(path, encoding='utf-8-sig'))), collections.defaultdict(list)
            for r in rows:
                if 'date' not in r or 'lat_wgs84' not in r:
                    raise OpError(f'{path}: needs the columns date, part, order, lat_wgs84, lon_wgs84')
                lines[r['date'], r.get('part', '')].append((int(r['order']), op.metres(float(r['lat_wgs84']), float(r['lon_wgs84'])), r.get('source', '')))
            for (day, part), pts in lines.items():
                pts.sort()
                if len(pts) > 1:
                    news.append((when(day), 'line', None, [p for _, p, _ in pts], 700.0, 'front line from a map', pts[0][2]))
    news.sort(key=lambda e: e[0])
    end = op.clock(op.turns + 1)
    unused = [e for e in news if not op.start < e[0] < end]
    result = {}
    todo = [e for e in news if op.start < e[0] < end]

    def paint(e):
        time, what, side, at, rad, _, _ = e
        if what == 'gain':
            v = 1.0 if side == 'GER' else 0.0
            far = [(math.dist(p, at), p) for r in range(nr) for k, p in enumerate(mid[r]) if own[r][k] == v]
            _, home = min(far, default=(0, at))                # a gain joins the nearest ground of its own side
            # places the other side still holds: it took them before, or this side takes them only later
            held = [(o[3], o[4]) for o in news if o[1] == 'gain' and math.dist(o[3], at) > 200 and (o[2] != side if o[0] <= time else o[2] == side)]
            keep = {(r, k) for r in range(nr) for k, p in enumerate(mid[r]) if own[r][k] != v
                    and any(math.dist(p, q) < min(w, math.dist(p, at)) for q, w in held)}
            for r in range(nr):
                for k, p in enumerate(mid[r]):
                    if seg_dist(p, at, home) < rad and (r, k) not in keep:
                        own[r][k] = v
            # nobody holds a pocket a few hundred metres wide between two break-ins: close it near the gain
            disc = [(y, x) for y in range(-6, 7) for x in range(-6, 7) if y * y + x * x <= 36]
            near = [(r, k) for r in range(nr) for k in range(nc) if math.dist(mid[r][k], at) < 3300]
            grown = {q for q in near if any(0 <= q[0] + y < nr and 0 <= q[1] + x < nc and own[q[0] + y][q[1] + x] == v for y, x in disc)}
            for r, k in near:
                if (r, k) not in keep and math.dist(mid[r][k], at) < 2500 and all((r + y, k + x) in grown or not (0 <= r + y < nr and 0 <= k + x < nc) for y, x in disc):
                    own[r][k] = v
            return
        near = []                                               # a measured line: which of its sides is German is read from the ground so far
        for r in range(nr):
            for k, p in enumerate(mid[r]):
                d, i = min((seg_dist(p, u, w), i) for i, (u, w) in enumerate(zip(at, at[1:])))
                if d < rad:
                    u, w = at[i], at[i + 1]
                    t = ((p[0] - u[0]) * (w[0] - u[0]) + (p[1] - u[1]) * (w[1] - u[1])) / ((math.dist(u, w) or 1) ** 2)
                    if (i > 0 or t > 0) and (i < len(at) - 2 or t < 1):
                        near.append((r, k, (w[0] - u[0]) * (p[1] - u[1]) - (w[1] - u[1]) * (p[0] - u[0]) > 0))
        left = sum(1 if own[r][k] > .5 else -1 for r, k, s_ in near if s_) - sum(1 if own[r][k] > .5 else -1 for r, k, s_ in near if not s_)
        for r, k, s_ in near:
            own[r][k] = float(s_ == (left > 0))
    clock = lambda x: f'{x.day} {MONTH[x.month][0]}, {x:%H:%M}'
    changed = False
    for t in range(1, op.turns + 1):
        said = [dict(time=clock(e[0]), side=e[2] or '', name=e[5], source=e[6]) for e in todo if op.clock(t) <= e[0] < op.clock(t + 1)]
        said = [n for i, n in enumerate(said) if n not in said[:i]]
        if t == 1 or not changed:
            front, ground = [op.front], [op.ground]
        else:
            ground = [[[round(x), round(y)] for x, y in r] for r in contour(smooth(own), op.W, op.H)]
            size = lambda r: abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(r, r[1:] + r[:1]))) / 2
            ground = [r for r in ground if size(r) > 250000]
            front = []
            edge = lambda p, q: any(p[i] == q[i] and p[i] in (0, m) for i, m in ((0, round(op.W)), (1, round(op.H))))
            for r in ground:
                cut_at = next((i for i in range(len(r)) if edge(r[i - 1], r[i])), None)
                r2 = r[cut_at:] + r[:cut_at] if cut_at is not None else r + r[:1]
                part = [r2[0]]
                for p, q in zip(r2, r2[1:]):
                    if edge(p, q):
                        if len(part) > 1:
                            front.append(thin(part, 30))
                        part = [q]
                    else:
                        part.append(q)
                if len(part) > 1:
                    front.append(thin(part, 30))
            front = [l for l in front if sum(math.dist(p, q) for p, q in zip(l, l[1:])) > 400]
            ground = [thin(r + r[:1], 30) for r in ground]
        result[t] = dict(front=front, ground=ground, news=said)
        for e in todo:
            if op.clock(t) <= e[0] < op.clock(t + 1):
                paint(e)
                changed = True
    out = os.path.join(op.dir, 'fronts.json')
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False)
    print(f'{out}: {op.turns} turns, {len(todo)} dated changes used, {len(unused)} outside the time of the operation')


def cmd_sheet(a):
    op = Op(a.file)
    b = Build(op)
    where = collections.defaultdict(list)
    for j in b.jobs:
        where[j['f']['id']].append(j)
    ev = {'R': 'recorded', 'V': 'village or sector recorded', 'E': 'estimate'}
    rows = {'GER': [], 'USSR': []}
    txt = Texts(op)

    def place_of(j, e):
        t = f', turn {j["turn"]}' if j['turn'] > 1 else ''
        n = g.nodes[j['node']] if 'node' in j else None
        return html.escape(f'{txt.where(n["mx"], n["my"], 0) if n else "no place"} (square {n["x"]}, {n["y"]}){t}: {ev.get(e, "estimate")}' if n else 'no free place')
    g = b.g
    for f in op.forms:
        mem = b.made[f['id']]['members']
        sq = collections.Counter()
        for p in mem:
            for r in (p.kid('pool').rows if p.kid('pool') else []):
                sq[re.sub(r'_[bcr]?com$', '', r[0][1])] += count(r)
        arms = ', '.join(f'{v} {ARMS.get(re.sub("^(rn_)?(rkka|wer)_", "", k), re.sub("^(rn_)?(rkka|wer)_", "", k))}' for k, v in sorted(sq.items()) if not re.search(r'_(com_|squad|team|corr)', k))
        inf = sum(v for k, v in sq.items() if re.search(r'_(com_|squad|team|corr)', k))
        hq = ''.join(place_of(j, f.get('hq_evidence')) for j in where[f['id']] if j['what'] == 'hq')
        bg = '<br>'.join(place_of(j, f['groups'][j['k']].get('evidence')) for j in where[f['id']] if j['what'] == 'group')
        up = two(op.by[f['parent']]['name'])[0] if f.get('parent') else ''
        rows[f['side']].append(''.join(f'<td>{c}</td>' for c in (
            f'<b>{html.escape(two(f["name"])[0])}</b><br><small>{html.escape(up)}</small>', html.escape(f.get('size', '') or ('' if f.get('empty') else 'unknown')),
            f'{len([p for p in mem if not is_group(p)])} platoons, {inf} squads' + (f'<br>{html.escape(arms)}' if arms else '') if mem else '', hq, bg,
            html.escape(f.get('stand_in', '')))))
    ti, c = two(op.d.get('text', {}).get('title', op.id))[0], op.start
    page = [f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{html.escape(ti)}: units</title>',
            '<style>body{font:15px/1.45 system-ui,sans-serif;max-width:1200px;margin:2em auto;padding:0 1em;color:#222;background:#fbfaf6}'
            'table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #d8d3c4;padding:6px 8px;text-align:left;vertical-align:top}'
            'th{background:#eeeadd}small{color:#666}div{overflow-x:auto}</style>',
            f'<h1>{html.escape(ti)}, {c.day} {MONTH[c.month][0]} {c.year}, {c:%H:%M}</h1>']
    for s, nm in (('USSR', 'Soviet side'), ('GER', 'German side')):
        page.append(f'<h2>{nm}</h2><div><table><tr><th>Unit<th>Size in the records<th>In the game<th>Headquarters<th>Battle groups<th>Stand-in for</tr>' +
                    ''.join(f'<tr>{r}</tr>' for r in rows[s]) + '</table></div>')
    out = a.out or os.path.join(op.dir, f'{op.id}_units.html')
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(page))
    print('wrote', out)


def cmd_templates(a):
    lib = Library(a.packs)
    for name in lib.files:
        pk = lib.pack(name)
        for f in pk.res.kids:
            m = pk.members[f.name]
            t = pk.T['eng'].get(f.get('name'), [''])[0]
            line = f'{name}:{f.name}'
            if not m or a.text and a.text.lower() not in (line + t).lower():
                continue
            sq = collections.Counter()
            for p in m:
                for r in (p.kid('pool').rows if p.kid('pool') else []):
                    sq[re.sub(r'_[bcr]?com$', '', r[0][1])] += count(r)
            veh = ', '.join(f'{v} {k}' for k, v in sorted(sq.items()) if not re.search(r'_(com_|squad|team|corr)', k))
            print(f'{line:44} {t:26} {sum(map(is_group, m))} groups, {"HQ" if any(map(is_hq, m)) else "NO HQ"}, {len(m)} platoons; {veh}')


def squad_names(path):
    """the squads the mod knows: first column of a list, or None without a list"""
    if not path:
        return None
    return {row[0] for row in csv.reader(open(path, encoding='utf-8')) if row}


def cmd_check(a):
    if a.file.endswith('.campack2'):
        return report(check_pack(a.file, squad_names(a.squads)), os.path.basename(a.file))
    op = Op(a.file)
    g = Graph(op)
    return report(check_op(op, g, place(op, g)), op.id)


def cmd_preview(a):
    op = Op(a.file)
    g = Graph(op)
    out = a.out or os.path.join(op.dir, f'{op.id}.png')
    print(preview(op, g, place(op, g), out, a.turn))
    return True


def cmd_build(a):
    op = Op(a.file)
    b = Build(op)
    if not report(check_op(op, b.g, b.jobs) + [('note', n) for n in b.notes], op.id):
        return False
    out = a.out or os.path.join(op.dir, 'build')
    os.makedirs(out, exist_ok=True)
    ok, made = True, []
    for side in ('GER', 'USSR'):
        oid, data = b.side(side)
        tmp = os.path.join(out, 'new_' + oid + '.campack2')
        with open(tmp, 'wb') as fh:
            fh.write(data)
        made.append((tmp, os.path.join(out, oid + '.campack2')))
    for tmp, final in made:
        ok = report(check_pack(tmp, op.squads), os.path.basename(final)[:-9]) and ok
    for tmp, final in made:
        if ok:
            os.replace(tmp, final)
            print('wrote', final)
        else:
            os.remove(tmp)
    return ok


def _build(job):
    path, out = job
    say = io.StringIO()
    with contextlib.redirect_stdout(say):
        try:
            ok = cmd_build(argparse.Namespace(file=path, out=out))
        except (OpError, OSError, ValueError, KeyError) as e:
            ok = print('ERROR', e)
    return bool(ok), say.getvalue()


def cmd_campaigns(a):
    d = read_campaigns(a.file)
    here = os.path.dirname(os.path.abspath(a.file))
    out = a.out or os.path.join(here, 'camps')
    jobs, used, ok = [], {}, True
    for c in d['campaigns']:
        ops = [Op(os.path.join(here, o, 'operation.json')) for o in c['operations']]
        folder = {o.d['chapter'] for o in ops}
        if len(folder) > 1:
            raise OpError(f'{two(c["title"])[0]}: its battles name different campaign folders: ' + ', '.join(sorted(folder)))
        folder = folder.pop()
        if folder in used:
            raise OpError(f'{two(c["title"])[0]} and {used[folder]} use the same campaign folder {folder}, so the game would show them as one')
        if [o.start for o in ops] != sorted(o.start for o in ops):
            raise OpError(f'{two(c["title"])[0]}: its battles are not in the order of their dates')
        used[folder] = two(c['title'])[0]
        to = os.path.join(out, folder)
        os.makedirs(to, exist_ok=True)
        if d.get('picture') and ops[0].sw:
            o = ops[0]
            lat = o.sw[0] + o.H / 2 / DEG
            pic = campaign_picture(os.path.join(here, d['picture']), lat, o.sw[1] + o.W / 2 / DEG / math.cos(math.radians(lat)))
            with open(os.path.join(to, folder.lower() + '.tga'), 'wb') as fh:
                fh.write(pic)
        jobs += [(os.path.join(o.dir, 'operation.json'), to) for o in ops]
    with concurrent.futures.ProcessPoolExecutor() as ex:
        for good, text in ex.map(_build, jobs):
            print(text, end='')
            ok &= good
    for folder, title in used.items():
        print(f'{title}: {folder}, {len(glob.glob(os.path.join(out, folder, "*.campack2")))} packs')
    if ok:
        game = d.get('game_folder', 'data\\common\\<mod>\\shared\\camps')
        rows = ['campaign\tbattle\tterrain it needs\tfile\tbytes\tsha256\tgoes to']
        for folder, title in used.items():
            for c in d['campaigns']:
                if two(c['title'])[0] != title:
                    continue
                names = [(folder.lower() + '.tga', 'campaign picture', '')] + [(f'{o}_{x}.campack2', o, Op(os.path.join(here, o, 'operation.json')).terrain)
                                                                           for o in c['operations'] for x in ('GER', 'RUS')]
                for n, battle, ter in names:
                    q = os.path.join(out, folder, n)
                    if os.path.exists(q):
                        raw = open(q, 'rb').read()
                        rows.append('\t'.join([title, battle, ter, f'{folder}/{n}', str(len(raw)), hashlib.sha256(raw).hexdigest(), f'{game}\\{folder}\\{n}']))
                    else:
                        ok = print(f'ERROR {folder}/{n} was not written')
        with open(os.path.join(out, 'files.tsv'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(rows) + '\n')
        print(f'{len(rows) - 1} files listed in files.tsv: what goes where, with size and checksum')
    return bool(ok)


def cmd_selftest(a):
    ok = True
    for p in sorted(glob.glob(os.path.join(a.packs, '**', '*.campack2'), recursive=True)):
        items = P.read_pack(p)
        same = P.pack_bytes(items) == open(p, 'rb').read()
        for n, k, l, d in items:
            if k == 'config':
                same &= P.dump(*P.load(d)) == d
            elif k == 'text':
                same &= P.dump_text(*P.load_text(d)) == d
        print('same bytes' if same else 'DIFFERENT ', os.path.basename(p))
        ok &= same
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('new'); s.add_argument('folder')
    for k in ('id', 'sw', 'squares', 'start', 'packs', 'base'):
        s.add_argument('--' + k, required=True)
    s.add_argument('--turns', type=int, required=True); s.add_argument('--chapter'); s.add_argument('--polygon')
    s = sub.add_parser('lines'); s.add_argument('file'); s.add_argument('layers', nargs='+')
    s = sub.add_parser('ground'); s.add_argument('file'); s.add_argument('layers', nargs='+')
    s = sub.add_parser('trenches'); s.add_argument('file'); s.add_argument('layers', nargs='+')
    s = sub.add_parser('sheet'); s.add_argument('file'); s.add_argument('-o', '--out')
    s = sub.add_parser('fronts'); s.add_argument('file'); s.add_argument('files', nargs='+')
    s = sub.add_parser('view'); s.add_argument('file', nargs='+'); s.add_argument('-o', '--out'); s.add_argument('--background', help='folder with tiles.json and the map tiles')
    s = sub.add_parser('templates'); s.add_argument('packs'); s.add_argument('text', nargs='?')
    s = sub.add_parser('check'); s.add_argument('file'); s.add_argument('--squads', help='list of the squads the mod has')
    s = sub.add_parser('preview'); s.add_argument('file'); s.add_argument('-o', '--out'); s.add_argument('--turn', type=int, default=1)
    s = sub.add_parser('build'); s.add_argument('file'); s.add_argument('-o', '--out')
    s = sub.add_parser('campaigns'); s.add_argument('file'); s.add_argument('-o', '--out')
    s = sub.add_parser('selftest'); s.add_argument('packs')
    a = ap.parse_args()
    try:
        ok = globals()['cmd_' + a.cmd](a)
    except (OpError, OSError, ValueError, KeyError, sqlite3.Error) as e:
        print('ERROR', e)
        ok = False
    sys.exit(0 if ok in (None, True) else 1)


if __name__ == '__main__':
    main()
