"""What a battle group holds and what can support it, for the two map pages: its spots as they stand in the built operation, the platoon in each
spot with men, vehicles and weapons, and the platoons, observers and aircraft it can still draw from the formations it names.
Everything is read from the built operation and game-build/units (squad_men.csv, squad_equipment.csv, support_rows.csv); only the plain words for
the game's names stand here, and a name without a word stops the build."""
import base64, collections, csv, glob, io, json, os, re
import opkit as O

GB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'game-build')
rows = lambda *p: csv.DictReader(open(os.path.join(GB, *p), encoding='utf-8-sig'))
SPRITE = {'plu_field_com': 'Company command', 'plu_batcmd': 'Battery command', 'plu_tankcmd': 'Tank company command', 'plu_commander': 'Battalion command', 'plu_tankbncmd': 'Tank battalion command',
          'plu_rifles': 'Infantry platoon', 'plu_smg': 'Submachine gun platoon', 'plu_scouts': 'Scouts', 'plu_fo': 'Observer', 'plu_mortars': 'Mortar platoon', 'plu_atrs': 'Anti-tank rifle platoon', 'plu_saps': 'Engineer platoon',
          'pl_maxim': 'Machine gun platoon', 'pl_mg42': 'Machine gun platoon', 'pl_ds39': 'Heavy anti-aircraft machine guns', 'pl_53k': '45 mm gun platoon', 'pl_pp27': '76 mm infantry gun platoon', 'pl_zis3': '76 mm gun platoon',
          'pl_m30': '122 mm howitzer platoon', 'pl_pak40': '7.5 cm anti-tank gun platoon', 'pl_pak35': 'Anti-tank gun platoon', 'pl_leig': '7.5 cm infantry gun platoon', 'pl_lefh': '10.5 cm howitzer platoon', 'pl_c17s_howit': '15 cm howitzer platoon',
          'pl_flak36': 'Anti-aircraft gun platoon', 'pl_sdkfz251': 'Half-track platoon', 'pl_sdkfz232': 'Armoured car platoon', 'pl_ba64': 'Armoured car platoon', 'pl_wscout': 'Scout car platoon', 'pl_stug': 'Assault gun platoon', 'pl_su152': 'Heavy SP gun platoon',
          'pl_t34_42': 'Tank platoon', 'pl_pz4g': 'Tank platoon', 'pl_pz5': 'Tank platoon', 'pl_t70': 'Light tank platoon', 'pl_kv1': 'Heavy tank platoon'}
GEAR = {'sdkfz251c1': 'Sd.Kfz. 251 half-track', 'sdkfz251c2': 'Sd.Kfz. 251/2 with mortar', 'sdkfz251c9': 'Sd.Kfz. 251/9 with 7.5 cm gun', 'sdkfz251c10': 'Sd.Kfz. 251/10 with 3.7 cm gun', 'sdkfz251c4': 'Sd.Kfz. 251/4', 'sdkfz250a1': 'Sd.Kfz. 250',
        'sdkfz232_8': 'eight-wheeled armoured car', 'opel_blitz_36': 'Opel Blitz truck', 'gazmm_42': 'GAZ-MM truck', 'zis5v': 'ZIS-5 truck', 'jwillys': 'Willys jeep', 'm3a1_scout': 'M3A1 scout car', 'uc_mk1': 'Universal Carrier', 'uc_mk1_lin': 'Universal Carrier',
        'ba64': 'BA-64 armoured car', 'stug3f8': 'StuG III', 'marder3h': 'Marder III', 'pz4gl': 'Panzer IV', 'pz5dl': 'Panther', 'jpz4': 'Jagdpanzer IV', 'su76m': 'SU-76M', 'su85m': 'SU-85M', 'su152_late': 'SU-152', 'is2': 'IS-2', 't3485': 'T-34-85',
        't34_utz_m42': 'T-34', 't34_utz_m42_late': 'T-34', 't34_utz_m42_early': 'T-34', 't70m': 'T-70', 'mg42': 'heavy MG 42', 'dshk': 'DShK 12.7 mm', 'm30m38': '122 mm howitzer', 'm42': '45 mm gun M-42', 'mt82': '82 mm mortar', 'pm38': '120 mm mortar',
        'm27': '76 mm infantry gun', 'zis3': '76 mm ZiS-3 gun', 'grw34': '8 cm mortar', 'lefh18m': '10.5 cm howitzer', 'leig18': '7.5 cm infantry gun', 'nbw41': '15 cm rocket launcher', 'pak40': '7.5 cm Pak 40', 'sfh414f': '15 cm howitzer',
        'flak36': '8.8 cm Flak', 'flak37': '3.7 cm Flak', 'flak38': '2 cm Flak', 'flakv38': 'four-barrelled 2 cm Flak'}
