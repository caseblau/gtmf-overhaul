# opkit: an operation from one file

Turns one text file, `operation.json`, into the two operation packs the game loads (`<id>_GER.campack2`, `<id>_RUS.campack2`, one for each side the player can choose). It needs Python 3; the preview also needs Pillow. It never writes into the game folder.

```
python3 opkit.py new       <folder> --id 08_08_Name --sw LAT,LON --squares 14,14 --start "1944-08-08 10:00" --turns 21 --packs ../packs --base <pack>
python3 opkit.py lines     <operation.json> road=FILE[:LAYER[:FIELD=VALUE,VALUE]] river=... rail=... woods=...
python3 opkit.py fronts    <operation.json> gains.json [lines.csv ...]   the front of every turn, written to fronts.json
python3 opkit.py view      <operation.json> [more ...] [-o map.html]    a map page: zoom, step through the turns, click a unit
                    with --background <folder>: the operational map behind the units (tiles from operational-map/map_tiles.py, published beside the page as map/<date>/)
python3 opkit.py sheet     <operation.json>              every unit: place, evidence, recorded size, what it has in the game
python3 opkit.py templates <packs folder> [text]        formations that can be cloned
python3 opkit.py check     <operation.json | x.campack2> rules of the engine and of placement
python3 opkit.py preview   <operation.json> [-o map.png] [--turn N]
python3 opkit.py build     <operation.json> [-o folder]  both packs, checked; nothing is written on an error
python3 opkit.py selftest  <packs folder>                read and write finished packs, compare the bytes
```

`example/operation.json` is a small invented battle that uses most fields. Copy it and change it.

## What must exist first

* **Finished packs to clone from.** The folder named in `packs` holds `.campack2` files of finished operations. Units are cloned from their formations, so every squad and vehicle is one the game already knows. The packs are not in this repository.
* **The terrain.** `map.polygon` is the game path of a terrain pack made separately. The operation can be built and previewed without it, but not played.

## operation.json

A position is `[x east, y north]` in metres from the south-west corner of the map, or `{"lat": 51.68, "lon": 21.31}` if `map.sw` is given. A name is `["English", "Russian"]` or one text for both. Letters the game cannot show lose their marks.

