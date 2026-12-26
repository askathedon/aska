"""Wo der Abspann einer Serie beginnt: aus der Datenbank (marks.py) oder gelernt, wenn jemand dort „Nächste Folge“ drückt."""
from . import store

SHORT, LONG = 10, 180   # Sekunden vor dem Ende: alles andere ist kein Abspann
WAIT = 5                # so lange füllt sich der Knopf, dann startet die nächste Folge
SAME = 8                # so nah an der gemerkten Stelle ist es dieselbe
APART = 45              # so weit darf der Abspann von Folge zu Folge schwanken
STAY = 2                # so oft nacheinander „Abspann ansehen“, dann ist es für diese Serie vorbei


def length(key):
    """Sekunden vor dem Ende, 0: unbekannt"""
    return store.read('outros', {}).get(key, {}).get('rest', 0)


def choose(key, exact):
    """exact: aus der Datenbank, für jede Folge genau. Weit weg von dem, was jemand selbst gezeigt hat, gilt das Gezeigte."""
    row = store.read('outros', {}).get(key, {})
    own = row.get('rest', 0)
    return 0 if row.get('off') else own if not exact or own and abs(own - exact) > APART else exact


def learn(key, position, duration):
    """„Nächste Folge“ wurde gedrückt. -> True, wenn das neu ist"""
    rest = round(duration - position, 1)
    if not SHORT <= rest <= LONG or rest > duration / 4 or abs(length(key) - rest) <= SAME:
        return False
    store.write('outros', dict(store.read('outros', {}), **{key: {'rest': rest}}))
    return True


def answer(key, skipped):
    """-> True, wenn der Abspann dieser Serie ab jetzt wieder normal läuft"""
    known = dict(store.read('outros', {}))
    row = dict(known.get(key) or {})
    if row.get('off') or skipped and not row.get('stay'):
        return False
    row['stay'] = 0 if skipped else row.get('stay', 0) + 1
    over = row['stay'] >= STAY
    known[key] = {'off': True} if over else row
    store.write('outros', known)
    return over
