#!/bin/sh
# Hands the tool to the shared kit, and refuses when somebody changed the kit's copy since the last hand-over.
# Run from the repository root, before committing: the last commit must be what the kit holds.
set -e
KIT=/mnt/project-files/operation-kit/tool
for f in opkit.py README.md; do
  git show HEAD:tools/opkit/$f | cmp -s - $KIT/$f || { echo "STOP: $KIT/$f was changed by somebody else. Take their change in first (diff it against HEAD)."; exit 1; }
done
cp tools/opkit/opkit.py tools/opkit/README.md $KIT/
echo handed over
