"""Länge des Intros je Serie. Aska erkennt ein Intro nicht, sondern lernt aus dem, was man selbst überspringt."""
import time

from . import store

SHORT, LONG = 8, 180      # alles andere ist kein Intro
REST = 15                 # so viele Sekunden nach dem letzten Sprung gilt das Überspringen als fertig


def length(key):
    """0: noch unbekannt, dann gibt es keinen Knopf"""
    return store.read('intros', {}).get(key, 0)


def tidy():
    """Einmalig alles neu lernen: Bis 0.3.1 zählte bei Anime jede Länge ab 85 Sekunden, 75 oder 95 sind also auch falsch."""
    if store.read('intros_ok', {}).get('v') != 2:
        store.write('intros', {})
        store.write('intros_ok', {'v': 2})


class Learner:
    """Zählt die Sprünge zusammen, die kurz hintereinander kommen: Knopf drücken, ein Stück zurück, passt."""

    def __init__(self, key):
        self.key, self.sum, self.last, self.button = key, 0, 0, False
        self.over = False   # Intro dieser Folge ist übersprungen, der Knopf wird nicht mehr gebraucht

    def jump(self, seconds):
        self.sum, self.last = self.sum + seconds, time.time()

    def done(self, button, final=False):
        """Regelmäßig aufrufen. button: der Knopf wurde gedrückt. final: das Video ist zu Ende. -> True, wenn etwas gelernt wurde"""
        self.button = self.button or button
        self.over = self.over or button
        if not self.last or time.time() - self.last < REST and not final:
            return False
        found, button = int(round(self.sum)), self.button
        self.sum, self.last, self.button = 0, 0, False
        known = store.read('intros', {})
        if SHORT <= found <= LONG and abs(known.get(self.key, found) - found) <= 15:
            self.over = True
        # Ist die Länge schon bekannt, zählt nur noch der Knopf: Sonst verdirbt sie jedes Vorspulen
        if not SHORT <= found <= LONG or self.key in known and not button or known.get(self.key) == found:
            return False
        store.write('intros', dict(known, **{self.key: found}))
        return True
