"""Kaputte Links, ausgefallene Anbieter und die Reihenfolge der Folgen, ohne Kodi."""
import os
import sys
import tempfile
import types
import unittest

for name, k in (('xbmc', {'LOGINFO': 1, 'LOGWARNING': 2, 'LOGERROR': 3, 'log': lambda *a: None}), ('xbmcgui', {}), ('xbmcaddon', {}),
                ('xbmcvfs', {'translatePath': lambda p: os.path.join(tempfile.mkdtemp(), '')})):
    sys.modules[name] = types.ModuleType(name)
    sys.modules[name].__dict__.update(k)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'plugin.video.aska', 'resources', 'lib'))
from aska import health, intro, lists, loader, play, seasons, store  # noqa: E402

now = [10 ** 9]
intro.time = health.time = types.SimpleNamespace(time=lambda: now[0])


def src(name, path, is_dir=False):
    return {'name': name, 'path': path, 'dir': is_dir, 'ids': [name.lower()], 'quality': '', 'lang': ''}


def entry(key, *sources):
    return {'key': key, 'src': list(sources)}


def info(key, own, path=None, label=''):
    return {'key': key, 'path': path or own['path'], 'own': own['path'], 'source': own['name'], 'ids': own['ids'], 'label': label, 'tried': [],
            'episode': None, 'queue': [], 'resume': 0, 'folder': ''}


class Health(unittest.TestCase):
    def setUp(self):
        store.write('health', {})
        now[0] += 10 ** 7

    def test_five_failures_then_one_chance_a_day(self):
        a, b = src('A', 'a1'), src('B', 'b1')
        gone = [health.failed(info('m%d' % n, a, 'x%d' % n)) for n in range(5)]
        self.assertEqual(gone, [False] * 4 + [True])
        self.assertEqual(health.usable([a, b]), [b])
        self.assertEqual(health.usable([a]), [a])                       # nur dieser: bleibt erreichbar
        self.assertEqual([e['key'] for e in health.alive([entry('1', a), entry('2', a, b)])], ['2'])
        now[0] += health.DAY + 1
        self.assertFalse(health.off(a))                                 # neue Chance
        self.assertTrue(health.failed(info('m9', a, 'x9')))             # ein Fehler reicht
        self.assertTrue(health.off(a))
        now[0] += health.DAY + 1
        self.assertTrue(health.worked(info('m9', a, 'x10')))
        self.assertFalse(health.failed(info('m9', a, 'x9')))
        self.assertFalse(health.off(a))

    def test_success_in_between_and_single_title(self):
        a = src('A', 'a1')
        for n in range(4):
            health.failed(info('m%d' % n, a, 'x%d' % n))
        health.worked(info('gut', a, 'g'))
        for n in range(4):
            health.failed(info('m%d' % n, a, 'y%d' % n))
        self.assertFalse(health.off(a))
        health.worked(info('gut', a, 'g'))
        for n in range(20):   # ein Titel mit zwanzig kaputten Links
            health.failed(info('m1', a, 'z%d' % n))
        self.assertFalse(health.off(a))

    def test_links(self):
        a, rows = src('A', 'a1'), [{'file': f, 'label': f} for f in ('eins', 'zwei', 'drei')]
        health.failed(info('m', a, 'eins', 'eins'))
        self.assertEqual([r['file'] for r in health.order(rows)], ['zwei', 'drei'])
        for n in range(2):
            health.worked(info('m', a, 'drei', 'drei'))
        self.assertEqual([r['file'] for r in health.order(rows)], ['drei', 'zwei'])
        self.assertEqual(health.order(rows[:1]), rows[:1])              # alle kaputt: trotzdem zeigen
        now[0] += health.LINK + 1
        self.assertEqual(len(health.order(rows)), 3)
        health.hopeless('m')
        self.assertEqual(health.alive([entry('m', a), entry('n', a)]), [entry('n', a)])


def folder(label, path, **more):
    return dict({'label': label, 'file': path, 'filetype': 'directory'}, **more)


def file(label, path, **more):
    return dict({'label': label, 'file': path, 'filetype': 'file'}, **more)


TREE = {'a': [folder('Staffel 1', 'a1'), folder('Staffel 2', 'a2')], 'a1': [file('F1', 'a11'), file('F2', 'a12')], 'a2': [file('F1', 'a21')],
        'b': [folder('Season 1', 'b1'), folder('Season 2', 'b2')], 'b1': [file('F1', 'b11'), folder('F2', 'b12')], 'b2': [file('F1', 'b21')],
        'b12': [file('X', 'b12x'), file('Y', 'b12y')]}


