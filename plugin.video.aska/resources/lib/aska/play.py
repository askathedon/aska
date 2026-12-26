"""Quelle wählen und Wiedergabe starten. Geht ein Link nicht, sucht other() den nächsten."""
import json
import threading
import time

import xbmc
import xbmcgui

from . import health, loader, outro, seasons, store
from . import titles as T

KEEP = 300  # Sekunden
START = 90  # Sekunden, so lange darf ein Video zum Starten brauchen
TRIES = 8   # so viele Links nacheinander, dann ist Schluss


def describe(entry, target, own, episode=None, queue=None, resume=0, before=None):
    """Alles, was der Helfer über ein Video wissen muss. target: {path, folder, label}. before: gescheiterter Versuch, an den dieser anschließt."""
    before = before or {}
    return {'key': entry['key'], 'path': target['path'], 'dir': False, 'folder': target.get('folder', ''), 'label': target.get('label', ''),
            'source': own['name'], 'own': own.get('path', ''), 'ids': health.ids(own), 'episode': episode, 'queue': queue or [], 'resume': resume,
            'tried': before.get('tried', []) + ([before['path']] if before else []), 'at': time.time()}


def _start(*args, **more):
    return _launch(describe(*args, **more))


def _launch(info):
    loader.home().setProperty('aska.play', json.dumps(info))
    # 'noresume': Aska springt selbst an die gemerkte Stelle, sonst fragt Kodi zusätzlich nach
    xbmc.executebuiltin('PlayMedia("%s",noresume)' % info['path'].replace('"', '%22'))
    return True


def _own(entry, name):
    """Der Anbieter zu einem gemerkten Namen"""
    return next((s for s in health.usable(entry['src']) if s['name'] == name), None) or next((s for s in entry['src'] if s['name'] == name), {'name': name})


# Auswahl --------------------------------------------------------------------------------
def choose_source(entry):
    """Bei nur einer Quelle ohne Nachfrage. -> Quelle oder None"""
    from . import ui
    sources = health.usable(entry['src'])
    if len(sources) == 1:
        return sources[0]
    rows = [(s['name'], ' · '.join(x for x in (s['quality'], s['lang']) if x)) for s in sources]
    index = ui.pick(entry, 'Bei %d Anbietern verfügbar. Wo möchtest du schauen?' % len(sources), rows)
    return None if index < 0 else sources[index]


def choose_link(entry, links):
    """Mehrere Links, Server oder Fassungen: auswählen lassen."""
    from . import ui
    if len(links) == 1:
        return links[0]
    index = ui.pick(entry, 'Welchen Link möchtest du öffnen?', [(T.clean(c['label']), '') for c in links])
    return None if index < 0 else links[index]


_kept, _lock = {}, threading.RLock()


def links(path):
    """Kurz gemerkt: So wartet niemand auf eine Liste, die Aska schon beim Markieren der Folge geholt hat."""
    with _lock:
        lock = _kept.setdefault(path, [threading.Lock(), 0, None])
        for old in [p for p, k in _kept.items() if k[1] and time.time() - k[1] > KEEP]:
            if old != path:
                del _kept[old]
    with lock[0]:   # wird sie gerade geholt, darauf warten statt noch einmal zu fragen
        if not lock[2] or time.time() - lock[1] > KEEP:
            lock[1:] = time.time(), _links(path)
        return list(lock[2])


def _links(path):
    return [c for c in loader.folder(path) or [] if not T.is_navigation(c.get('label', '')) and T.clean(c.get('label', ''))]


def resolve(entry, path, is_dir, folder='', label='', depth=0):
    """Führt ein Ordner statt eines Videos zum Ziel, dessen Inhalt zur Auswahl anbieten. -> Ziel oder None"""
    if not is_dir:
        return {'path': path, 'folder': folder, 'label': label}
    if depth > 3:
        return None
    children = health.order(links(path))
    if not children:
        xbmcgui.Dialog().notification('Aska', 'Das Add-on liefert hier kein Video.', xbmcgui.NOTIFICATION_WARNING)
        return None
    child = choose_link(entry, children)
    if not child:
        return None
    return resolve(entry, child['file'], child.get('filetype') == 'directory', path, T.clean(child['label']), depth + 1)


