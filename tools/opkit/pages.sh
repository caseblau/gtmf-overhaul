#!/bin/bash
# Builds both map pages from the battle files as they are now (about 2 minutes): bash pages.sh
# -> operation-kit/battle-maps/index.html ("Battle maps") and game-build/oob-nodes/magnuszew-units.html (unit map).
# On the web update index.html alone; the map tiles beside it stay. Nothing on the pages is typed by hand.
P=/mnt/project-files; K=$P/operation-kit; T=$(mktemp -d); cd $T
(python3 -B $P/game-build/oob-nodes/build_page.py > units.log 2>&1 || echo "UNIT MAP FAILED" >> units.log) &
python3 -B $K/tool/opkit.py view $K/08_08_Studzianki/operation.json $K/08_12_Studzianki/operation.json $K/08_19_Moniochy/operation.json $K/08_21_Glowaczow/operation.json $K/01_14_Lezenice/operation.json --background $P/operational-map/tiles -o $T/index.html || exit 1
wait; grep "FAILED\|Error\|^note\|stops\| KB$" units.log; grep -q FAILED units.log && { tail -5 units.log; exit 1; }
cp $T/index.html $K/battle-maps/index.html; rm -rf $T
