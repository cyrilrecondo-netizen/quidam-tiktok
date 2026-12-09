#!/usr/bin/env bash
# Un passage complet : état -> articles -> sport -> récap -> sauvegarde de l'état.
set -u
git fetch -q origin main && git reset -q --hard origin/main
rm -rf state && mkdir -p state
git fetch -q origin state:refs/remotes/origin/state 2>/dev/null && git show origin/state:state/published.json > state/published.json 2>/dev/null || rm -f state/published.json
python -m quidam_tiktok.main || true
python -m quidam_tiktok.main --sport || true
python -m quidam_tiktok.main --recap-if-due || true
[ -f state/published.json ] || exit 0
cp state/published.json /tmp/published.json
cur=$(git rev-parse --abbrev-ref HEAD)
git checkout -q --orphan state-tmp
git rm -rfq --cached . >/dev/null
mkdir -p state && cp /tmp/published.json state/published.json
git add -f state/published.json
git commit -qm "État $(date -u +%F_%H%M)"
git push -qf origin state-tmp:state
git checkout -qf "$cur" 2>/dev/null || git checkout -qf main
git branch -D state-tmp -q
rm -rf out build