ARM = {'MOSIN': 'rifle', 'KAR98': 'rifle', 'KAR98GR': 'rifle with grenade launcher', 'SVT40': 'self-loading rifle', 'G43': 'self-loading rifle', 'MOSINS': 'sniper rifle', 'KAR98_S39': 'sniper rifle', 'KAR98_S41': 'sniper rifle', 'PPSH41': 'submachine gun',
       'PPS43': 'submachine gun', 'MP38': 'submachine gun', 'STG44': 'assault rifle', 'DP': 'light machine gun', 'CDT42': '', 'MG34H': 'light machine gun', 'MG42H': 'light machine gun', 'MAXIM': 'Maxim machine gun', 'PTRD': 'anti-tank rifle', 'PTRS': 'anti-tank rifle',
       'RPZB54': 'Panzerschreck', 'PZF_TR': 'Panzerfaust', 'KAR98_PF': 'rifle and Panzerfaust', 'STG44_PF': 'assault rifle and Panzerfaust', 'flamethrower': 'flamethrower', 'NAGANT': '', 'TT33': '', 'LUGER': '', 'P38': '', 'GREN_TR': ''}
ORDER = ['light machine gun', 'Maxim machine gun', 'anti-tank rifle', 'Panzerschreck', 'Panzerfaust', 'rifle and Panzerfaust', 'assault rifle and Panzerfaust', 'flamethrower', 'sniper rifle', 'assault rifle', 'submachine gun', 'self-loading rifle', 'rifle with grenade launcher', 'rifle']
CALL = {'zis3': '76 mm gun', 'm30': '122 mm howitzer', 'mt120': '120 mm mortar', 'mt82': '82 mm mortar', 'mt82d': '82 mm mortar', 'pp27': '76 mm infantry gun', 'bm13': 'M-13 rocket launcher', 'ml20x2': '152 mm gun', 'ml20x4': '152 mm gun', 'b4x2': '203 mm howitzer',
        'b4x3': '203 mm howitzer', 'br5x2': '280 mm mortar', 'su152x2': '152 mm self-propelled gun', 'grw34': '8 cm mortar', 'gr42': '12 cm mortar', 'leig': '7.5 cm infantry gun', 'sig33': '15 cm infantry gun', 'lefh': '10.5 cm howitzer', 'sfh414f': '15 cm howitzer',
        'sk18': '10 cm gun', 'nbw41': '15 cm rocket launcher', 'fk295r': '7.5 cm field gun', 'mrs18': '21 cm howitzer', 'swg41': '30 cm rocket launcher', 'il2': 'Il-2 ground-attack aircraft', 'ju87': 'Ju 87 dive bomber', 'fw190': 'Fw 190 fighter-bomber'}
MEN = {r['squad']: int(r['men']) for r in rows('units', 'squad_men.csv')}
SQUAD = {}                                                                # squad -> its men and vehicles, for the August or the January battles
for r in rows('units', 'squad_equipment.csv'):
    SQUAD.setdefault(r['squad'], collections.OrderedDict()).setdefault(r['battles_and_number'], []).append(r)
AIR = {r['name']: int(r['men_or_guns']) for r in rows('units', 'names_in_game.csv') if 'airsup_' in r['name'] and (r['men_or_guns'] or '').isdigit()}
ROWS = {r['call']: (sum(int(x) for x in r['rounds by shell type'].split(';')), int(r['tubes; spread m; 0; time value'].split(';')[0])) for r in rows('units', 'support_rows.csv')}
for f in glob.glob(os.path.join(GB, 'units', '**', '*.delta'), recursive=True):      # the mod's own calls
    for m in re.finditer(r"\|supports\|[@\w]+\|(\w+)\|s:\w+\|s:\w+\|u:'ART'\|a:([\d;]+)\|a:\d+\|a:(\d+)", open(f, encoding='utf-8').read()):
        ROWS.setdefault(m[1], (sum(map(int, m[2].split(';'))), int(m[3])))


SIGNS = os.path.join(GB, '..', 'game-study', 'operation-screens', 'signs')      # the game's own pictures; they stay out of the public repository
sign = json.load(open(os.path.join(SIGNS, 'signs.json'))) if os.path.isdir(SIGNS) else {}
TINT = {'G': (153, 153, 153), 'S': (190, 50, 52)}                         # what the game makes of the white in a sign: German grey, Soviet red (as its "?" for a Soviet unit)
KEY = {'G': ['rp_commander', 'rp_rgtcmd', 'rp_divcmd', 'bg_rifles', 'bg_tank', 'bg_spguns', 'bg_artillery', 'bg_atguns', 'bg_aaguns', 'bg_mech', 'bg_saps', 'bg_scouts'],      # the signs of the legends
       'S': ['rp_commander', 'rp_rgtcmd', 'rp_divcmd', 'rp_rifles', 'rp_tank', 'rp_htank', 'rp_spguns', 'bg_artillery', 'rp_howit', 'rp_mortars', 'bg_atguns', 'rp_scouts']}
