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
    """Misst, wie weit man wirklich kommt: von der Stelle vor dem ersten Sprung bis zu der nach dem letzten.

    Klicks zählen reicht nicht. Kodi landet oft ein paar Sekunden weiter und lässt schnelle Sprünge auch mal aus."""

    def __init__(self, key):
        self.key, self.last, self.button = key, 0, False
        self.start = self.end = 0
        self.jumps, self.target, self.seen = 0, None, None   # target: Ziel eines Sprungs, der noch nicht angekommen ist
        self.over = False   # Intro dieser Folge ist übersprungen, der Knopf wird nicht mehr gebraucht

    def jump(self, before, target):
        if not self.last:
            self.start, self.jumps = before, 0
        self.back = self.end if self.last and self.target is None else before   # gilt, falls Kodi diesen Sprung auslässt
        self.before, self.target, self.end, self.seen = before, target, target, None
        self.jumps, self.last = self.jumps + 1, time.time()

    def restart(self):
        """Der Knopf: Was davor gespult wurde, gehört nicht zum Intro."""
        self.last, self.target, self.button = 0, None, True

    def look(self, at, calm):
        """Regelmäßig aufrufen, damit die Stelle nach dem Sprung stimmt. calm: Kodi lädt gerade nicht"""
        if self.target is None:
            return
        age = time.time() - self.last
        there = abs(at - self.target) < abs(at - self.before)
        # Läuft das Video an der alten Stelle weiter, hat Kodi den Sprung ausgelassen. Beim Laden steht die Zeit dagegen still
        if calm and not there and (age > 3 and at - self.before > 2 or age > 60):
            self.end, self.target, self.jumps = self.back, None, self.jumps - 1
            self.last = self.last if self.jumps else 0
        elif not calm or not there:
            self.seen = None
        else:
            # Kodi meldet kurz das Ziel und erst dann, wo es wirklich steht. Also warten, bis die Zeit normal weiterläuft
            place, since = self.seen or (at, time.time())
            gone = time.time() - since
            if not -.05 <= at - place <= gone * 2 + .3:
                place, since, gone = at, time.time(), 0
            self.seen = place, since
            if gone > .5 or age > 10:
                self.end, self.target = place, None

    def done(self, button, final=False):
        """Regelmäßig aufrufen. button: der Knopf wurde gedrückt. final: das Video ist zu Ende. -> True, wenn etwas gelernt wurde"""
        self.button = self.button or button
        self.over = self.over or button
        if not self.last or (time.time() - self.last < REST or self.target is not None) and not final:
            return False
        found, button, jumps = round(self.end - self.start, 1), self.button, self.jumps
        self.last, self.button, self.target = 0, False, None
        known = store.read('intros', {})
        if SHORT <= found <= LONG and abs(known.get(self.key, found) - found) <= 15:
            self.over = True
        if not SHORT <= found <= LONG:
            return False
        # Ist die Länge schon bekannt, zählt nur noch Nachspulen nach dem Knopf: Sonst verdirbt sie jedes Vorspulen
        if self.key in known and (not button or jumps < 2 or abs(known[self.key] - found) < .5):
            return False
        store.write('intros', dict(known, **{self.key: found}))
        return True
