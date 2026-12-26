"""Sucht mit der eigenen Suche anderer Add-ons, ohne dass deren Tastatur zu sehen ist.

Ein Add-on fragt den Suchtext mit Kodis Tastatur ab. Aska füllt sie sofort selbst aus; der Skin blendet
Tastatur und Fortschritt aus, solange der Merkwert aska.typing gesetzt ist."""
import json
import re
import threading
import time

import xbmc

from . import library, loader, store
from . import titles as T

LIMIT = 150          # Treffer je Such-Add-on
TIDY = 5             # bei so vielen Treffern wird gleich nachgesehen, ob es Serien sind
GROUPS = 12          # so viele Treffer-Ordner („ARD (12)“) werden geöffnet
_lock = threading.Lock()
_GROUP = re.compile(r'[\(\[]\s*\d{1,3}\s*(?:treffer|ergebnisse|results?|hits)?\s*[\)\]]\s*$', re.I)


def finders():
    """[{addon, name, path, label}]"""
    return store.read('finders', [])


def save(addon, name, path, label):
    store.write('finders', [f for f in finders() if f['addon'] != addon] + [{'addon': addon, 'name': name, 'path': path, 'label': T.clean(label)}])


def remove(addon):
    store.write('finders', [f for f in finders() if f['addon'] != addon])


def detect(addon):
    """Der Suchordner im Hauptmenü eines Add-ons, eine übergreifende Suche zuerst. -> Eintrag oder None"""
    rows = [(T.search_rank(r.get('label', '')), -n, r) for n, r in enumerate(loader.folder('plugin://%s/' % addon) or [])]
    best = max(rows, key=lambda r: r[:2], default=None)
    return best[2] if best and best[0] else None


def discover():
    """Verbindet die Suche von Add-ons, die schon Quelle sind. Jedes wird nur einmal angeboten: Entferntes bleibt entfernt."""
    seen = store.read('finders_seen', [])
    for source in store.sources():
        addon = source['addon']
        if addon in seen or addon == 'library' or not source.get('on', True):
            continue
        row = detect(addon)
        seen = seen + [addon]
        store.write('finders_seen', seen)
        if row and not any(f['addon'] == addon for f in finders()):
            save(addon, source['name'], row['file'], row['label'])
            loader.log('Suche von %s verbunden: %s' % (source['name'], T.clean(row['label'])))


class _Typist:
    """Füllt die Tastatur aus, sobald das Add-on sie öffnet."""

    def __init__(self, text):
        self.text, self.typed, self.over = text, 0, False

    def __enter__(self):
        self.mark()
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.over = True
        loader.home().clearProperty('aska.typing')

    def mark(self):
        if not self.over:
            loader.home().setProperty('aska.typing', str(int(time.time())))

    def run(self):
        while not self.over:
            self.mark()
            if xbmc.getCondVisibility('Window.IsActive(virtualkeyboard)'):
                if self.typed < 4:
                    self.typed += 1
                    loader.rpc('Input.SendText', text=self.text, done=True)
                else:  # nimmt den Text nicht an: nicht hängen bleiben
                    xbmc.executebuiltin('Dialog.Close(virtualkeyboard,true)')
                xbmc.sleep(400)
            elif xbmc.getCondVisibility('Window.IsActive(okdialog)'):  # „Nichts gefunden“
                xbmc.executebuiltin('Dialog.Close(okdialog,true)')
                xbmc.sleep(300)
            xbmc.sleep(60)
        loader.home().clearProperty('aska.typing')


def _ask(path, text, depth=0):
    with _Typist(text) as typist:
        rows = loader.folder(path)
    if rows and not typist.typed and depth < 2:
        # Erst eine Zwischenseite mit „Neue Suche“ und alten Suchen
        new = max(rows, key=lambda r: T.search_rank(r.get('label', '')))
        if T.search_rank(new.get('label', '')):
            return _ask(new['file'], text, depth + 1)
    return rows


def run(finder, text):
    """-> [(Bereich oder '', Titelzeile)] oder None, wenn das Add-on nicht antwortet"""
    with _lock:
        rows = _ask(finder['path'], text)
    if rows is None:
        return None
    rows = [r for r in rows if not T.is_navigation(r.get('label', '')) and not T.search_rank(r.get('label', ''))]
    groups = [r for r in rows if r.get('filetype') == 'directory' and _GROUP.search(T.clean(r.get('label', '')))]
    if groups and len(groups) * 2 >= len(rows):
        rows = [r for r in rows if r not in groups]
        for group in groups[:GROUPS]:
            rows += [r for r in loader.folder(group['file']) or [] if not T.is_navigation(r.get('label', ''))]
    area = lambda r: {'movie': 'movies', 'tvshow': 'series'}.get(r.get('type'), '')
    return [(area(r), loader.to_row(r)) for r in rows[:LIMIT] if T.clean(r.get('label', ''))]


def collect(results):
    """[(finder, [(Bereich, Zeile)])] -> zusammengeführte Titel. Ohne bekannten Medientyp entscheidet sich beim Öffnen, ob es eine Serie ist."""
    out = []
    for area in ('movies', 'series', ''):
        batches = [(f, [row for a, row in rows if a == area]) for f, rows in results]
        found = T.merge(area or 'movies', batches)
        for entry in found:
            if not area:
                entry['unsure'] = True
        out += found
    store.write('found', {e['key']: e for e in out})
    return out


def settle(entry):
    """Klärt beim Öffnen, ob ein Treffer eine Serie ist. -> Schlüssel"""
    if not entry.get('unsure'):
        return entry['key']
    first = entry['src'][0]
    entry = {k: v for k, v in entry.items() if k != 'unsure'}
    if first['dir'] and T.is_show_content(loader.folder(first['path']) or []):
        return as_show(entry)
    store.write('found', dict(store.read('found', {}), **{entry['key']: entry}))
    return entry['key']


def as_show(entry):
    """Ein Treffer ist eine Serie: zu der in der Sammlung, sonst für sich. -> Schlüssel"""
    area, key = library.show_of(entry['title'], entry['year']) or ('series', T.make_key('series', entry['title'], entry['year']))
    entry = dict(entry, area=area, key=key)
    store.write('found', dict(store.read('found', {}), **{key: entry}))
    return key


def tidy(found):
    """Treffer ohne Angabe, die heißen wie eine Serie in der Sammlung: gleich nachsehen, statt sie als Film zu zeigen."""
    out = []
    for n, entry in enumerate(found):
        if entry['area'] == 'series':   # steht dieselbe Serie schon in der Sammlung, dort dazu
            home = library.show_of(entry['title'], entry['year'], strict=True)
            if home and home[1] != entry['key']:
                key = as_show(entry)
                entry = store.read('found', {}).get(key, entry)
        elif n < TIDY and entry.get('unsure') and entry['src'][0]['dir'] and library.show_of(entry['title'], entry['year']):
            key = settle(entry)
            entry = store.read('found', {}).get(key, entry)
        out.append(entry)
    return out
