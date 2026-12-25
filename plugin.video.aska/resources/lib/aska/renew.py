"""Erneuert den Skin aus dem Paket, das dem Helfer beiliegt.

Kodi schaltet einen laufenden Skin für ein Update ab und packt dann alle Dateien neu aus. Auf langsamen Fernsehern
bleibt das Bild dabei lange schwarz. Hier werden nur geänderte Dateien ersetzt, danach startet Kodi neu."""
import os
import zipfile
import zlib

import xbmcvfs

from . import store

MARK = 'resources/build.txt'   # Prüfsumme des Inhalts, schreibt tools/build_repo.py


def _bundle():
    return os.path.join(store.addon_path(), 'resources', 'skin.zip')


def folder():
    return xbmcvfs.translatePath('special://home/addons/skin.aska')


def _text(path):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read().strip()
    except (OSError, ValueError):
        return ''


def pending():
    """Liegt dem Helfer ein anderer Skin bei als der installierte?"""
    if not os.path.isfile(os.path.join(folder(), 'addon.xml')) or not os.path.isfile(_bundle()):
        return False
    with zipfile.ZipFile(_bundle()) as pack:
        return pack.read(MARK).decode().strip() != _text(os.path.join(folder(), *MARK.split('/')))


def _same(path, info):
    try:
        if os.path.getsize(path) != info.file_size:
            return False
        with open(path, 'rb') as handle:
            return zlib.crc32(handle.read()) == info.CRC
    except OSError:
        return False


def run(progress=lambda percent: None):
    """Ersetzt geänderte Dateien und löscht überzählige. Die Prüfsumme kommt zuletzt: Bricht etwas ab,
    gilt der Skin weiter als alt und das nächste Mal macht den Rest. -> Zahl der geschriebenen Dateien"""
    root, written = folder(), 0
    with zipfile.ZipFile(_bundle()) as pack:
        infos = sorted(pack.infolist(), key=lambda i: (i.filename == MARK, i.filename == 'addon.xml', i.filename))
        for n, info in enumerate(infos):
            path = os.path.join(root, *info.filename.split('/'))
            if not _same(path, info):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path + '.neu', 'wb') as handle:
                    handle.write(pack.read(info))
                os.replace(path + '.neu', path)
                written += 1
            if n % 20 == 0:
                progress(int(100 * n / len(infos)))
        wanted = {i.filename for i in infos}
    for base, _, names in os.walk(root):
        for name in names:
            path = os.path.join(base, name)
            if os.path.relpath(path, root).replace(os.sep, '/') not in wanted:
                os.remove(path)
    return written
