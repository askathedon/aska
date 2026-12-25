"""Hält die Titellisten aktuell und merkt sich, wo man aufgehört hat."""
import json
import threading
import time

import xbmc

from . import loader, store, switch

EVERY = 6 * 3600     # Quellen alle sechs Stunden neu lesen
START_WINDOW = 180   # so lange darf ein Add-on brauchen, bis das Video läuft
FINISHED = 0.93


class Player(xbmc.Player):
    """Merkt sich die Position aller Titel, die über Aska gestartet wurden."""

    def __init__(self):
        super().__init__()
        self.play_info = None
        self.position = self.duration = 0

    def onAVStarted(self):
        self.finish(False)
        window = loader.home()
        raw = window.getProperty('aska.play')
        window.clearProperty('aska.play')
        if not raw:
            return
        info = json.loads(raw)
        if time.time() - info['at'] > START_WINDOW:
            return
        self.play_info, self.position, self.duration = info, 0, 0
        if info.get('resume', 0) > 5:
            try:
                self.seekTime(info['resume'])
                self.position = info['resume']
            except RuntimeError:
                pass

    def tick(self):
        if self.play_info:
            try:
                if self.isPlayingVideo():
                    self.position, self.duration = self.getTime(), self.getTotalTime()
            except RuntimeError:
                pass

    def finish(self, ended):
        info, self.play_info = self.play_info, None
        if not info or not self.duration:
            return
        entry = store.title(info['key'])
        ended = ended or self.position / self.duration >= FINISHED
        if entry and (ended or self.position > 30):
            store.save_progress(entry, info, self.position, self.duration, ended)
            loader.bump_history()

    def onPlayBackStopped(self):
        self.finish(False)

    def onPlayBackEnded(self):
        self.finish(True)

    def onPlayBackError(self):
        self.finish(False)


class Monitor(xbmc.Monitor):
    wanted = True

    def onNotification(self, sender, method, data):
        if sender == store.ADDON_ID and method.endswith('refresh'):
            self.wanted = True


SECTIONS = ('start', 'movies', 'series', 'anime', 'favs')
NEEDED = ('alive', 'ready', 'section', 'sources', 'titles', 'rev', 'hist', 'anime')


def lost(window):
    """Welche Merkwerte fehlen? Manche Add-ons löschen alles auf der Startseite, auch Fremdes."""
    gone = [name for name in NEEDED if not window.getProperty('aska.' + name)]
    if 'section' not in gone and window.getProperty('aska.section') not in SECTIONS:
        gone.append('section=' + window.getProperty('aska.section'))
    return gone


def announce(window, section='start'):
    """Setzt alles, was der Skin vom Helfer wissen muss."""
    for name in ('movies', 'series', 'anime'):
        window.setProperty('aska.genre.' + name, 'all')
    if not window.getProperty('aska.anime'):
        window.setProperty('aska.anime', 'anime_series')
    if window.getProperty('aska.section') not in SECTIONS:
        window.setProperty('aska.section', section)
    loader.publish()
    loader.bump_history()
    window.setProperty('aska.ready', '1')


def main(window):
    """Läuft als Dienst oder vom Skin gestartet. Der zuletzt gestartete Lauf löst einen älteren ab."""
    me = '%d' % time.time_ns()
    window.setProperty('aska.alive', me)
    monitor, player = Monitor(), Player()
    announce(window)
    threading.Thread(target=switch.check, daemon=True).start()
    last = time.time()
    section, losses = 'start', 0
    store.write('losses', {})
    while not monitor.waitForAbort(1):
        alive = window.getProperty('aska.alive')
        if alive and alive != me:
            break
        gone = lost(window)
        if gone:
            loader.log('Merkwerte fehlten und werden neu gesetzt: ' + ' '.join(gone))
            losses += 1
            store.write('losses', {'count': losses, 'at': time.strftime('%H:%M:%S'), 'names': gone})
            window.setProperty('aska.alive', me)
            announce(window, section)
        section = window.getProperty('aska.section') or section
        window.setProperty('aska.beat', str(int(time.time())))
        player.tick()
        due = time.time() - last > EVERY and not player.isPlaying()
        if monitor.wanted or due:
            monitor.wanted, last = False, time.time()
            try:
                loader.refresh(monitor.abortRequested)
            except Exception as error:  # der Dienst muss weiterlaufen
                loader.log('Einlesen fehlgeschlagen: %r' % error, xbmc.LOGERROR)
    player.finish(False)
