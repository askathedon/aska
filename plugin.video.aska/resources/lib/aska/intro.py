"""Länge des Intros je Serie. Aska erkennt ein Intro nicht, sondern lernt aus dem, was man selbst überspringt."""
import time

from . import store

ANIME = 85                # solange nichts gelernt ist: Anime-Openings dauern fast immer anderthalb Minuten
SHORT, LONG = 8, 180      # alles andere ist kein Intro
REST = 12                 # so viele Sekunden nach dem letzten Sprung gilt das Überspringen als fertig


def length(key, area):
    """0: noch unbekannt, dann gibt es keinen Knopf"""
    return store.read('intros', {}).get(key) or (ANIME if area.startswith('anime') else 0)


class Learner:
    """Zählt die Sprünge zusammen, die kurz hintereinander kommen: Knopf drücken, ein Stück zurück, passt."""

    def __init__(self, key):
        self.key, self.sum, self.last, self.button = key, 0, 0, False

    def jump(self, seconds):
        self.sum, self.last = self.sum + seconds, time.time()

    def done(self, button):
        """Regelmäßig aufrufen. button: der Knopf wurde gedrückt. -> True, wenn etwas gelernt wurde"""
        self.button = self.button or button
        if not self.last or time.time() - self.last < REST:
            return False
        found, button = int(round(self.sum)), self.button
        self.sum, self.last, self.button = 0, 0, False
        known = store.read('intros', {})
        # Ist die Länge schon bekannt, zählt nur noch der Knopf: Sonst verdirbt sie jedes Vorspulen
        if not SHORT <= found <= LONG or self.key in known and not button or known.get(self.key) == found:
            return False
        store.write('intros', dict(known, **{self.key: found}))
        return True