def first(path, is_dir, tried=(), like='', folder='', label='', depth=0):
    """Wie resolve, aber ohne Nachfrage: gleicher Server wie zuletzt, sonst der erste, der noch nicht versucht wurde."""
    if not is_dir:
        return None if path in tried else {'path': path, 'folder': folder, 'label': label}
    if depth > 3:
        return None
    children = health.order(links(path))
    if like:
        children.sort(key=lambda c: health.server(T.clean(c['label'])) != health.server(like))
    for child in children[:TRIES]:
        found = first(child['file'], child.get('filetype') == 'directory', tried, like, path, T.clean(child['label']), depth + 1)
        if found:
            return found
    return None


# Starten --------------------------------------------------------------------------------
def link(entry, source, child):
    """Spielt einen Link des gewählten Anbieters. Steckt dahinter noch ein Ordner, geht die Auswahl dort weiter."""
    target = resolve(entry, child['file'], child.get('filetype') == 'directory', source['path'], T.clean(child['label']), 1)
    return bool(target) and _start(entry, target, source)


def movie(entry, source=None, resume=False):
    saved = store.progress(entry['key']) or {}
    if resume and saved.get('path') and not saved.get('done'):
        return _start(entry, saved, _own(entry, saved.get('source', '')), resume=saved['pos'])
    source = source or choose_source(entry)
    if not source:
        return False
    target = resolve(entry, source['path'], source['dir'])
    return bool(target) and _start(entry, target, source)


def episode(entry, item, queue, source, resume=0):
    target = resolve(entry, item['path'], item['dir'])
    return bool(target) and _start(entry, target, _own(entry, source), item, queue, resume)


def homeward(info):
    """Lief diese Folge nur ersatzweise bei einem anderen Anbieter, geht es mit der nächsten beim gewohnten weiter."""
    usual, queue = info.get('usual') or {}, info.get('queue') or []
    rest = usual.get('queue') or []
    if queue and rest and rest[0].get('number') == queue[0].get('number'):
        return dict(info, usual=None, **usual)
    return dict(info, usual=None)


def follow(info, free=lambda: True):
    """Die nächste Folge, ohne Nachfrage beim selben Anbieter und möglichst auf demselben Server."""
    info = homeward(info)
    entry, queue = store.title(info.get('key', '')), info.get('queue')
    if not entry or not queue:
        return False
    own = {'name': info['source'], 'path': info.get('own', ''), 'ids': info.get('ids')}
    target = first(queue[0]['path'], queue[0]['dir'], like=info.get('label', '')) or {'path': queue[0]['path']}
    if queue[0]['dir'] and target['path'] == queue[0]['path']:   # Folge ohne Links: beim nächsten Anbieter weitersuchen
        return other(dict(info, path=queue[0]['path'], folder='', tried=[], episode=queue[0], queue=queue[1:], resume=0), free)
    return free() and _start(entry, target, own, queue[0], queue[1:])


def go_ahead(info):
    """Startet die vorbereitete Folge. Sie wartet schon fertig in Kodis Wiedergabeliste."""
    loader.home().clearProperty('aska.ahead.ready')
    loader.home().setProperty('aska.play', json.dumps(dict(info, at=time.time())))
    xbmc.Player().play(xbmc.PlayList(xbmc.PLAYLIST_VIDEO), startpos=0)   # wechselt, ohne das laufende Video vorher zu beenden
    return True


def again(info, position=0):
    """Denselben Link noch einmal auf dem normalen Weg starten."""
    info = {k: v for k, v in info.items() if k != 'prepared'}
    return _launch(dict(info, at=time.time(), resume=position if position > 30 else info.get('resume', 0)))


def following():
    """„Nächste Folge“ im Player."""
    try:
        player = xbmc.Player()
        if outro.learn(store.read('now', {}).get('key', ''), player.getTime(), player.getTotalTime()):
            xbmcgui.Dialog().notification('Aska', 'Abspann gemerkt', xbmcgui.NOTIFICATION_INFO, 3000, False)
    except RuntimeError:
        pass
    home = loader.home()
    for turn in range(40):   # wird gerade vorbereitet: kurz darauf warten statt noch einmal zu fragen
        if home.getProperty('aska.ahead.ready') or not home.getProperty('aska.ahead.busy'):
            break
        if turn == 2:
            xbmcgui.Dialog().notification('Aska', 'Nächste Folge wird geladen …', xbmcgui.NOTIFICATION_INFO, 3000, False)
        xbmc.sleep(250)
    ready = json.loads(home.getProperty('aska.ahead.ready') or '{}')
    if ready:   # schon vorbereitet: ohne Umweg weiter
        return go_ahead(ready)
    return follow(store.read('now', {}))