| Field | Meaning |
|---|---|
| `id` | file name without the side, for example `08_08_Studzianki` |
| `chapter` | campaign folder under `camps` |
| `packs` | folder of finished packs, relative to this file |
| `base` | pack that supplies the frame and the two headquarters reserves |
| `map.polygon` | the terrain: a name (`Magn`), a full pack path, or a list with the wanted terrain first and fallbacks after it (`["Magn_b", "Magn"]`). With `"terrains": ["Magn", "Magn_w"]` in `campaigns.json`, the list of terrains that are built, each battle takes the first of its list that is built, and `check` notes when that is a fallback |
| `map.sw` | `[lat, lon]` of the south-west corner; `map.lat_mid` if the terrain uses another middle latitude |
| `map.squares` | `[columns, rows]` of 1024 m squares, both even |
| `map.first_cell` | first terrain cell, normally `[1, 1]` |
| `map.nodes_inner` | `"auto"` (default): two places in an inner square, four only where they are needed: with two, a unit would stand more than `max_shift` (700 m) from its position at the start, or find no free place within one square on a later turn. `check` lists the squares and the turn. Or 2 or 4 for all. Edge squares always have four |
| `map.four_places` | more squares with four places, `[[column, row]]` counted from 0 at the top left, as on the preview |
| `map.lines` | `road`, `rail`, `river`, `woods` (lists of lines or outlines), `crossing` (points); or the name of a JSON file with them, which `lines` writes. A river without a crossing cannot be passed |
| `start`, `turns`, `hours_per_turn` | `"1944-08-08 10:00"`, number of turns, 4 |
| `weather` | `clear`, `cloudy`, `rain` or `fog`; or a list of turns + 1 values |
| `front` | front line on the first turn. It is data for the checks (which side a place is on, how far back a headquarters stands) and is not drawn. `"draw_front": true` draws it on the briefing sketches and the map page |
| `front_by_turn` | optional `{"5": [[x, y], ...]}`, for the briefing sketches and the map page |
| `german_ground` | outline of the German-held area on the first turn |
| `air` | turns on which air support arrives, `{"GER": [2, 5], "USSR": [3]}` |
| `defences` | trenches and works to compare with the units: `name`, `side`, `date`, `line`. Shown on the preview, not put in the game. An error if not recorded within three days of the start |
| `places` | `name`, `at`, `kind` (`village`, `hamlet`, `height`), `value` (key point worth: 2, 4 or 8 as in the game, nothing else; key points closer than 1,000 m are noted), `main` |
| `formations` | see below |
| `orders` | `{"3": [["attack", "formation id", x, y]]}`; `attack`, `recon`, `move` or `retreat`. An order sets the stance of that formation with its target, and it stays until the next order: `attack` and `recon` are both attacking stances (`recon` does not keep a unit out of battle), `move` marches, `retreat` falls back. The tool puts a formation on defence on the first turn it has no order, so an attack over three turns needs an order on each. Formations without orders hold. No attack stance is written, so the computer attacks only where an order says so |
| `boundaries` | optional `[{"name": "bnd_4rc_29rc", "side": "USSR", "between": ["ra_4grc", "ra_29grc"], "line": [[x, y], ...]}]`. Drawn on the sketch as a thin black line, and written into the pack as the game does it: one marker and a row for every platoon of the named formations, which the computer then never leaves (it does not choose a target beyond the line). The game knows only ONE STRAIGHT line across the whole map per boundary, and a drawn boundary is usually bent. So for each formation of `between` the tool picks, among the pieces of the drawn line and its chord, the straight line nearest to the drawn one that leaves every group and every order target of that formation (and all under it) on its own side; a formation for which there is none is not held, and the check says so. A boundary therefore never stops an order of the plan. `"keeps": [ids]` instead of `between` binds one side only; several boundaries naming the same formation give it a sector; `"drawn_only": true` draws without binding |
| `sketch` | optional. `"turns": [1, 4, 9]` names the turns with a new sketch (default: turn 1 and every turn on which two formations get a new target, or one after three turns); `"both_plans": true` draws the other side's orders too, as the game's own sketches do (default: only where its divisions stood at the start); `"ways_out": [{"name": ["to Warka", "на Варку"], "at": [x, y]}]` draws a black arrow at the map edge. Sketches drawn by hand replace all of this for a side: `"file": "sketches.json"`, or the file `drawn-briefings/<battle folder>/sketches.json` two folders above the operation when it says `"ready": true`. Form: `{"ready": true, "GER": {"1": [items], "4": [items]}, "USSR": {...}}`, only the turns with a new sketch, turn 1 always; items in map metres, y from the south edge: `{"line": [[x, y], ...], "col": "ff0000", "w": 1, "dash": false, "head": false}`, `{"area": [[x, y], ...], "col": "0000ff"}`, `{"text": [x, y], "en": "...", "ru": "...", "size": 1.0, "col": "292929"}` (x, y = middle of the name). Sizes on the screen: `"text_scale"` and `"line_scale"` at the top of that file (0.6 and 1.4 if not given) or in `sketch` of the operation file; automatic sketches keep 0.4 and 1.0 |
| `text` | `title`, `chapter`, `forces`, `background` (opening text per side), `briefings` (`{"1": {"GER": ["...", "..."]}}`), `closing` (`{"GER": [...], "USSR": [...]}`: what happened after the last turn), `unit_story` (the short story of one historical unit). A turn without a text stays empty, as in the game. Nothing is made from the orders, and a date and hour at the start of a text is taken off, because the game prints its own line. The 11 languages without a translation get the English text |
| `max_shift` | how far in metres a unit may stand from its position before it is reported, 700 |