drawn = set()                                                             # signs asked for since the start; fragment() puts them on the page


def icon(p, group):
    """the game's sign for a platoon or a battle group (its table tm_remap or tm_remap_bg)"""
    t = 'G' if p.get('side') == O.GER else 'S'                            # German units have the German set of signs, Soviet and Polish units the Soviet one
    n = sign.get(p.get('str_sprite'), {'G': ('rp_commander', 'bg_rifles'), 'S': ('rp_commander', 'rp_rifles')})[t][group]
    drawn.add((n, t))
    return n


def title(spots, f):
    """the label under the sign as the game writes it, company and regiment: "5./130" German, "4/100" Soviet; a unit without numbered companies keeps its own short name"""
    s = re.sub(r'^I+/', '', O.two(f.get('short') or f['name'])[0])
    m = next((m for x in spots if x[0] in ('COM', 'COMC') and len(x) > 1 for m in [re.search(r'(\d+)(?:st|nd|rd|th) (?:Company|Battery)', x[2])] if m), None)
    text = next((x[2] for x in spots if x[0] in ('COM', 'COMC') and len(x) > 1), '')
    b = re.search(r'(\d)(?:st|nd|rd|th) Battalion|(SMG) battalion', text)
    if m and b:                                                           # led by the first company of a battalion: the battalion counts
        return f"{b[2] or ['', 'I', 'II', 'III', 'IV'][int(b[1])]}/{s}"
    return s if not m else f"{m[1]}{'./' if f['side'] == 'GER' else '/'}{s}"


