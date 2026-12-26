"""Fragt ein Add-on beim Starten nach dem Anbieter? Aska liest die Auswahl mit, zeigt sie dem Handy und merkt sich die Antwort."""
import re
import threading
import time

import xbmc

from . import loader, store
from . import titles as T

LINES = 60    # so viele Zeilen einer Auswahl liest Aska höchstens
TRUST = 8     # läuft ein Video so lange, war der gemerkte Anbieter richtig. Wer früher abbricht, wird beim nächsten Mal gefragt
OPEN = 'Window.IsActive(selectdialog)'
_EXTRA = re.compile(r'\b(?:\d{3,4}\s?[pi]|\d+(?:[.,]\d+)?\s?[gm]i?b|[48]k|uhd|fhd|full\s?hd|hd|sd|hdr)\b')


def choice():
    """-> Titel, Nummer der Liste und ihre Zeilen oder None"""
    if not xbmc.getCondVisibility(OPEN):
        return None
    box = next((n for n in (3, 6) if xbmc.getCondVisibility('Control.IsVisible(%d)' % n)), 0)
    count = xbmc.getInfoLabel('Container(%d).NumItems' % box)
    row = lambda n, what: T.clean(xbmc.getInfoLabel('Container(%d).ListItemAbsolute(%d).%s' % (box, n, what)))
    rows = [(row(n, 'Label'), row(n, 'Label2')) for n in range(min(int(count), LINES))] if box and count.isdigit() else []
    return {'title': T.clean(xbmc.getInfoLabel('Control.GetLabel(1)')), 'box': box, 'rows': rows}


def choose(index, label):
    """Drückt auf dem Fernseher genau diese Zeile. Steht dort inzwischen etwas anderes, passiert nichts."""
    found = choice()
    if not found or not 0 <= index < len(found['rows']) or found['rows'][index][0] != label:
        return False
    xbmc.executebuiltin('SetFocus(%d,%d,absolute)' % (found['box'], index))
    for _ in range(20):
        xbmc.sleep(50)
        if xbmc.getInfoLabel('Container(%d).CurrentItem' % found['box']) == str(index + 1):
            loader.rpc('Input.Select')
            return True
    return False


def addon(path):
    return path.split('/')[2] if path.startswith('plugin://') else ''


def remembered(path):
    """Die letzten Antworten für dieses Add-on, eine je Frage"""
    return store.read('answers', {}).get(addon(path), [])


def plain(label):
    """Der Anbieter ohne Qualität und Größe: „VOE (1080p, 1,2 GB)“ und „VOE 720p“ sind derselbe."""
    return ' '.join(re.sub(r'[\W_]+', ' ', _EXTRA.sub(' ', label.lower())).split())


def match(rows, wanted):
    """Die Zeile mit dem gemerkten Anbieter, am liebsten genau gleich geschrieben. -> Nummer oder None"""
    names = [r[0].lower() for r in rows]
    if wanted.lower() in names:
        return names.index(wanted.lower())
    return next((n for n, name in enumerate(names) if plain(name) == plain(wanted)), None) if plain(wanted) else None


class Watcher:
    """Begleitet einen Start: beantwortet die Frage mit der letzten Antwort oder merkt sich, was gewählt wird."""

    def __init__(self):
        self.doubt = {}    # Pfad: wann hat Aska dort selbst geantwortet? Bis das Video eine Weile läuft
        self.at, self.path, self.answers, self.now, self.auto = 0, '', [], None, False
        self.lock = threading.RLock()   # der Dienst und der Player sehen beide nach

    def begin(self, info):
        self.at, self.path, self.answers, self.now, self.auto = info['at'], info['path'], [], None, False

    def pick(self, index, label):
        """Diese Zeile drücken, vom Handy oder von Aska selbst."""
        with self.lock:
            return self._pick(index, label)

    def _pick(self, index, label):
        if self.now is None and self.at:   # das Handy war schneller als das Mitlesen
            self._look()
            if self.now and self.now['sure']:
                return True
        now = self.now
        if now is not None:
            now['label'], now['sure'] = label, True   # genauer als mitlesen
        if choose(index, label):
            return True
        if now is not None:
            now['sure'] = False
        return False

    def look(self):
        """Während des Startens regelmäßig aufrufen."""
        with self.lock:
            self._look()

    def _look(self):
        if not xbmc.getCondVisibility(OPEN):
            if self.now is not None:
                self.answers.append(self.now['label'])
                self.now = None
            return
        if self.now is None:
            found = choice()
            if not found or not found['rows']:
                return
            self.now = {'label': '', 'sure': False, 'box': found['box']}
            known = remembered(self.path)
            index = match(found['rows'], known[len(self.answers)] if len(self.answers) < len(known) else '')
            if index is not None and time.time() - self.doubt.get(self.path, 0) > 1800:
                label = found['rows'][index][0]
                if self.pick(index, label):
                    self.auto = True
                    loader.log('Anbieter wie zuletzt: %s' % label)
                    return
            elif index is not None:
                loader.log('Der gemerkte Anbieter war hier wohl falsch, also fragen')
        if not self.now['sure']:
            label = T.clean(xbmc.getInfoLabel('Container(%d).ListItem.Label' % self.now['box']))
            self.now['label'] = label or self.now['label']

    def started(self, info):
        """Das Video läuft: Die Antworten waren brauchbar."""
        self.look()
        if info['at'] != self.at:
            return
        if self.auto:
            self.doubt[self.path] = time.time()
        elif self.answers and all(self.answers) and addon(self.path):
            self.doubt.pop(self.path, None)
            known, mine = store.read('answers', {}), list(self.answers)
            if known.get(addon(self.path)) != mine:
                store.write('answers', dict(known, **{addon(self.path): mine}))

    def failed(self, info):
        """-> True, wenn der gemerkte Anbieter schuld sein kann: dann soll die Liste kommen"""
        if info['at'] != self.at or not self.auto:
            return False
        self.doubt[self.path] = time.time()
        return True

    def trust(self, path):
        self.doubt.pop(path, None)
