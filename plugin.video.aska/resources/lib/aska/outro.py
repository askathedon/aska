"""Wo der Abspann einer Serie beginnt. Aska erkennt ihn nicht, sondern lernt es, wenn jemand dort „Nächste Folge“ drückt."""
from . import store

SHORT, LONG = 10, 180   # Sekunden vor dem Ende: alles andere ist kein Abspann
WAIT = 5                # so lange füllt sich der Knopf, dann startet die nächste Folge
SAME = 8                # so nah an der gemerkten Stelle ist es dieselbe
STAY = 2                # so oft nacheinander „Abspann ansehen“, dann ist es für diese Serie vorbei


def length(key):
    """Sekunden vor dem Ende, 0: unbekannt"""
    return store.read('outros', {}).get(key, {}).get('rest', 0)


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
    if not row or skipped and not row.get('stay'):
        return False
    row['stay'] = 0 if skipped else row.get('stay', 0) + 1
    over = row['stay'] >= STAY
    if over:
        del known[key]
    else:
        known[key] = row
    store.write('outros', known)
    return over
