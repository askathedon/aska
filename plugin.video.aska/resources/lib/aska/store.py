"""Alle gespeicherten Daten liegen als JSON im Profil des Add-ons."""
import json
import os
import time

import xbmcaddon
import xbmcvfs

from . import library
from . import titles as T

ADDON_ID = 'plugin.video.aska'
PATH = xbmcvfs.translatePath('special://profile/addon_data/%s/' % ADDON_ID)
library.PATH = PATH
_mem = {}


def read(name, default):
    path = os.path.join(PATH, name + '.json')
    try:
        stamp = os.stat(path).st_mtime_ns
        if _mem.get(name, (0,))[0] == stamp:
            return _mem[name][1]
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
        _mem[name] = (stamp, data)
        return data
    except (OSError, ValueError):
        return default


def write(name, data):
    os.makedirs(PATH, exist_ok=True)
    path = os.path.join(PATH, name + '.json')
    tmp = '%s.%d.tmp' % (path, time.time_ns())
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.replace(tmp, path)
    _mem.pop(name, None)


def addon_path():
    return xbmcvfs.translatePath(xbmcaddon.Addon(ADDON_ID).getAddonInfo('path'))


# Quellen: [{id, addon, name, path, label, area, on}]
def sources():
    return read('sources', [])


def title(key):
    """Ein Titel mit allen Quellen, auch denen aus der letzten Suche."""
    area = T.area_of(key)
    entry = library.title(area, key) if area else None
    extra = read('found', {}).get(key)
    if entry and extra:
        known = [s['path'] for s in entry['src']]
        return dict(entry, src=entry['src'] + [s for s in extra['src'] if s['path'] not in known])
    if entry or extra:
        return entry or extra
    # Verlauf und Favoriten behalten eine Kopie, falls der Titel aus der Liste gerutscht ist
    for name in ('history', 'favs'):
        saved = read(name, {}).get(key)
        if saved:
            return saved['title']
    return None


def is_fav(key):
    return key in read('favs', {})


def toggle_fav(entry):
    favs = dict(read('favs', {}))
    if entry['key'] in favs:
        del favs[entry['key']]
    else:
        favs[entry['key']] = {'title': entry, 'at': time.time()}
    write('favs', favs)
    return entry['key'] in favs


def hidden_id(entry):
    """Serien am Namen: Sonst rückt derselbe Titel mit anderem Jahr nach, wenn man ihn ausblendet."""
    return '%s|%s' % (entry['area'], T.base(entry['title'])) if entry['area'].endswith('series') else entry['key']


def is_hidden(entry):
    return hidden_id(entry) in read('hidden', {})


def toggle_hidden(entry):
    """Selbst ausgeblendete Titel: nur noch über die Suche zu finden."""
    hidden, own = dict(read('hidden', {})), hidden_id(entry)
    if own in hidden:
        del hidden[own]
    else:
        hidden[own] = {'title': entry['title'], 'at': time.time()}
    write('hidden', hidden)
    return own in hidden


def progress(key):
    return read('history', {}).get(key)


def put_away(key):
    """Aus „Weiterschauen“ nehmen, bis der Titel wieder läuft. Was schon gesehen ist, bleibt gemerkt."""
    history = dict(read('history', {}))
    if key in history:
        history[key] = dict(history[key], off=True)
        write('history', history)


def save_progress(entry, play, position, duration, finished):
    """Merkt sich Position und Quelle. Nach dem Ende rückt bei Serien die nächste Folge nach."""
    history = dict(read('history', {}))
    old = history.get(entry['key'], {})
    seen = dict(old.get('seen', {}))
    episode, queue = play.get('episode'), play.get('queue') or []
    if episode:
        seen[episode['id']] = [1, 1] if finished else [int(position), int(duration)]
    row = {'title': entry, 'at': time.time(), 'seen': seen, 'source': play.get('source', ''),
           'folder': play.get('folder', '') if not finished else '', 'label': play.get('label', '')}
    if finished:
        after = queue[0] if queue else None
        row.update(done=not after, pos=0, dur=0, path=after['path'] if after else '',
                   dir=bool(after and after['dir']), episode=after, queue=queue[1:])
    else:
        row.update(done=False, pos=int(position), dur=int(duration), path=play['path'],
                   dir=play.get('dir', False), episode=episode, queue=queue)
    history[entry['key']] = row
    if len(history) > 200:
        for key in sorted(history, key=lambda k: history[k]['at'])[:-200]:
            del history[key]
    write('history', history)