The end-of-turn text says "Historically" followed by the orders, so orders should be what the units really did.

### The front of every turn

`fronts` starts from `german_ground` and moves the front with what happened, in order of time. It writes `fronts.json` beside the operation file. If that file is there, the sketches and the map page use it and `front_by_turn` is ignored. Run it again after changing a source.

* `gains.json`: `[{"time": "1944-08-08 23:30", "side": "GER", "at": [10544, 6734], "radius": 550, "name": "Michalow", "source": "corps report"}]`. The side takes the ground within `radius` metres and the way there from its own ground. Pockets a few hundred metres wide between two gains are closed. A place in the file that the other side took earlier, or that this side takes only later, is not swept along with a gain nearby. Record every place that changes hands, both ways. Use the clock of `start`.
* A CSV with the columns `date, part, order, lat_wgs84, lon_wgs84, source`: pieces of front line read from maps. Each moves the front within 700 m of it. A date without an hour counts as 20:00.

On later turns the map page shows units at the goals of their orders, kept on their own side of the front. That is worked out, not recorded.

### A formation

| Field | Meaning |
|---|---|
| `id`, `side`, `name`, `short` | own id, `GER` or `USSR`, name, short label for the sketches |
| `from` | `"<pack>:<formation>"` as `templates` lists it |
| `parent` | id of the higher formation |
| `level` | `regiment` (default), `division` or `artillery`: how far back its headquarters should be |
| `arm` | `"tank"` for the tank symbol |
| `hq`, `turn` | headquarters position, turn of arrival (1 = there from the start) |
| `groups` | battle groups: `at`, `turn`, `name`, `evidence` |
| `supports` | on a support unit (artillery, anti-tank, mortars, rockets, Flak, engineers): the formations it supports, `["ra_100grr", "ra_35grd"]`. A division stands for all its regiments. The unit stays whole and every battle group of those formations may call on it |
| `support` | the same from the other end: units this formation may call on. Also on a single entry of `groups`, for that battle group only |
| `attach` | on an entry of `groups`: support units that send one platoon into this battle group, `["ra_550atr"]`; name a unit twice for two platoons |
| `size` | what the records say, for example `"1046 men, 7 Aug"`; for the unit list |
| `stand_in` | what is wrong with the template, if it only comes close |
| `hq_evidence` | as `evidence` |
| `strength` | four values from 0 to 1 that replace the template's |
| `vehicles` | `{"rn_rkka_t34_42": 24}`, total with command vehicles. Works for guns, mortars and machine guns too, for example `{"rkka_maxim": 14}` |
| `swap` | `{"old squad": "new squad"}` |
| `keep`, `drop` | patterns for the template's platoon names |
| `empty` | `true` for a higher formation that is only a name in the tree |

`evidence` is for people, the game does not see it: R recorded point, V recorded village or sector, E estimate.

## Rules the tool checks

Two rules on the finished pack, with what the game's own 53 operations do (`game-study/battle-groups/`). They stop the build (`UNIT_RULES_STOP = True` at the top of opkit.py; `False` reports them as notes). Whether a unit holds what its name says is checked by `unitcheck.py` beside the tool (kind of weapon, 2 to 3 batteries a group, strength against the record, groups too big, guns only in reserve); its lines are for reading, not a stop:

* **A battle group is one company:** its own commander, its own platoons, then attached heavy weapons and observers. Error: a group without a commander; a group led by a company commander that holds line platoons (kinds UNI, STR) of another line company of the same unit. Troops of the battalion or regiment itself (submachine gunners, engineers) and platoons of another unit count as attached. Note: an attached platoon listed before the company's own. The game: 7.8 % of 1,478 company groups hold a line platoon of another company, 1.5 % two or more; 2 % of 2,119 groups have no commander; own platoons stand first in 90 %; a company group has 2 own line platoons in 64 % and 3 in 29 %.
* **Motorised platoons have vehicles:** the game keeps them in the reserve of the formation (rows of its `pool`: lorries, cars, carriers), not in the platoon. Error: a formation with wheeled platoons (mobility WHEL: infantry, commanders, observers, guns) whose reserve holds no vehicle. Note: fewer than 0.9 vehicles a wheeled platoon. The game: 83 % of 8,281 wheeled platoons find vehicles in their reserve, median 1.6 a platoon, lower quarter 0.9.

