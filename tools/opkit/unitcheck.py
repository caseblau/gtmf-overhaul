"""Does a unit hold what its name says?  Five checks on a finished pack, for any battle.

python3 unitcheck.py <operation.json> <pack.campack2> [--records units.csv] [--support support_rows.csv] [-o faults.csv]

1 kind      the weapons of a formation against the kind in its name (mortar, howitzer, rocket, anti-tank, self-propelled, tank ...)
2 size      guns, mortars, rockets, self-propelled, anti-tank, Flak: a group = command element + 2 to 3 batteries (rule of 24 Dec);
            the level in its name (brigade, regiment, battalion, company, battery) against what it holds; battle groups that
            show with one platoon; tank and self-propelled groups below company size
3 strength  against the recorded number (units.csv, column records_say), else against the official table (TOE below)
4 too big   battle groups above the game's normal size (95 % of the game's 2,119 groups have at most 33 squads) while the
            formation keeps nothing outside its groups
5 left out  a kind of weapon the formation holds only in platoons outside every battle group (its reserve) and calls from nowhere:
            it comes onto the map only if somebody swaps it in; and, with check 3, weapons of the record that are in the pack nowhere
Needs opkit.py and gtpack.py beside it (or OPKIT=folder)."""
import sys, os, re, csv, json, argparse, collections
sys.path.insert(0, os.environ.get('OPKIT', os.path.dirname(os.path.abspath(__file__))))
import opkit as O

# what a squad is, by its name in the game's and the mod's tables
WEAPON = [('rocket launcher', r'nbw|bm13|_m13|bm8|wgr'), ('mortar', r'_mt\d|pm38|grw|_gr42|mt120|mt82|mt50'),
          ('howitzer', r'm30|lefh|sfh|_d1_|ml20|b4'), ('infantry gun', r'leig|sig33|pp27'), ('field gun', r'zis3|f22|k18|div_gun'),
          ('anti-tank gun', r'm42_44|53k|zis2|pak\d|atg|_52k'), ('anti-aircraft gun', r'flak|dshk|61k|zu23'),
          ('self-propelled gun', r'su76|su85|su100|su122|su152|isu|stug|stuh|jpz|marder|hetzer|hummel|wespe|nashorn|m10'),
          ('tank', r't34|t70|t60|is2|kv1|kv85|pz\d|tiger|m4a2|valentine'), ('armoured car', r'ba64|ba20|sdkfz23|sdkfz22|m3a1_scout|uc_mk')]
WEAPON = [(k, re.compile(p)) for k, p in WEAPON]
SKIP = re.compile(r'_com_|_ccom$|_bcom$|squad_|corr_|_team_')

def klass(squad):
    base = re.sub(r'_(com|ccom|bcom)$', '', squad)
    if SKIP.search(base) and not re.search(r'su\d|stug|jpz|pz\d|t34|t70|is2|marder|ba64|sdkfz', base):
        return None
    for k, rx in WEAPON:
        if rx.search(base):
            return k
    return None

# the kind a name promises, and the weapons that fit it; first match wins
KIND = [('rocket', r'(?i)rocket|guards mortar|gds mortar|M-13|nebel|werfer', {'rocket launcher'}),
        ('mortar', r'(?i)mortar|\bMtr', {'mortar'}),
        ('self-propelled', r'(?i)\bSPGR|self-prop|\bSP\b|StuG|aslt gun|assault gun|SU-\d|Jagdpanzer|JgPz|Pz ?Jg', {'self-propelled gun'}),
        ('anti-tank', r'(?i)anti-tank|\bAT\b|destroyer|iptap|\bATR\b|Pak', {'anti-tank gun', 'field gun', 'self-propelled gun'}),
        ('howitzer', r'(?i)\bhow', {'howitzer'}),
        ('anti-aircraft', r'(?i)flak|anti-aircraft|\bAA\b', {'anti-aircraft gun'}),
        ('artillery', r'(?i)\bart|gun bde|gun art|\bGAR\b|\bLAB\b', {'howitzer', 'field gun', 'infantry gun', 'anti-tank gun', 'mortar'}),
        ('tank', r'(?i)\btank|\bTBde|\bTR\b|Pz Rgt|Panzer (Rgt|Regt|Abt|Bn)|\bTk\b', {'tank', 'self-propelled gun'})]
