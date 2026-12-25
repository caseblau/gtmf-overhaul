#!/bin/sh
# Hands the tool to the shared kit, and refuses when somebody changed the kit's copy since it was last taken in.
# Usage, from the repository root:  tools/opkit/to_kit.sh <commit that holds the kit's present files>
set -e
KIT=/mnt/project-files/operation-kit/tool
BASE=${1:?name the commit that holds the present files of the kit}
for f in opkit.py README.md; do
  git show $BASE:tools/opkit/$f | cmp -s - $KIT/$f || { echo "STOP: $KIT/$f differs from $BASE. Take that change in first."; exit 1; }
done
cp tools/opkit/opkit.py tools/opkit/README.md $KIT/
echo handed over
