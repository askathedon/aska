"""Quelle wählen und Wiedergabe starten."""
import json
import time

import xbmc
import xbmcgui

from . import loader, store
from . import titles as T
from . import ui


def _start(entry, path, source, episode=None, queue=None, resume=0, folder=False):
    info = {'key': entry['key'], 'path': path, 'dir': folder, 'source': source, 'episode': episode,
            'queue': queue or [], 'resume': resume, 'at': time.time()}
    loader.home().setProperty('aska.play', json.dumps(info))
    # 'noresume': Aska springt selbst an die gemerkte Stelle, sonst fragt Kodi zusätzlich nach
    xbmc.executebuiltin('PlayMedia("%s",noresume)' % path.replace('"', '%22'))
    return True


def choose_source(entry, preferred=''):
    """Bei nur einer Quelle ohne Nachfrage. -> Quelle oder None"""
    sources = entry['src']
    if preferred:
        for source in sources:
            if source['name'] == preferred:
                return source
    if len(sources) == 1:
        return sources[0]
    rows = [(s['name'], ' · '.join(x for x in (s['quality'], s['lang']) if x)) for s in sources]
    index = ui.pick(entry, 'Bei %d Anbietern verfügbar. Wo möchtest du schauen?' % len(sources), rows)
    return None if index < 0 else sources[index]


def choose_link(entry, links):
    """Mehrere Links, Server oder Fassungen: auswählen lassen."""
    if len(links) == 1:
        return links[0]
    index = ui.pick(entry, 'Welchen Link möchtest du öffnen?', [(T.clean(c['label']), '') for c in links])
    return None if index < 0 else links[index]


def link(entry, source, child):
    """Spielt einen Link des gewählten Anbieters. Steckt dahinter noch ein Ordner, geht die Auswahl dort weiter."""
    path = resolve(entry, child['file'], child.get('filetype') == 'directory', 1)
    return bool(path) and _start(entry, path, source['name'])


def resolve(entry, path, is_dir, depth=0):
    """Führt ein Ordner statt eines Videos zum Ziel, dessen Inhalt zur Auswahl anbieten."""
    if not is_dir:
        return path
    if depth > 3:
        return None
    children = loader.folder(path)
    children = [c for c in children or [] if not T.is_navigation(c.get('label', ''))]
    if not children:
        xbmcgui.Dialog().notification('Aska', 'Das Add-on liefert hier kein Video.', xbmcgui.NOTIFICATION_WARNING)
        return None
    child = choose_link(entry, children)
    if not child:
        return None
    return resolve(entry, child['file'], child.get('filetype') == 'directory', depth + 1)


def movie(entry, source=None, resume=False):
    saved = store.progress(entry['key']) or {}
    if resume and saved.get('path') and not saved.get('done'):
        return _start(entry, saved['path'], saved.get('source', ''), resume=saved['pos'])
    source = source or choose_source(entry)
    if not source:
        return False
    path = resolve(entry, source['path'], source['dir'])
    return bool(path) and _start(entry, path, source['name'])


def episode(entry, item, queue, source, resume=0):
    path = resolve(entry, item['path'], item['dir'])
    return bool(path) and _start(entry, path, source, item, queue, resume)


def following():
    """„Nächste Folge“ im Player."""
    info = store.read('now', {})
    entry = store.title(info.get('key', ''))
    if not entry or not info.get('queue'):
        return False
    return episode(entry, info['queue'][0], info['queue'][1:], info.get('source', ''))


def carry_on(key):
    """Weiterschauen direkt aus der Reihe."""
    saved = store.progress(key)
    if not saved or not saved.get('path'):
        return False
    entry = store.title(key) or saved['title']
    if saved.get('episode'):
        path = resolve(entry, saved['path'], saved.get('dir', False))
        return bool(path) and _start(entry, path, saved.get('source', ''), saved['episode'],
                                       saved.get('queue'), saved['pos'])
    return movie(entry, resume=True)