KIND = [(k, re.compile(p), ok) for k, p, ok in KIND]
LEVEL = [('brigade', r'(?i)\bbde\b|brigade|бр\b', 24), ('regiment', r'(?i)\bRgt\b|\bRegt\b|regiment|\b[A-Z]{1,3}R\b|SPGR', 12),
         ('battalion', r'(?i)\bbn\b|battalion|\bAbt\b', 8), ('battery', r'(?i)\bbty\b|battery', 3), ('company', r'(?i)\bcoy\b|company', 3)]
LEVEL = [(k, re.compile(p), n) for k, p, n in LEVEL]
# official tables of the main weapon: research/establishments (German: KStN rows named there), Soviet shtat of 1944
TOE = {('self-propelled', 'regiment'): (21, 'shtat 010/484 and 010/462: 21 guns (16 on the older table)'),
       ('self-propelled', 'brigade'): (31, 'assault gun brigade, KStN 446 x 3 + 416: 31 guns'),
       ('tank', 'brigade'): (65, 'shtat 010/500: 65 T-34'), ('mortar', 'regiment'): (36, 'shtat 08/106: 36 mortars of 120 mm'),
       ('mortar', 'brigade'): (108, 'three regiments of 36'), ('howitzer', 'regiment'): (24, 'howitzer regiment: 24 to 28 howitzers'),
       ('rocket', 'regiment'): (24, 'guards mortar regiment: 24 launchers; German rocket regiment: 54'), ('anti-tank', 'regiment'): (24, 'anti-tank regiment: 24 guns')}
GAME_P95_SQUADS = 33          # measured on the game's own 2,119 battle groups: median 19, 90 % up to 29, 95 % up to 33
RECORD = re.compile(r'(\d+)\s+(?:(?:light|heavy|medium|field)\s+)?(?:and\s+(\d+)\s+(?:light|heavy|medium)\s+)?(tanks?|mortars?|howitzers?|self-propelled guns?|assault guns?|SU-\d+|ISU-\d+|T-34|T-70|IS-2|M-13 launchers?|rocket launchers?|launchers?|guns?)\b')
REC_KIND = lambda w: ('tank' if re.match(r'tank|T-34|T-70|IS-2', w) else 'mortar' if w.startswith('mortar') else 'howitzer' if w.startswith('how') else
                      'self-propelled gun' if re.match(r'self|assault|SU|ISU', w) else 'rocket launcher' if 'launcher' in w else 'gun')

def english(name):
    return (name[0] if isinstance(name, (list, tuple)) else str(name or ''))