class Weiter(unittest.TestCase):
    def setUp(self):
        store.write('health', {})
        loader.folder = TREE.get
        self.started = []
        self.entry = entry('s', src('A', 'a', True), src('B', 'b', True))
        play.store = types.SimpleNamespace(title=lambda key: self.entry)
        play._launch = lambda info: self.started.append(info) or True

    def test_next_season(self):
        first = seasons.episodes(seasons.tabs('a')[0])
        self.assertEqual([e['path'] for e in seasons.after('a', first[0])], ['a12'])
        self.assertEqual([e['path'] for e in seasons.after('a', first[1])], ['a21'])
        self.assertEqual(seasons.after('a', seasons.after('a', first[1])[0]), [])

    def test_other_vendor_same_episode(self):
        second = seasons.episodes(seasons.tabs('a')[0])[1]
        broken = dict(info('s', self.entry['src'][0], 'a12'), episode=second, resume=70)
        self.assertTrue(play.other(broken))
        self.assertEqual([self.started[0][k] for k in ('source', 'path', 'resume')], ['B', 'b12x', 70])
        self.assertTrue(play.other(self.started[0]))
        self.assertEqual(self.started[1]['path'], 'b12y')
        self.assertFalse(play.other(self.started[1]))                              # nichts mehr übrig, keine Schleife

    def test_somebody_else_started(self):
        second = seasons.episodes(seasons.tabs('a')[0])[1]
        self.assertFalse(play.other(dict(info('s', self.entry['src'][0], 'a12'), episode=second), lambda: False))
        self.assertEqual(self.started, [])

    def test_follow(self):
        rows = seasons.episodes(seasons.tabs('b')[0])
        self.assertTrue(play.follow(dict(info('s', self.entry['src'][1], 'b11', 'Y'), queue=rows[1:], episode=rows[0])))
        self.assertEqual((self.started[0]['source'], self.started[0]['path']), ('B', 'b12y'))   # derselbe Server wie bei der Folge davor

    def test_only_one_episode_broken(self):
        rows = [dict(season=1, number=n, tab='Staffel 1', path='a1%d' % n, dir=False) for n in (1, 2, 3)]
        self.assertTrue(play.other(dict(info('s', self.entry['src'][0], 'a12'), episode=rows[1], queue=rows[2:])))
        spare = dict(self.started[0], queue=[dict(rows[2], path='b13')])   # lief ersatzweise bei B
        self.assertEqual(spare['source'], 'B')
        self.assertTrue(play.follow(spare))
        self.assertEqual((self.started[1]['source'], self.started[1]['path']), ('A', 'a13'))   # danach wieder beim gewohnten Anbieter
        self.assertFalse(self.started[1].get('usual'))


