#!/bin/bash
# Build Pitot.app and Pitot.dmg on this Mac. One command, from the Pitot folder:
#
#     ./desktop/build_mac.sh
#
# Needs Homebrew's Python 3.12 (brew install python@3.12). Takes about 5 minutes
# the first time. The results are in desktop/dist/: Pitot.app and Pitot.dmg.
set -euo pipefail
cd "$(dirname "$0")"

PY="$(brew --prefix 2>/dev/null || echo /opt/homebrew)/bin/python3.12"
[ -x "$PY" ] || PY="$(command -v python3.12 || true)"
if [ -z "$PY" ] || [ ! -x "$PY" ]; then
  echo "Python 3.12 not found. Install it with:  brew install python@3.12"; exit 1
fi

echo "1/5  Getting the build tools ready (a separate environment, your app setup isn't touched)"
[ -d .build-venv ] || "$PY" -m venv .build-venv
.build-venv/bin/pip install --quiet --upgrade pip
.build-venv/bin/pip install --quiet -r ../requirements.txt pgserver pywebview pyinstaller

echo "2/5  Packaging Pitot (a few minutes)"
rm -rf build dist
.build-venv/bin/pyinstaller --noconfirm --clean --log-level WARN pitot.spec

echo "3/5  Signing it for this Mac (ad hoc, no Apple account needed)"
codesign --force --deep --sign - dist/Pitot.app

echo "4/5  Checking it starts"
PITOT_HOME="$(mktemp -d /tmp/pitotcheck.XXXX)" PITOT_BROWSER=1 PITOT_NO_OPEN=1 PITOT_PORT=8765 \
  dist/Pitot.app/Contents/MacOS/Pitot >/dev/null 2>&1 &
CHECK=$!
ok=""
for _ in $(seq 1 60); do
  if curl -fs http://127.0.0.1:8765/healthz >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
kill "$CHECK" 2>/dev/null || true
wait "$CHECK" 2>/dev/null || true
if [ -z "$ok" ]; then echo "The app didn't start. Look at the log in /tmp/pitotcheck.*/pitot.log"; exit 1; fi

echo "5/5  Making the installer"
rm -rf dist/dmg && mkdir dist/dmg
cp -R dist/Pitot.app dist/dmg/
ln -s /Applications dist/dmg/Applications
hdiutil create -quiet -volname "Pitot" -srcfolder dist/dmg -ov -format UDZO dist/Pitot.dmg
rm -rf dist/dmg

echo
echo "Done:"
echo "  $(pwd)/dist/Pitot.app   double-click to try it"
echo "  $(pwd)/dist/Pitot.dmg   send this to someone ($(du -h dist/Pitot.dmg | cut -f1))"
open dist