def direct(entry, own, item=None, queue=None, resume=0, free=lambda: True):
    """Vom Handy gestartet: ohne Nachfrage auf dem Fernseher, der erste Link des Anbieters, der geht."""
    start = item or own
    target = first(start['path'], start['dir'])
    if not target:
        return other(describe(entry, {'path': start['path']}, own, item, queue, resume), free)
    return free() and _start(entry, target, own, item, queue, resume)


def resume(entry, saved, free=lambda: True):
    """Weiterschauen vom Handy"""
    own = _own(entry, saved.get('source', ''))
    target = first(saved['path'], saved.get('dir', False), (), saved.get('label', ''), saved.get('folder', ''), saved.get('label', ''))
    if not target:
        return other(describe(entry, saved, own, saved.get('episode'), saved.get('queue'), saved['pos']), free)
    return free() and _start(entry, target, own, saved.get('episode'), saved.get('queue'), saved['pos'])


def carry_on(key):
    """Weiterschauen direkt aus der Reihe."""
    saved = store.progress(key)
    if not saved or not saved.get('path'):
        return False
    entry = store.title(key) or saved['title']
    if saved.get('episode'):
        target = resolve(entry, saved['path'], saved.get('dir', False), saved.get('folder', ''), saved.get('label', ''))
        return bool(target) and _start(entry, target, _own(entry, saved.get('source', '')), saved['episode'], saved.get('queue'), saved['pos'])
    return movie(entry, resume=True)


def left(key):
    """Wartet, bis das Video aus „Weiterschauen“ verlassen wird. -> True, wenn jetzt die Seite der Serie kommen soll.
    Nie zwischen zwei Folgen: Ein Fenster, das genau dann aufgeht, bliebe unsichtbar hängen."""
    home, monitor, mine = loader.home(), xbmc.Monitor(), '%s %s' % (key, time.time())
    see = xbmc.getCondVisibility
    home.setProperty('aska.return', mine)
    seen, idle, calm = False, 0, 0
    while not monitor.waitForAbort(.2):
        if home.getProperty('aska.return') != mine:   # inzwischen wurde etwas anderes gestartet
            return False
        if see('Window.IsActive(fullscreenvideo)'):
            seen, idle, calm = True, 0, 0
            continue
        idle += .2
        if idle > START or home.getProperty('aska.busy'):   # kein Video mehr, oder es geht schon woanders weiter
            return False
        waiting = home.getProperty('aska.play')
        calm = calm + .2 if see('Player.HasVideo') and not waiting else 0   # läuft im Hintergrund weiter
        gone = home.getProperty('aska.left') and not see('Player.HasVideo') and not waiting
        if seen and see('Window.IsActive(home)') and (gone or calm >= 1):
            home.clearProperty('aska.return')
            return store.read('now', {}).get('key', key) == key
    return False


def other(info, free=lambda: True):
    """Startet nach einem kaputten Link den nächsten. -> True, wenn etwas startet"""
    found = another(info)
    return bool(found) and free() and _launch(dict(found, at=time.time()))


def another(info):
    """Nach einem kaputten Link: erst die anderen Links desselben Anbieters, dann die anderen Anbieter. -> Angaben zum Video oder None"""
    entry = store.title(info['key'])
    tried = set(info['tried']) | {info['path']}
    if not entry or len(tried) >= TRIES:
        return None
    if info.get('folder'):
        target = first(info['folder'], True, tried)
        if target:
            own = {'name': info['source'], 'path': info.get('own', ''), 'ids': info.get('ids')}
            return dict(describe(entry, target, own, info['episode'], info['queue'], info['resume'], info), usual=info.get('usual'))
    part = info['episode']
    for own in health.usable(entry['src']):
        if own['path'] in tried or own['path'] == info.get('own') and (info.get('folder') or part or not own['dir']):
            continue
        item, queue = None, []
        if part:
            found = seasons.same(own['path'], part) if own['dir'] else None
            if not found:
                continue
            item, queue = found
        target = first(item['path'], item['dir'], tried) if item else first(own['path'], own['dir'], tried)
        if target:
            # Was hier schon versucht wurde, darf später nicht noch einmal drankommen
            found = describe(entry, target, own, item, queue, info['resume'], dict(info, tried=info['tried'] + [info.get('own', '')]))
            if part:   # nur diese Folge kommt von woanders, danach geht es beim gewohnten Anbieter weiter
                usual = {k: info.get(k) for k in ('source', 'own', 'ids', 'label', 'queue')}
                found['usual'] = info.get('usual') or usual
            return found
    return None