class Intro(unittest.TestCase):
    def test_learn(self):
        store.write('intros', {})
        self.assertEqual(intro.length('s1'), 0)
        store.write('intros', {'a1': 75, 'a2': 85})
        intro.tidy()
        self.assertEqual((intro.length('a1'), intro.length('a2')), (0, 0))
        store.write('intros', {'a1': 85})
        intro.tidy()                                      # nur einmal
        self.assertEqual(intro.length('a1'), 85)
        early = intro.Learner('s2')
        early.jump(100, 190)
        self.assertFalse(early.done(False))
        self.assertTrue(early.done(False, True))         # sofort danach aufgehört
        self.assertEqual(intro.length('s2'), 90)
        self.assertTrue(early.over)                      # selbst übersprungen: kein Knopf mehr in dieser Folge
        later = intro.Learner('s2')
        later.done(False)
        self.assertFalse(later.over)
        later.jump(10, 40)
        later.done(False, True)
        self.assertFalse(later.over)                     # nur ein Stück vorgespult: Knopf bleibt
        later.done(True)
        self.assertTrue(later.over)

    def test_where_it_really_lands(self):
        store.write('intros', {})

        def watch(one, at, seconds, calm=True):
            for _ in range(int(seconds * 5)):
                one.look(at, calm)
                self.assertFalse(one.done(False))
                at, now[0] = at + .2, now[0] + .2
            return at

        def skip(*jumps, start=100.0, button=False, more=3, wait=0):
            """jumps: (gewollt, wirklich)"""
            one, at = intro.Learner('s1'), start
            if button:
                one.restart()
            for wanted, real in jumps:
                one.jump(at, at + wanted)
                if wait:
                    watch(one, at, wait, False)          # lädt noch
                at = watch(one, at + real, more)
            for _ in range(int(intro.REST * 5) + 5):
                one.look(at, True)
                at, now[0] = at + .2, now[0] + .2
            return one.done(False)

        self.assertFalse(skip((600, 600)))               # weit vorgespult: kein Intro
        self.assertFalse(skip((-10, -12)))
        self.assertTrue(skip((30, 34), (30, 33)))        # Kodi landet weiter, dazwischen 3 s geschaut
        self.assertAlmostEqual(intro.length('s1'), 34 + 3 + 33, delta=.3)
        store.write('intros', {'s1': 80})
        self.assertFalse(skip((60, 60)))                 # Vorspulen ohne Knopf ändert nichts mehr
        self.assertFalse(skip((80, 80), button=True))    # passt schon
        self.assertEqual(intro.length('s1'), 80)
        self.assertTrue(skip((80, 80), (10, 14), button=True))
        self.assertAlmostEqual(intro.length('s1'), 97, delta=.3)
        self.assertTrue(skip((97, 97), (-10, -14), button=True, wait=4))
        self.assertAlmostEqual(intro.length('s1'), 97 + 3 - 14, delta=.3)
        store.write('intros', {'s1': 80})
        self.assertFalse(skip((80, 80), (-10, 0), button=True, more=5))          # verschluckter Tastendruck zählt nicht
        self.assertTrue(skip((80, 80), (-20, 0), (-20, -20), button=True, more=5))
        self.assertAlmostEqual(intro.length('s1'), 80 + 5 + 5 - 20, delta=.3)
        slow = intro.Learner('s1')                       # sechs Sekunden steht alles, dann kommt das Bild
        slow.restart()
        slow.jump(100, 180)
        slow.done(False)
        for at in [100] * 30 + [183 + n * .2 for n in range(10)]:
            slow.look(at, True)
            now[0] += .2
        self.assertEqual((slow.end, slow.target), (183, None))
        for real in (91, 99, 94.8):                      # meldet erst das Ziel, dann die echte Stelle
            quick = intro.Learner('s1')
            quick.jump(105 if real < 95 else 85, 95)
            for at in [95, 95] + [real] * 8:             # Pause: die Zeit steht
                now[0] += .15
                quick.look(at, True)
            self.assertEqual((quick.end, quick.target), (real, None))
        one = intro.Learner('s1')                        # vor dem Knopf gespult: gehört nicht dazu
        one.jump(10, 40)
        one.restart()
        one.jump(45, 125)
        self.assertEqual(one.start, 45)


class Ausblenden(unittest.TestCase):
    def test_hidden(self):
        store.write('health', {})
        rows = [entry('m1', src('A', 'a')), entry('m2', src('A', 'b'))]
        for e in rows:
            e.update(title=e['key'], area='movies', year=0, art={})
        self.assertTrue(store.toggle_hidden(rows[0]))
        self.assertEqual(lists.lively(rows), rows[1:])
        store.write('history', {k: {'title': {'key': k, 'title': k, 'area': 'movies'}, 'at': 1, 'path': 'x'} for k in ('m1', 'm2')})
        self.assertEqual([r['title']['key'] for r in lists.continue_rows(('movies',))], ['m2'])
        self.assertFalse(store.toggle_hidden(rows[0]))
        self.assertEqual(lists.shown(rows), rows)


    def test_unique(self):
        def one(title, year=0, poster='', area='series'):
            return {'key': title + str(year), 'title': title, 'year': year, 'area': area, 'art': {'poster': poster}, 'src': []}
        pick = lambda *rows: [e['key'] for e in lists.unique(list(rows))]
        long = 'https://%s/t/p/w500/kqjL17yufvn9OVLyXYpvtyrFfak.jpg'
        self.assertEqual(pick(one('Dark', 2017), one('Dark', 2020), one('Dark'), one('Dark - Staffel 3'), one('Dark S02E05'), one('Dark Matter')), ['Dark2017', 'Dark Matter0'])
        self.assertEqual(pick(one('Dune', 1984, area='movies'), one('Dune', 2021, area='movies'), one('Dune', 2020, area='movies')), ['Dune1984', 'Dune2021'])
        self.assertEqual(pick(one('Titan', 0, long % 'a'), one('Titan Final', 0, long % 'b'), one('Anders', 0, long % 'a')), ['Titan0', 'Anders0'])
        self.assertEqual(pick(one('Saw', 0, 'http://x/no_cover.jpg', 'movies'), one('Saw 2', 0, 'http://x/no_cover.jpg', 'movies')), ['Saw0', 'Saw 20'])
        self.assertEqual(pick(one('Staffel 9'), one('Season 1'), one('24'), one('1x1')), ['Staffel 90', 'Season 10', '240', '1x10'])
        store.write('hidden', {})
        store.toggle_hidden(one('Dark', 2017))                          # der Zwilling rückt nicht nach
        self.assertEqual([e['key'] for e in lists.lively([one('Dark', 2020), one('Dune')])], ['Dune0'])
        store.write('hidden', {})


if __name__ == '__main__':
    unittest.main()
