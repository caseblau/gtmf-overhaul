# Cells against the game's own
- game_relief.py (with lattice.py): takes the 3 m humps of older cells off, adds half-metre grain and furrows by kind of ground. Before roads, trenches, pads.
- grass_gaps.py (with road_clear.py): thins low plants in August cells to the game's kind of pattern.
- shape_far.py, mesh_rule.py: vars_map, which points of the ground stay in the coarse mesh far off. After all heights.
- rd.py, hov.py, hov3.py, room.py: checks (independent reader, things in the air, rooms and windows). Paths at the top are those of the study machine.

They import pha6.py and atf1.py from tools/ (put both beside them or on the path). lines_air.npz (traced small streams) is not in the repository.
