import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'plugin.video.aska', 'resources', 'lib'))
from aska import titles as T, voice


class Voice(unittest.TestCase):
    def test_simple(self):
        for text, want in {'Pause.': 'pause', 'Weiter!': 'go', 'Hey Siri, nächste Folge': 'next', 'Intro überspringen': 'intro', 'Mach lauter': 'louder', 'mach bitte leiser': 'softer',
                           'Stopp': 'stop', 'Weiterschauen': 'last', 'Schalte den Fernseher aus': 'off', 'Pause auf dem Fernseher': 'pause', 'mach das Intro weg': None}.items():
            self.assertEqual(voice.understand(text).get('do'), want, text)

    def test_jump(self):
        for text, want in {'5 Minuten vor': 300, 'spule 30 Sekunden zurück': -30, 'zwei Minuten weiter': 120, 'eine Minute zurück': -60, 'Minute vor': 60}.items():
            self.assertEqual(voice.understand(text).get('by'), want, text)

    def test_titles(self):
        for text, want in {
                'Attack on Titan': ('attack on titan', 0, 0), 'Hey Siri, öffne Attack on Titan in Kodi': ('attack on titan', 0, 0),
                'Spiel Signal 9, Staffel 2 Folge 3': ('signal 9', 2, 3), 'Signal neun Folge drei': ('signal neun', 0, 3),
                'Mach die Serie Tiefer Wald an': ('tiefer wald', 0, 0), 'spiele die dritte Folge von Tiefer Wald': ('tiefer wald', 0, 3),
                'Ich möchte den Film Über Land schauen': ('über land', 0, 0), 'Attack on Titan weiterschauen': ('attack on titan', 0, 0),
                'Dark zweite Staffel dritte Folge': ('dark', 2, 3), 'Dark Staffel 2, 3. Folge': ('dark', 2, 3), 'Die Simpsons Staffel zehn': ('die simpsons', 10, 0), 'Folge 5': ('', 0, 5), 'starte Mord mit Aussicht auf dem Fernseher': ('mord mit aussicht', 0, 0),
                'Spiel mir das Lied vom Tod': ('das lied vom tod', 0, 0), 'Staffel 1 Folge 2 von Dark': ('dark', 1, 2), 'Stand an': ('stand an', 0, 0), '24': ('24', 0, 0)}.items():
            found = voice.understand(text)
            self.assertEqual((found.get('title'), found.get('season'), found.get('episode')), want, text)
        self.assertEqual(voice.understand('Mach die Serie Dark an')['kind'], 'serie')

    def test_close(self):
        near = lambda said, title: voice.closeness(title, voice.spellings(said))
        self.assertEqual(near('signal neun', 'Signal 9'), 1)
        self.assertGreater(near('die simpsons', 'Simpsons'), .99)
        self.assertGreater(near('das lied vom tod', 'Spiel mir das Lied vom Tod'), .62)
        self.assertGreater(near('ätäck on teiten', 'Attack on Titan'), .62)
        self.assertGreater(near('attack on titan', 'Attack on Titan (dub)'), .9)
        self.assertLess(near('wetter morgen', 'Tiefer Wald'), .62)
        rows = [('a', T.norm('Attack on Titan')), ('b', T.norm('Tiefer Wald')), ('c', 'x')]
        self.assertEqual(voice.similar(voice.spellings('atack on titan'), rows), ['a'])


unittest.main()
