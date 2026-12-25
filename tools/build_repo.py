"""Baut aus den Add-ons ein Kodi-Repository für GitHub Pages.
Die Version des Skins bleibt stehen: Kodi würde ihn sonst im laufenden Betrieb tauschen (schwarzes Bild).
Neue Stände bringt der Helfer mit, siehe renew.py. Erhöht wird nur die Version des Helfers.
Aufruf: build_repo.py https://NAME.github.io/aska [Zielordner]"""
import hashlib, io, os, re, shutil, sys, zipfile
import xml.etree.ElementTree as E

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
BASE = sys.argv[1].rstrip('/')
OUT = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else ROOT)
REPO, VERSION = 'repository.aska', '1.0.0'

REPO_XML = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="{REPO}" name="Aska Repository" version="{VERSION}" provider-name="Aska">
	<extension point="xbmc.addon.repository" name="Aska Repository">
		<dir>
			<info compressed="false">{BASE}/repo/addons.xml</info>
			<checksum>{BASE}/repo/addons.xml.md5</checksum>
			<datadir zip="true">{BASE}/repo/</datadir>
		</dir>
	</extension>
	<extension point="xbmc.addon.metadata">
		<platform>all</platform>
		<license>GPL-2.0-or-later</license>
		<summary lang="de_DE">Installiert den Aska-Skin und hält ihn aktuell</summary>
		<summary lang="en_GB">Installs the Aska skin and keeps it up to date</summary>
		<assets><icon>resources/icon.png</icon></assets>
	</extension>
</addon>
'''


def pack(target, name, files):
    """Feste Zeitstempel: gleicher Inhalt ergibt dieselbe Datei."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        for path, data in sorted(files.items()):
            info = zipfile.ZipInfo(f'{name}/{path}', (2026, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, data)


def skin_files():
    """Der Skin samt Prüfsumme seines Inhalts, daran erkennt der Helfer einen veralteten Skin."""
    files = read(os.path.join(ROOT, 'skin.aska'))
    total = hashlib.md5()
    for path, data in sorted(files.items()): total.update(path.encode() + b'\0' + hashlib.md5(data).digest())
    return dict(files, **{'resources/build.txt': total.hexdigest().encode()})


def bundle(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        for path, data in sorted(files.items()):
            info = zipfile.ZipInfo(path, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return buffer.getvalue()


def read(folder):
    out = {}
    for base, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d != '__pycache__']
        for n in names:
            p = os.path.join(base, n)
            with open(p, 'rb') as fh: out[os.path.relpath(p, folder).replace(os.sep, '/')] = fh.read()
    return out


os.makedirs(OUT, exist_ok=True)
shutil.rmtree(os.path.join(OUT, 'repo'), ignore_errors=True)
icon = read(os.path.join(ROOT, 'skin.aska', 'resources'))['icon.png']
parts = []
for addon in ('plugin.video.aska', 'skin.aska', REPO):
    files = {'addon.xml': REPO_XML.encode(), 'resources/icon.png': icon} if addon == REPO else skin_files() if addon == 'skin.aska' else read(os.path.join(ROOT, addon))
    if addon == 'plugin.video.aska': files['resources/skin.zip'] = bundle(skin_files())
    text = files['addon.xml'].decode()
    version = E.fromstring(files['addon.xml']).get('version')
    pack(os.path.join(OUT, 'repo', addon, f'{addon}-{version}.zip'), addon, files)
    os.makedirs(os.path.join(OUT, 'repo', addon, 'resources'))
    with open(os.path.join(OUT, 'repo', addon, 'resources', 'icon.png'), 'wb') as fh: fh.write(icon)
    parts.append(re.sub(r'^<\?xml[^>]*\?>\s*', '', text).strip())
xml = '<?xml version="1.0" encoding="UTF-8"?>\n<addons>\n' + '\n'.join(parts) + '\n</addons>\n'
E.fromstring(xml)
with open(os.path.join(OUT, 'repo', 'addons.xml'), 'w', encoding='utf-8') as fh: fh.write(xml)
with open(os.path.join(OUT, 'repo', 'addons.xml.md5'), 'w') as fh: fh.write(hashlib.md5(xml.encode()).hexdigest())
# Der Helfer liegt auch einzeln bereit, damit man ihn ohne Warten auf Kodis Update-Prüfung erneuern kann. Er bringt den Skin mit.
links = [(REPO, f'{REPO}-{VERSION}.zip')] + [(a, f'{a}-{E.fromstring(x).get("version")}.zip') for a, x in zip(('plugin.video.aska',), parts)]
for old in os.listdir(OUT):
    if re.fullmatch(r'(plugin\.video|skin)\.aska-[\d.]+\.zip', old): os.remove(os.path.join(OUT, old))
for addon, name in links: shutil.copy(os.path.join(OUT, 'repo', addon, name), os.path.join(OUT, name))
rows = '\n'.join(f'<p><a href="{name}">{name}</a></p>' for _, name in links)
# Kodi liest diese Seite wie einen Ordner: der Linktext muss dem Dateinamen entsprechen
with open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8') as fh:
    fh.write(f'<!DOCTYPE html>\n<html lang="de">\n<head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Aska für Kodi</title></head>\n'
             f'<body>\n<h1>Aska für Kodi</h1>\n{rows}\n</body>\n</html>\n')
open(os.path.join(OUT, '.nojekyll'), 'w').close()
print('fertig:', BASE)
