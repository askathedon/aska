"""Merkt sich, welche Links und Anbieter nicht funktionieren. Geschrieben wird nur im Dienst, gelesen überall."""
import threading
import time
import zlib

from . import store
from . import titles as T

DAY = 24 * 3600
LINK = 7 * DAY      # so lange bleibt ein kaputter Link weg
LIMIT = 5           # so viele Fehler hintereinander, dann ist der Anbieter einen Tag draußen
PER_TITLE = 2       # ein einzelner kaputter Titel mit vielen Links soll keinen Anbieter kosten


_lock = threading.RLock()


def _alone(work):
    def run(*args):
        with _lock:
            return work(*args)
    run.__doc__ = work.__doc__
    return run


def _code(path):
    return '%08x%08x' % (zlib.crc32(path.encode('utf-8')), zlib.adler32(path.encode('utf-8')))


def data():
    raw = store.read('health', {})
    return {name: raw.get(name, {}) for name in ('links', 'vendors', 'titles', 'servers')}


def ids(own):
    """Kennungen eines Anbieters: die Ordner, die man in Aska hinzugefügt hat."""
    return own.get('ids') or [own['name']]


def recent(at, span):
    return 0 <= time.time() - at < span


def off(own, known=None):
    """Zu viele Fehler hintereinander? Nach einem Tag bekommt der Anbieter wieder eine Chance."""
    vendors = (known or data())['vendors']
    rows = [vendors.get(i) for i in ids(own)]
    return all(r and r['fails'] >= LIMIT and recent(r['at'], DAY) for r in rows)


def broken(path, known=None):
    return recent((known or data())['links'].get(_code(path), 0), LINK)


def usable(sources):
    """Anbieter eines Titels ohne die ausgefallenen. Sind alle ausgefallen, bleiben alle."""
    known = data()
    good = [s for s in sources if not off(s, known) and not (not s['dir'] and broken(s['path'], known))]
    return good or list(sources)


def server(label):
    return T.norm(label)[:40]


def order(links):
    """Links ohne die kaputten; Server, die bei dir oft laufen, zuerst."""
    known = data()

    def rank(row):
        good, bad = known['servers'].get(server(T.clean(row.get('label', ''))), (0, 0))
        return -1 if good >= 2 and good > bad else 1 if bad >= 3 and bad > 2 * good else 0
    good = [r for r in links if not broken(r['file'], known)] or list(links)
    return sorted(good, key=rank) if len(good) > 1 else good


def alive(entries):
    """Titel, für die es noch einen Anbieter gibt: für die Startseite."""
    known = data()
    if not known['vendors'] and not known['titles']:
        return entries
    return [e for e in entries if not recent(known['titles'].get(e['key'], 0), LINK) and not all(off(s, known) for s in e['src'])]


def _save(known):
    known['links'] = {k: at for k, at in known['links'].items() if recent(at, LINK)}
    known['titles'] = {k: at for k, at in known['titles'].items() if recent(at, LINK)}
    if len(known['servers']) > 300:
        known['servers'] = dict(sorted(known['servers'].items(), key=lambda r: -sum(r[1]))[:200])
    store.write('health', known)


def _count(known, label, slot):
    if label:
        row = list(known['servers'].get(server(label), (0, 0)))
        row[slot] += 1
        known['servers'][server(label)] = row


@_alone
def worked(info):
    """-> True, wenn dadurch ein Anbieter oder Titel zurück ist"""
    known = {name: dict(rows) for name, rows in data().items()}
    back = known['titles'].pop(info['key'], None) is not None
    for path in (info['path'], info.get('own', '')):
        known['links'].pop(_code(path), None)
    for i in info.get('ids') or [info['source']]:
        row = known['vendors'].pop(i, None)
        back = back or bool(row and row['fails'] >= LIMIT)
    _count(known, info.get('label'), 0)
    _save(known)
    return back


@_alone
def failed(info):
    """-> True, wenn ein Anbieter dadurch ausfällt"""
    known, gone = {name: dict(rows) for name, rows in data().items()}, False
    known['links'][_code(info['path'])] = time.time()
    title = info['key'] + '|' + ((info.get('episode') or {}).get('id') or '')
    for i in info.get('ids') or [info['source']]:
        row = dict(known['vendors'].get(i) or {'fails': 0, 'titles': {}, 'at': 0})
        times = row['titles'].get(title, 0)
        if times < PER_TITLE or row['fails'] >= LIMIT:
            row['fails'] += 1
        row['titles'] = dict(list(row['titles'].items())[-10:], **{title: times + 1})
        gone = gone or row['fails'] >= LIMIT and not recent(row['at'] if row['fails'] > LIMIT else 0, DAY)
        row['at'] = time.time()
        known['vendors'][i] = row
    _count(known, info.get('label'), 1)
    _save(known)
    return gone


@_alone
def hopeless(key):
    """Kein einziger Link geht: eine Woche lang nicht mehr vorschlagen."""
    known = {name: dict(rows) for name, rows in data().items()}
    known['titles'][key] = time.time()
    _save(known)
