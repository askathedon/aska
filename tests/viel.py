"""Wie schnell ist die Datenbank mit sehr vielen Titeln? python3 tests/viel.py 200000"""
import os, sys, random, tempfile, threading, time
from test_library import library, row, T
library.PATH = tempfile.mkdtemp(); N = int(sys.argv[1]); random.seed(1)
W = ['%s%s' % (a, b) for a in 'Blau Rot Still Fern Tief Hell Kalt Wild Alt Klar Grau Laut Sanft Hoch Leer Fremd Weit Schnell Dunkel Warm'.split() for b in 'ufer wald signal hafen berg turm fluss stern garten grenze insel nacht welle stadt tal feuer wind spur licht zeit'.split()]
db = library.Writer(); t = time.time(); slow = [0]; end = []
def reader():   # die Startseite liest, während geschrieben wird
    while not end:
        a = time.time(); library.page('series', limit=60); slow[0] = max(slow[0], time.time() - a); time.sleep(.05)
threading.Thread(target=reader).start()
for n in range(N):
    r = row('%s %s %d' % (random.choice(W), random.choice(W), n % 7), 'plugin://plugin.video.x/?a=show&id=%d&n=%s' % (n, 'x' * 60), random.sample(['Genre %d' % g for g in range(18)], 2), n % 100 / 10, 1950 + n % 75, plot=' '.join(random.choice(W) for _ in range(40)), art={'poster': 'https://bilder.example.org/p/%032x.jpg' % random.getrandbits(128)})
    db.add('series', r, 'A', 'A', 1, n % 5000, 'new' if n < 400 else '', n)
    if n % 24 == 23: db.save(1)
db.save(); end.append(1)
print('%d Titel: schreiben %.0f s (%.1f ms je Titel), Datei %.0f MB, Lesen beim Schreiben höchstens %.2f s' % (N, time.time() - t, (time.time() - t) / N * 1000, os.path.getsize(library._file()) / 1e6, slow[0]))
t = time.time(); db.summary(); print('Übersicht %.2f s' % (time.time() - t))
key = library.page('series', limit=1)[0]['key']
for name, work in (('Reihe', lambda: library.page('series')), ('Beste', lambda: library.page('series', order='top')), ('Zufall', lambda: library.page('series', order='random')), ('Genre', lambda: library.page('series', 'genre3')), ('Genre beste', lambda: library.page('series', 'genre3', order='top')),
                   ('Neu', lambda: library.shelf('series', 'new')), ('Titel', lambda: library.title('series', key)), ('Suche b', lambda: library.search('series', 'b', 60)), ('Suche blauw', lambda: library.search('series', 'blauw', 60)), ('Suche tief', lambda: library.search('series', 'ternen', 60, True)),
                   ('Buchstabe', lambda: library.page('series', letter='S', order='name', limit=210)), ('Buchstabe Genre', lambda: library.page('series', 'genre3', 'S', 'name', 210)), ('Buchstaben Genre', lambda: library.letters('series', 'genre3')), ('Ähnlich', lambda: library.similar('series', {'genre3', 'genre4'}, key, 15)), ('Übersicht', library.info)):
    t = time.time(); out = work(); print('%-18s %.3f s  %d' % (name, time.time() - t, len(out)))