def check(op_path, pack_path, records=None, support=None):
    op = json.load(open(op_path, encoding='utf-8'))
    pk = O.Pack(pack_path)
    date = '_'.join(op['id'].split('_')[:2])
    tubes = {}
    part = [('mt120_coy', 6), ('mt120_bat', 4), ('mt120_plat', 2), ('nbw41_plat', 6), ('bm13_plat', 8), ('b4x3', 3), ('mrs18_plat', 3), ('ml20x2', 2), ('fk295r', 2), ('zis3_sq', 2)]
    call_size = lambda c: tubes.get(c) or next((n for k, n in part if k in c), 4)      # barrels behind one call
    if support and os.path.exists(support):
        for r in csv.reader(open(support, encoding='utf-8')):
            if len(r) > 6 and r[6][:1].isdigit():
                tubes[r[1]] = int(r[6].split(';')[0])
    rec = {}
    if records and os.path.exists(records):
        for r in csv.DictReader(open(records, encoding='utf-8')):
            if r['date'] == date:
                rec[r['unit']] = r.get('records_say', '')
    plat = {a.name: a for a in pk.act.kids if not O.is_group(a)}
    groups = [a for a in pk.act.kids if O.is_group(a)]
    in_group = {n for g in groups for n, _ in g.kid('slots').table() if n}
    kind_of = lambda p: O.unfcc(p.get('real_type'))
    ids = {f['id'] for f in op['formations']}
    lender = {}                       # an observer lent to another formation is named <borrower>_fo_<lender without side>_<n>
    for n in plat:
        m = re.match(r'^[a-z]+_.+_fo_(.+)_\d+$', n)                # the borrower may be of another army (Polish brigade, Soviet guns)
        own = [i for i in ids if m and i.split('_', 1)[-1] == m.group(1)]
        if len(own) == 1:
            lender[n] = 'p_' + own[0]
    out = []
    def fault(no, f, what, detail):
        out.append(dict(battle=op['id'], check=no, unit=f['id'], name=english(f.get('name')), fault=what, detail=detail))
    for f in op['formations']:
        pool, name = 'p_' + f['id'], english(f.get('name'))
        mine = [p for p in plat.values() if p.get('pool') == pool]
        if not mine:
            continue
        lent = [p for n, p in plat.items() if lender.get(n) == pool]
        on, off, out_ = collections.Counter(), collections.Counter(), collections.Counter()
        for p in mine:
            for r in p.kid('pool').table():
                k = klass(r[0])
                if k and (p.name in in_group or O.is_hq(p)):
                    on[k] += r[1][0]
                elif k:
                    out_[k] += r[1][0]
        for p in [q for q in mine if q.name not in lender] + lent:     # an observer calls guns that stand off the map
            for r in p.kid('pool').table():
                if r[4]:
                    k2 = klass(r[4].replace('artsup', '')) or 'gun'
                    off[k2] += call_size(r[4]) * r[1][0]
        total = on + off + out_
        want = next(((k, ok) for k, rx, ok in KIND if rx.search(name)), None)
        level = next(((k, n) for k, rx, n in LEVEL if rx.search(name)), None)
        show = lambda c: ', '.join(f'{v} {k}' for k, v in c.most_common()) or 'nothing'
        # 1 kind
        light = ('armoured car',) if want and want[0] == 'anti-aircraft' else ('armoured car', 'anti-aircraft gun')
        heavy = collections.Counter({k: v for k, v in total.items() if k not in light})
        if want and heavy:
            fit = sum(v for k, v in heavy.items() if k in want[1])
            if fit * 2 < sum(heavy.values()):
                fault(1, f, f'called {want[0]}, holds other weapons', f'on the map {show(on)}; off the map {show(off)}')
        elif want and want[0] != 'artillery' and not heavy:
            fault(1, f, f'called {want[0]}, holds no such weapon on the map and no observer that calls it', f'{len(mine)} platoons; a unit kept off the map on purpose needs its observer')
        # 2 size
        main = sum(v for k, v in heavy.items() if not want or k in want[1])
        sums = collections.Counter()
        text = re.sub(r'tank destroyers?', 'self-propelled guns', rec.get(f['id'], ''))
        text = re.sub(r'(\d+) (Pz IV|Pz V|Panthers?|Tigers?)', r'\1 tanks', text)
        for m in RECORD.finditer(text):
            n, n2, w = m.groups()
            more = re.match(r'(?: of \d+ mm)?,? (?:and )?(\d+) of \d+ mm', text[m.end():])      # "18 mortars of 82 mm, 6 of 120 mm"
            sums[REC_KIND(w)] += int(n) + int(n2 or 0) + (int(more.group(1)) if more else 0)
        if sums.get('gun') and sums.get('howitzer'):               # "30 guns of 76 mm, 10 howitzers": count all barrels together
            sums['gun'] += sums.pop('howitzer')
        said = [(n, k + 's') for k, n in sums.items()]
        if want and level and not said and 0 < main < level[1]:
            fault(2, f, f'called a {level[0]}, holds {main} main weapons, and the record of that day names no number', f'{show(heavy)}; a {level[0]} has at least {level[1]}. Not a fault once records_say gives the low number')
        for g in groups:
            if g.get('pool') != pool:
                continue
            mem = [plat[n] for n, _ in g.kid('slots').table() if n in plat]
            fight = [p for p in mem if kind_of(p) in ('UNI', 'STR', 'SUP', 'SUPM', 'SCT')]
            squads = sum(r[1][0] for p in mem for r in p.kid('pool').table())
            arm = sum(r[1][0] for p in mem for r in p.kid('pool').table() if klass(r[0]) in ('tank', 'self-propelled gun'))
            ART = ('rocket launcher', 'mortar', 'howitzer', 'infantry gun', 'field gun', 'anti-tank gun', 'anti-aircraft gun', 'self-propelled gun')
            gunp = [p for p in fight if any(klass(r[0]) in ART for r in p.kid('pool').table())]
            bat = {re.sub(r'_\d+p$', '', p.name) for p in gunp}
            allbat = {re.sub(r'_\d+p$', '', p.name) for p in mine if kind_of(p) in ('UNI', 'STR', 'SUP', 'SUPM') and any(klass(r[0]) in ART for r in p.kid('pool').table())}
            if gunp and len(gunp) * 2 > len(fight) and want and want[0] != 'tank' and (len(bat) > 3 or (len(bat) < 2 and len(allbat) >= 2)):
                fault(2, f, f'battle group {g.name} holds {len(bat)} batteries', f'rule of 24 Dec: a command element with 2 to 3 batteries, the rest in another group or the reserve; batteries: {", ".join(sorted(bat))}')
            elif len(fight) == 1:
                fault(2, f, f'battle group {g.name} shows with one platoon', f'{fight[0].name}: {", ".join(f"{r[1][0]} {r[0]}" for r in fight[0].kid("pool").table())}')
            elif want and want[0] in ('tank', 'self-propelled') and 0 < arm < (7 if want[0] == 'tank' else 4) and not any(k in ('tanks', 'self-propelled guns') for _, k in said):
                fault(2, f, f'battle group {g.name} has {arm} armoured vehicles', f'a tank company has 10, a self-propelled battery 4 or 5; platoons: {", ".join(p.name for p in fight)}')
            # 4 too big
            spare = [p for p in mine if p.name not in in_group and kind_of(p) in ('UNI', 'STR', 'SUP', 'SUPM')]
            if squads > GAME_P95_SQUADS and not spare:
                fault(4, f, f'battle group {g.name} holds {squads} squads in {len(mem)} platoons', f'the game: 95 % of its groups hold at most {GAME_P95_SQUADS}; nothing of the formation is kept outside its groups')
        # 3 strength
        if said:
            for n, w in said:
                k = w[:-1]
                have = sum(v for kk, v in total.items() if kk == k or (k == 'gun' and kk in ('field gun', 'howitzer', 'anti-tank gun', 'infantry gun')))
                share = lambda c: sum(v for kk, v in c.items() if kk == k or (k == 'gun' and kk in ('field gun', 'howitzer', 'anti-tank gun', 'infantry gun')))
                if abs(have - n) > max(1, 0.1 * n) and (want or have < n):     # a rifle regiment's "guns" may or may not count its anti-tank guns
                    fault(3, f, f'the records say {n} {w}, the pack holds {have}' + (f': {n - have} are nowhere' if have < n else ''),
                          f'in battle groups {share(on)}, called from off the map {share(off)}, in reserve platoons {share(out_)}; record: {rec[f["id"]][:120]}')
        elif want and level and (want[0], level[0]) in TOE and main:
            n, src = TOE[want[0], level[0]]
            if main < 0.6 * n:
                fault(3, f, f'official table {n}, the pack holds {main}, and no lower strength is recorded', src)
        # 5 left out
        only = collections.Counter({k: v for k, v in out_.items() if not on.get(k) and not off.get(k) and k != 'armoured car'})
        if only:
            lost = [p.name for p in mine if p.name not in in_group and not O.is_hq(p) and any(klass(r[0]) in only for r in p.kid('pool').table())]
            fault(5, f, f'{show(only)} only in reserve platoons, in no battle group', ', '.join(lost[:12]) + (' ...' if len(lost) > 12 else ''))
    return out

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('operation'); ap.add_argument('pack'); ap.add_argument('--records'); ap.add_argument('--support'); ap.add_argument('-o', '--out')
    a = ap.parse_args()
    rows = check(a.operation, a.pack, a.records, a.support)
    names = {1: 'kind', 2: 'size', 3: 'strength', 4: 'too big', 5: 'left out'}
    print(f'{rows[0]["battle"] if rows else os.path.basename(a.pack)}: {len(rows)} faults', dict(collections.Counter(names[r['check']] for r in rows)))
    for r in rows:
        print(f'  {names[r["check"]]:9} {r["unit"]} ({r["name"]}): {r["fault"]}. {r["detail"]}')
    if a.out:
        new = not os.path.exists(a.out)
        with open(a.out, 'a', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, ['battle', 'check', 'unit', 'name', 'fault', 'detail'])
            if new:
                w.writeheader()
            w.writerows(rows)
