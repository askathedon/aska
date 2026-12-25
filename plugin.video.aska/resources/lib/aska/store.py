"""Alle gespeicherten Daten liegen als JSON im Profil des Add-ons."""
import json
import os
import time

import xbmcaddon
import xbmcvfs

ADDON_ID = 'plugin.video.aska'
PATH = xbmcvfs.translatePath('special://profile/addon_data/%s/' % ADDON_ID)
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


# Quellen: [{id, addon, name, path, label, area, on, count}]
def sources():
    return read('sources', [])


def titles(area):
    return read('titles_' + area, [])


def title(key):
    from .titles import area_of
    area = area_of(key)
    for entry in titles(area) if area else []:
        if entry['key'] == key:
            return entry
    # Verlauf und Favoriten behalten eine Kopie, falls der Titel aus der Liste gerutscht ist
    for name in ('history', 'favs'):
        entry = read(name, {}).get(key)
        if entry:
            return entry['title']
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


def progress(key):
    return read('history', {}).get(key)


def save_progress(entry, play, position, duration, finished):
    """Merkt sich Position und Quelle. Nach dem Ende rückt bei Serien die nächste Folge nach."""
    history = dict(read('history', {}))
    old = history.get(entry['key'], {})
    seen = dict(old.get('seen', {}))
    episode, queue = play.get('episode'), play.get('queue') or []
    if episode:
        seen[episode['id']] = [1, 1] if finished else [int(position), int(duration)]
    row = {'title': entry, 'at': time.time(), 'seen': seen, 'source': play.get('source', '')}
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
