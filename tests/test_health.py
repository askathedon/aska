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
        play._start = lambda entry, target, own, episode=None, queue=None, resume=0, before=None: self.started.append(
            (own['name'], target['path'], resume, len(queue or []), before)) or True

    def test_next_season(self):
        first = seasons.episodes(seasons.tabs('a')[0])
        self.assertEqual([e['path'] for e in seasons.after('a', first[0])], ['a12'])
        self.assertEqual([e['path'] for e in seasons.after('a', first[1])], ['a21'])
        self.assertEqual(seasons.after('a', seasons.after('a', first[1])[0]), [])

    def test_other_vendor_same_episode(self):
        second = seasons.episodes(seasons.tabs('a')[0])[1]
        broken = dict(info('s', self.entry['src'][0], 'a12'), episode=second, resume=70)
        self.assertTrue(play.other(broken))
        self.assertEqual(self.started[0][:3], ('B', 'b12x', 70))
        after = dict(broken, path='b12x', folder='b12', own='b', source='B', tried=self.started[0][4]['tried'] + [self.started[0][4]['path']])
        self.assertTrue(play.other(after))
        self.assertEqual(self.started[1][1], 'b12y')
        last = dict(after, path='b12y', tried=after['tried'] + ['b12x'])
        self.assertFalse(play.other(last))                              # nichts mehr übrig, keine Schleife

    def test_somebody_else_started(self):
        second = seasons.episodes(seasons.tabs('a')[0])[1]
        self.assertFalse(play.other(dict(info('s', self.entry['src'][0], 'a12'), episode=second), lambda: False))
        self.assertEqual(self.started, [])

    def test_follow(self):
        rows = seasons.episodes(seasons.tabs('b')[0])
        self.assertTrue(play.follow(dict(info('s', self.entry['src'][1], 'b11', 'Y'), queue=rows[1:], episode=rows[0])))
        self.assertEqual(self.started[0][:2], ('B', 'b12y'))            # derselbe Server wie bei der Folge davor


class Intro(unittest.TestCase):
    def test_learn(self):
        store.write('intros', {})
        self.assertEqual(intro.length('s1'), 0)
        store.write('intros', {'a1': 85, 'a2': 90})
        intro.tidy()
        self.assertEqual((intro.length('a1'), intro.length('a2')), (0, 90))
        store.write('intros', {'a1': 85})
        intro.tidy()                                      # nur einmal
        self.assertEqual(intro.length('a1'), 85)
        early = intro.Learner('s2')
        early.jump(90)
        self.assertFalse(early.done(False))
        self.assertTrue(early.done(False, True))         # sofort danach aufgehört
        self.assertEqual(intro.length('s2'), 90)

        def skip(*jumps, button=False):
            one = intro.Learner('s1')
            for jump in jumps:
                one.jump(jump)
                self.assertFalse(one.done(button))
                now[0] += 4
            now[0] += intro.REST
            return one.done(False)
        self.assertFalse(skip(600))                     # weit vorgespult: kein Intro
        self.assertFalse(skip(-10))
        self.assertTrue(skip(30, -10, button=True))
        self.assertEqual(intro.length('s1'), 20)
        self.assertFalse(skip(60))                      # Vorspulen ohne Knopf ändert nichts mehr
        self.assertFalse(skip(20, button=True))         # passt schon
        self.assertTrue(skip(20, 10, button=True))
        self.assertEqual(intro.length('s1'), 30)


class Ausblenden(unittest.TestCase):
    def test_hidden(self):
        store.write('health', {})
        rows = [entry('m1', src('A', 'a')), entry('m2', src('A', 'b'))]
        for e in rows:
            e['title'] = e['key']
        self.assertTrue(store.toggle_hidden(rows[0]))
        self.assertEqual(lists.lively(rows), rows[1:])
        store.write('history', {k: {'title': {'key': k, 'area': 'movies'}, 'at': 1, 'path': 'x'} for k in ('m1', 'm2')})
        self.assertEqual([r['title']['key'] for r in lists.continue_rows(('movies',))], ['m2'])
        self.assertFalse(store.toggle_hidden(rows[0]))
        self.assertEqual(lists.shown(rows), rows)


if __name__ == '__main__':
    unittest.main()
