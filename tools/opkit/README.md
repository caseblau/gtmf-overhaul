# opkit: an operation from one file

Turns one text file, `operation.json`, into the two operation packs the game loads (`<id>_GER.campack2`, `<id>_RUS.campack2`, one for each side the player can choose). It needs Python 3; the preview also needs Pillow. It never writes into the game folder.

```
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

All positions are metres from the south-west corner of the map, `[x east, y north]`. A name is `["English", "Russian"]` or one text for both. Letters the game cannot show lose their marks.

| Field | Meaning |
|---|---|
| `id` | file name without the side, for example `08_08_Studzianki` |
| `chapter` | campaign folder under `camps` |
| `packs` | folder of finished packs, relative to this file |
| `base` | pack that supplies the frame and the two headquarters reserves |
| `map.polygon` | terrain pack path |
| `map.squares` | `[columns, rows]` of 1024 m squares, both even |
| `map.first_cell` | first terrain cell, normally `[1, 1]` |
| `map.nodes_inner` | places in an inner square: 2 as in the game, or 4 (not tried in the game) |
| `map.lines` | `road`, `rail`, `river`, `woods` (lists of lines or outlines), `crossing` (points); or the name of a JSON file with them |
| `start`, `turns`, `hours_per_turn` | `"1944-08-08 10:00"`, number of turns, 4 |
| `weather` | `clear`, `cloudy`, `rain` or `fog`; or a list of turns + 1 values |
| `front` | front line on the first turn |
| `front_by_turn` | optional `{"5": [[x, y], ...]}`, for the briefing sketches only |
| `german_ground` | outline of the German-held area on the first turn |
| `air` | turns on which air support arrives, `{"GER": [2, 5], "USSR": [3]}` |
| `places` | `name`, `at`, `kind` (`village`, `hamlet`, `height`), `value` (key point worth), `main` |
| `formations` | see below |
| `orders` | `{"3": [["attack", "formation id", x, y]]}`; `attack` or `move`. Drawn on the sketches and followed by the computer |
| `text` | `title`, `chapter`, `forces`, `background` and `briefings` (`{"1": {"GER": ["...", "..."]}}`); turns without a text get one made from the orders |
| `max_shift` | how far in metres a unit may stand from its position before it is reported, 700 |

The end-of-turn text says "Historically" followed by the orders, so orders should be what the units really did.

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
| `support` | up to two formations (three without a parent) whose platoons may join its battle groups |
| `strength` | four values from 0 to 1 that replace the template's |
| `vehicles` | `{"rn_rkka_t34_42": 24}`, total with command vehicles |
| `swap` | `{"old squad": "new squad"}` |
| `keep`, `drop` | patterns for the template's platoon names |
| `empty` | `true` for a higher formation that is only a name in the tree |

`evidence` is for people, the game does not see it: R recorded point, V recorded village or sector, E estimate.

## Rules the tool checks

* One unit on a place. Two can crash the game.
* A formation with battle groups needs its headquarters on the map.
* Units that arrive later appear on an edge square of their own side.
* Every platoon in a battle group exists, and is in one battle group only.
* Headquarters stand behind the front: regiment about 2 km, division 3.5 km, artillery 4 km (a note, not an error).
* Key points lie at least 1500 m apart (a note).

Positions are taken as given and moved only to the nearest free place. Battles start where battle groups of both sides are neighbours, so the note "battle groups on 10 of 57 front places" means few battles.

No pack made with this tool has been played yet. Try the first one in the game before making more.