* One unit on a place. Two can crash the game.
* A formation with battle groups needs its headquarters on the map.
* Units that arrive later appear on an edge square of their own side.
* Every platoon in a battle group exists, and is in one battle group only.
* A headquarters in front of all its battle groups is an error; in front of some of them a note. So is one nearer the front than usual: regiment about 2 km, division 3.5 km, artillery 4 km.
* Battle groups of two formations should not be mixed.
* Every position has its evidence, every formation a size, every turn a briefing (notes).
* A battle group may call on four formations: its own, its parent and two more (three if the parent is only a name). One support unit may serve any number of battle groups, also of several divisions. A formation with more support has it shared out over its battle groups. A support unit that nobody may call on is a note.
* In the game a selected battle group rings every unit whose formation it names and every battle group that shares a name with it (read from the game's program, not seen in play). `parent` only sorts the unit list and decides replacements. So the division is kept among the four names of every battle group, and `check` on a pack notes a formation whose battle groups share no name.
* Support units fight as much as the others. Anti-tank, self-propelled, Flak and engineer units get battle groups of their own (`groups`; one for each company with a command platoon, the tool makes them if the template has none), or send platoons into others (`attach`). Artillery, mortar and rocket units that consist of observers fight through them: the tool puts at least one observer into a battle group that may call on the unit. A unit with no platoon in any battle group is a note.
* Key points lie at least 1500 m apart (a note). The points of a key place go to the nearest place on the side that holds it at the start, and two key places never share one. In the game's own operations points run from 1 to 9, both sides hold some, and several lie 4 to 8 squares behind the front.
* Battle groups of one unit stand together: each within 1700 m of the nearest other group of its regiment (places in neighbouring squares still count as together), 800 m for a formation with `"level": "battalion"`. A group further off is a note, unless it arrives later or has `"apart": "the recorded reason"`.
* Ground: `opkit.py ground ground.json water=FILE[:LAYER[:FIELD=VALUE,VALUE]] marsh=... woods=... building=...` writes ponds and rivers, marsh, thick woods and buildings in the map's metres. Put the file beside the operation, one folder up (for all battles of a map), or name it in `map.ground`. Then no unit is placed in a pond or river, and `check` notes: a position given in water, units and armour in marsh (not from December to February, when it carries), a unit on a building, armour or gun battle groups more than 100 m inside thick woods. Each note gives the evidence letter, so a recorded position can stay.
* Trenches: `opkit.py trenches trenches.json FILE.gpkg:LAYER ...` collects trench lines with their side and date of record, in the map's metres. It reads the fields `side` (German or Soviet), `recorded` (a date such as `18 August 1944`, `late August 1944 (22 or 29)`, `mid December 1944` or `1944-08-18`; of two days the earlier), `kind` and `certainty`, and leaves out communication trenches, ditches, unread symbols, low certainty and lines without a side. For a layer without these fields write `GER@1944-08-18=FILE.gpkg:LAYER`. Put the file beside the operation, one folder up, or name it in `map.trenches`. Each battle uses only the trenches that fit its date: recorded up to 60 days before the start as evidence, up to 5 days after it as a hint only (`map.trench_days`, `[60, 5]`). `check` then notes: a battle group more than 150 m in front of the foremost trench of its own side within 600 m, a battle group standing in a trench of the other side, and a kilometre or more of trench lying over 200 m inside ground the other side holds on the first turn. The last two are not given for trenches recorded after the start, which may have changed hands. Trenches are traced incompletely, so these are notes to look at, never errors. `defences` in the operation file are checked the same way.
* An attack aimed at a square with no enemy in it, while one stands in the next square, is a note: such a fight starts alone. It is checked for turn 1 only, when every place is known.

* The computer's formations attack only on the turns they have an attack order, defend from the turn after, and hold otherwise.
* Observer teams of a unit of a corps, army or attached unit are platoons named `<holder>_fo_<unit>_<no>` inside the formation of the division or corps they serve, with the unit's own name in their text, as in the game's own operations. In a finished pack it is a note when the holder has no headquarters on the map, or when a battle group of the holder or its regiments does not name the holder.
* In a finished pack: units on one place, units cut off from the map, arrivals or aircraft after the last turn, empty battle groups, orders that reach no unit, unknown squads and the player's formations with platoons under the computer are errors. Lone battle groups at the first contacts, many arrivals on the last three turns, aircraft all on one turn, formations with the same name, attacks on own ground or on the outer ring and turns without an end mark are notes.

Positions are taken as given and moved only to the nearest free place. Battles start where battle groups of both sides are neighbours. The build says how many are at the start and how many are within one move.

No pack made with this tool has been played in the game yet.

## Campaigns
`campaigns.json` in the folder that holds the operation folders groups battles into campaigns. Every campaign needs a `chapter` of its own in its operation files: the game lists one campaign per folder under `camps`.

```json
{"campaigns": [{"id": "studzianki", "operations": ["08_08_Studzianki", "08_12_Studzianki"], "title": ["English", "Russian"],
  "introduction": {"USSR": ["", ""], "GER": ["", ""]},
  "between_battles": [{"after": "08_08_Studzianki", "before": "08_12_Studzianki", "text": ["", ""]}],
  "historical_outcome": ["", ""]}],
 "picture": "1943_07_mius.tga", "squads": "squad_men.csv"}
```

- `texts` may name a file that holds the `campaigns` list instead.
- `opkit.py campaigns campaigns.json [-o camps]` builds every battle into `camps/<chapter>/` with the campaign picture `<chapter>.tga`. It stops when two campaigns share a folder or battles are out of order.
- `picture` is the picture of a campaign of the game (map of Europe with a red spot, 160 x 100); the spot is moved to the battle.
- The introduction is the first page of the first battle, in place of that battle's `background`. The text between battles goes in front of the later battle's background. The outcome is the "historical background" of the last battle.
- `build` uses the same file, so single builds have the same texts.
- `campaigns` also writes `files.tsv` beside the campaign folders: every file with its campaign, battle, the terrain it needs, size, checksum and the place it goes to in the game. `game_folder` in `campaigns.json` is the game's campaign folder (for example `data\\common\\mfo_overhaul\\shared\\camps`). The tool never copies anything into the game.
- `squads` lists the squads the mod has (first column). A pack with an unknown squad is not written. `check x.campack2 --squads FILE` does the same for a finished pack.

## Orders, sketches and texts as the game does them
From the study `game-study/orders-briefings/STUDY.md` (24 December 2026):

* The game leads its computer either by stances alone (small operations) or by script orders over a HOLD stance (its large one). The tool writes the second: HOLD for everybody on turn 1, script orders, DEF on the first turn after a formation's orders end.
* A sketch draws the plan of the player's side: division areas as dashed ovals with their names, corps names, a small sign for each own regiment, for every attack a start arc and an arrow to the objective, dashed arrows for the other orders, a flag on an objective that is a named place, heights, boundaries. Names are sized by rank (corps 1.43, division 1.0, regiment 0.71, battalion and places 0.57). Only formations with a task are named.
* A new sketch comes only when the plan changes; orders of the turns in between are drawn on the sketch before.
* The text list of each side has the opening, one entry per turn and the closing text.

## Learned from the game's own ten operations
- 30 July: nearly every battle group names four formations. Howitzer regiments never have a battle group of their own, their observers ride in the battle groups of up to six others. Anti-tank, assault gun and tank destroyer units have one to three battle groups of their own, and send single platoons into infantry battle groups.
- Places in an inner square: two everywhere in six packs (17 July with other rules, 30 July, 30 October), three or four in the other four (17 July, 28 August).
- Units come in from the outer ring of squares, and no way leads back out: an inner node does not list its links to the ring. Packs are written that way.
- No attack of the game aims at the outer ring, and no key point lies there. `check` notes ours.
- The game's own packs do have platoons without their formation's AI name and own platoons under the computer, so these are notes, not errors.
- The game has texts in 13 languages; packs made here have English and Russian.

## The two map pages
`bash tool/pages.sh` builds the battle maps page (`view`) and the unit map page (game-build/oob-nodes/build_page.py) from the battle files, about 75 seconds.
- `bgroups.py` reads the spots of every battle group from the built operation: role, platoon, men, weapons, vehicles, empty spots, and what the group can still draw on (observers with their guns and shells, spare platoons, aircraft). `bgroups.html` draws it on both pages. A squad, weapon, vehicle or call without a plain word stops the build: add the word in `bgroups.py`.
- Nodes come from the operation's graph. `on_nodes` puts every unit on a free node on each turn, for the page only.

## Victory goals of each side (`goals`, optional)

Without the key both sides are scored by the general weights of the base pack. With it a side gets goals of its own, the game's newer count (ten of its 78 packs use it):

```
"goals": {"GER":  {"pt_end": [1, 0.6, 1, 1.5], "user_str": [1, 0.4, 1, 1], "pt_hold": [1, 0.5, 0, 1]},
          "USSR": {"pt_end": [1, 0.4, 1, 1.5], "pt_capt": [1, 0.1, 0, 1]}}
```

Each goal is `[value for full points (0 or 1), edge of the range (no points; a primary goal fails beyond it), 1 primary or 0 secondary, points]`. What can be measured: `user_str` own strength, `alied_str`, `enemy_str`, `pt_end` key points at the end, `pt_hold` held, `pt_capt` captured, `user_reserve`, `user_bgs2reserve`. At least one goal of a side is primary. Give the attacker key points at the end and capture, the defender holding, and set the edges from the historical result. Not seen in the game.

## Planned artillery fire and bombing (`fire`, optional)

`"fire": {"3": [["arty", "USSR", x, y], ["bomb", "GER", x, y]]}`: on that turn the side fires on or bombs the square of that point. Written as the game does (read in Kolomak, Semenovka, Andreevka: at most 18 fires and 5 bombings a battle), the same in both packs. Only recorded fire, with hour and place.

## Kind of a battle group

The build sets the field `bg` of every battle group from what it holds and its sign, as the game's updated operations do: tanks `TNK` (German) or `TANK` (Soviet), guns `SUP`, assault guns `SUPM`, scouts `SCT`, infantry and engineers `UNI`. It is never kept from the template.

## Kinds of line and of link (read in the game's program, 25 December 2026)

A link between two places is 1 road, 2 highway (the fastest), 3 hard ground (march takes twice as long, supply four times as much) or 4 closed. Keys of the lines file:

| key | what it does |
|---|---|
| `road` | a road link |
| `highway` | a highway link |
| `river` | hard ground to cross, except at a `crossing` |
| `big_river` | closed, except at a `crossing` |
| `soft` | areas of wet ground: hard without a road, unless frozen |
| `rail` | drawn only; a railway is no road for the game |
| `hamlet`, `height` | a mark on the nearest place, without a name on the map |

Give as roads only the highways and one through road between neighbouring villages, never field tracks: the game's own operations have 0.17 to 1.38 km of road per square km, middle 0.86. `operation-kit/checks/links_against_game.py <name>=<pack path without _GER/_RUS.campack2>` compares roads, hard and closed links, marks and supply ways with 52 of the game's operations.
