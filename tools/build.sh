#!/bin/bash
# Baut die installierbaren ZIP-Dateien nach dist/
set -e
cd "$(dirname "$0")/.."
python3 tools/make_xml.py >/dev/null
python3 tests/test_titles.py 2>&1 | tail -1
rm -rf dist && mkdir dist
find . -name __pycache__ -prune -exec rm -r {} +
for a in plugin.video.aska skin.aska; do
  v=$(python3 -c "import xml.etree.ElementTree as e;print(e.parse('$a/addon.xml').getroot().get('version'))")
  zip -qr "dist/$a-$v.zip" "$a" && ls -la "dist/$a-$v.zip"
done