def fragment():
    """bgroups.html with the pictures of the signs, nodes and key points behind it, for both pages"""
    out = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bgroups.html'), encoding='utf-8').read()
    if not sign:
        plain = '<path d="M30 14h68l16 16v68l-16 16H30L14 98V30z" fill="%s" stroke="#000" stroke-width="6"/>'
        return out + '<svg width="0" height="0" style="position:absolute" aria-hidden="true">' + ''.join(
            f'<symbol id="{n}_{t}" viewBox="0 0 128 128">{plain % ("#999" if t == "G" else "#be3234")}</symbol>' for n, t in sorted(drawn)) + ''.join(
            f'<symbol id="{n}" viewBox="0 0 32 32"><circle cx="16" cy="16" r="12" fill="#eee" stroke="#000" stroke-width="3"/></symbol>' for n in ('move_pt', 'key_pt')) + '</svg>'
    from PIL import Image
    def picture(n, tint=None, box=None):
        im = Image.open(os.path.join(SIGNS, n + '.png')).convert('RGBA')
        im = im.crop(box) if box else im
        if tint:
            im = Image.merge('RGBA', [c.point(lambda v, t=t: v * t // 255) for c, t in zip(im.split()[:3], tint)] + [im.getchannel('A')])
        b = io.BytesIO(); im.save(b, 'WEBP', quality=90, method=6)
        return im.width, 'data:image/webp;base64,' + base64.b64encode(b.getvalue()).decode()
    todo = [(f'{n}_{t}', f'{n}_{t}', TINT[t]) for n, t in sorted(drawn | {(n, t) for t, l in KEY.items() for n in l})] + [('move_pt', 'move_pt', (230, 230, 230)), ('key_pt', 'key_pt', None)]
    body = ''
    for i, n, c in todo:
        w, src = picture(n, c)
        body += f'<symbol id="{i}" viewBox="0 0 {w} {w}"><image width="{w}" height="{w}" href="{src}"/></symbol>'
    return out + f'<svg width="0" height="0" style="position:absolute" aria-hidden="true">{body}</svg>'


def word(table, key, what):
    if key not in table:
        raise SystemExit(f'bgroups.py: no plain word for the {what} {key}; add it')
    return table[key]


many = lambda n, w: f'{n} × {w}'
def arms(squads, day):
    """(vehicles and guns, hand weapons) of [(squad, number)] in words; shares like "PPSH41 80%" count as expected numbers"""
    gear, hand = collections.Counter(), collections.Counter()
    for s, n in squads:
        blocks = word(SQUAD, s, 'squad'); b = next((v for k, v in blocks.items() if day in k), next(iter(blocks.values())))
        for r in b:
            k = n * int(r['men_or_vehicles'])
            if r['kind'] != 'soldier':
                gear[word(GEAR, r['game_entry'], 'vehicle or gun')] += k
                continue
            for x in filter(None, (x.strip() for x in r['weapons'].split(','))):
                m = re.fullmatch(r'(\w+)(?: (\d+)%)?', x); w = word(ARM, m[1], 'weapon')
                if w:
                    hand[w] += k * int(m[2] or 100) / 100
    return ', '.join(many(n, w) for w, n in gear.most_common()), ', '.join(many(round(hand[w]), w) for w in ORDER if round(hand[w]))


def label(p, b):
    """which platoon it is: its own name in the operation, else company and number after its name in the files"""
    t = b.text['eng'].get(p.get('name'))
    if t:
        return ' '.join(t)
    n = lambda x: f"{x}{'th' if 10 < int(x) < 20 else {'1': 'st', '2': 'nd', '3': 'rd'}.get(x[-1], 'th')}"
    out = []
    for x in p.name.split('_')[2:]:
        m = re.fullmatch(r'(\d+)(b|c|p|mgc|mg|mtc|mt|smgc)', x)
        if m:
            out.append(n(m[1]) + {'b': ' Battalion', 'c': ' Company', 'p': ' platoon', 'mgc': ' Machine Gun Company', 'mg': ' Machine Gun Company', 'mtc': ' Mortar Company', 'mt': ' Mortar Company', 'smgc': ' Submachine Gun Company'}[m[2]])
    return ', '.join(out)


def table(op, b):
    """types of platoon, what every formation still has free, and the spots of every battle group"""
    day = f'{op.start:%d.%m}.'
    plat, types, index, names = {q.name: q for q, _ in b.act}, [], {}, {}
    unit = {q.name: (q.get('pool') or '')[2:] for q, _ in b.act}

    def kind(p):
        t, sq = O.unfcc(p.get('real_type')), [(r[0][1], O.count(r)) for r in p.kid('pool').rows]
        call = next((r[4][1] for r in p.kid('pool').rows if r[4][1]), '')
        name, (gear, hand) = ('Air observer' if t == 'AIR' else word(SPRITE, p.get('str_sprite'), 'platoon picture')), arms(sq if t != 'AIR' else [], day)
        fire = None
        if call:
            c = call.split('sup_')[1]; gun = word(CALL, c.rsplit('_', 1)[0], 'call')
            if t == 'AIR':
                fire = [gun, AIR.get(call, 0), 0]
            else:
                shells, tubes = word(ROWS, call, 'call'); fire = [gun, tubes, round(shells * p.get('level')[1]) * tubes]
        if p.get('str_sprite') == 'pl_pak40' and 'Pak' not in gear and 'Panzerschreck' in hand:
            name = 'Panzerschreck platoon'
        v = (t, name, sum(n * word(MEN, s, 'squad') for s, n in sq), gear, hand, tuple(fire or ()), re.split(',| / ', label(p, b))[0] if t == 'CTRL' else '')
        if v not in index:
            index[v] = len(types); types.append(v)
        return index[v]
    used = {r[0][1] for q, _ in b.act if O.is_group(q) for r in q.kid('slots').rows if r[0][1]}
    free, groups, riding = collections.defaultdict(collections.Counter), collections.defaultdict(list), collections.defaultdict(list)
    for q, info in b.act:
        if O.is_group(q):
            spots = []
            for r in q.kid('slots').rows:
                p = plat.get(r[0][1]); role = O.unfcc(r[1][1])
                spots.append([role] if p is None else [role, kind(p), label(p, b), unit[p.name] if unit[p.name] != info['f']['id'] else ''])
            for r in q.kid('slots').rows:                                  # observers that ride in a group now; every group that names their unit could take them instead
                p = plat.get(r[0][1])
                if p is not None and O.unfcc(p.get('real_type')) == 'CTRL' and any(x[4][1] for x in p.kid('pool').rows):
                    riding[unit[p.name]].append([kind(p), info['f']['id'], len(groups[info['f']['id']])])
            groups[info['f']['id']].append(dict(i=icon(q, 1), l=title(spots, info['f']), s=spots, p=[(q.get(k) or '')[2:] for k in ('pool', 'pool2', 'pool3', 'pool4') if q.get(k)]))
        elif q.name not in used and O.unfcc(q.get('real_type')) not in ('CAMP', 'REP'):
            free[unit[q.name]][kind(q)] += 1
    named = {i for g in groups.values() for x in g for i in x['p']} | {x[3] for g in groups.values() for y in g for x in y['s'] if len(x) > 3 and x[3]}
    side = {'ra': 'USSR', 'we': 'GER'}
    whole = {side[k]: sorted(free.get(f'{k}_{v}', {}).items()) for k, v in (('ra', 'rgk'), ('we', 'okh'))}
    return dict(t=types, f={i: [O.two(op.by[i]['name'])[0], sorted(free.get(i, {}).items()), riding.get(i, [])] for i in named}, n={i: O.two(op.by[i].get('short') or op.by[i]['name'])[0] for i in groups}, g=groups, all=whole, fits={k: list(v) for k, v in O.SLOT.items()}, h={info['f']['id']: icon(q, 0) for q, info in b.act if O.is_hq(q)})
