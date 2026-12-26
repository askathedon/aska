"""Bereitet die nächste Folge vor, während die laufende noch läuft.

Das Add-on löst seinen Link hier unsichtbar auf: Es bekommt dieselben Angaben wie von Kodi, nur landet das Ergebnis in der
Wiedergabeliste statt im Player. Fragt es dabei etwas, antwortet Aska. Läuft als eigenes Skript, damit nichts davon den Helfer trifft."""
import json
import os
import re
import runpy
import sys
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', 'lib'))
from aska import probe  # noqa: E402
from aska.asking import match  # noqa: E402
sys.path.pop(0)   # das Add-on soll nur seine eigenen Teile sehen

HOME = xbmcgui.Window(10000)


class Done(SystemExit):
    """Mehr braucht es vom Add-on nicht."""


def text(option):
    return re.sub(r'\[/?[A-Z][^\]]*\]', '', option.getLabel() if hasattr(option, 'getLabel') else str(option)).strip().lower()


def silence(addon, likes, found, asked):
    """Alles, was auf dem Bildschirm erscheinen oder etwas starten würde, bleibt hier stumm."""
    def resolved(handle, succeeded, listitem):
        if succeeded and listitem.getPath():
            found.append((listitem.getPath(), listitem))
        raise Done()

    def choose(options):
        names, like = [text(o) for o in options], likes.pop(0) if len(likes) > 1 else likes[0] if likes else ''
        same = match([(name, '') for name in names], like)
        pick = same if same is not None else next((n for n, name in enumerate(names) if like and like in name), 0) if names else -1
        if names:
            asked.setdefault('chosen', []).append(names[pick])
            asked['rows'] = names[:60]
        return pick

    class Dialog:
        def select(self, heading='', list=(), *args, **more):
            return choose(more.get('options', list))

        def contextmenu(self, list=()):
            return choose(list)

        def ok(self, *args, **more):
            return True

        def yesno(self, *args, **more):
            return False

        yesnocustom = textviewer = yesno

        def multiselect(self, *args, **more):
            return None

        def input(self, *args, **more):
            return ''

        numeric = browse = browseSingle = browseMultiple = colorpicker = input

        def notification(self, *args, **more):
            return None

        info = notification

    class Progress:
        def create(self, *args, **more):
            return None

        update = close = create

        def iscanceled(self):
            return False

        def isFinished(self):
            return False

    class Hidden:
        """Eigene Fenster des Add-ons: Ohne jemanden davor gibt es keine Antwort."""
        def __init__(self, *args, **more):
            raise Done()

    real_addon, real_player, real_builtin = xbmcaddon.Addon, xbmc.Player, xbmc.executebuiltin

    class Addon(real_addon):
        def __new__(cls, id=None, *args):
            return real_addon.__new__(cls, id or addon)

    class Player(real_player):
        def play(self, item='', listitem=None, *args, **more):
            if isinstance(item, str) and item and not item.startswith('plugin://'):
                found.append((item, listitem or xbmcgui.ListItem(path=item)))
            raise Done()

    def builtin(command, *args):
        if not re.match(r'\s*(?:ActivateWindow|ReplaceWindow|Container\.|Dialog\.|PlayMedia|Play|RunPlugin|Action|Notification|SetFocus|Quit|ReloadSkin)', command, re.I):
            real_builtin(command, *args)

    for name in dir(xbmcplugin):
        if callable(getattr(xbmcplugin, name)):
            setattr(xbmcplugin, name, lambda *args, **more: True)
    xbmcplugin.setResolvedUrl = resolved
    xbmcplugin.getSetting = lambda handle, id: Addon().getSetting(id)
    xbmcplugin.setSetting = lambda handle, id, value: Addon().setSetting(id, value)
    xbmcaddon.Addon, xbmc.Player, xbmc.executebuiltin = Addon, Player, builtin
    xbmcgui.Dialog, xbmcgui.DialogProgress, xbmcgui.DialogProgressBG = Dialog, Progress, Progress
    xbmcgui.WindowDialog = xbmcgui.WindowXMLDialog = xbmcgui.WindowXML = Hidden


def script(folder):
    """Das Skript, das Kodi für plugin://… starten würde"""
    for point in ET.parse(os.path.join(folder, 'addon.xml')).getroot().iter('extension'):
        if point.get('point') == 'xbmc.python.pluginsource':
            return os.path.join(folder, *point.get('library').split('/'))
    return ''


def resolve(path, likes, asked):
    """-> (Adresse, ListItem) oder None"""
    base, _, query = path.partition('?')
    addon, found = base.split('/')[2], []
    folder = xbmcvfs.translatePath(xbmcaddon.Addon(addon).getAddonInfo('path'))
    start = script(folder)
    silence(addon, [like.lower() for like in likes], found, asked)
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [os.path.dirname(start), folder] + [p for p in sys.path if os.path.abspath(p or '.') != here]
    sys.argv = [base, '987654', '?' + query if query else '', 'resume:false']
    try:
        runpy.run_path(start, run_name='__main__')
    except SystemExit:
        pass
    return found[0] if found else None


def main():
    job = json.loads(HOME.getProperty('aska.ahead') or '{}')
    if not job:
        return
    player, queue, answer = xbmc.Player(), xbmc.PlayList(xbmc.PLAYLIST_VIDEO), {'id': job['id'], 'ok': False}
    try:
        found = resolve(job['path'], job.get('like', []), answer)
        answer['why'] = '' if not job.get('check') else probe.dead(*found) if found else 'kein Link'
        # Inzwischen gestoppt oder etwas anderes gestartet? Dann gehört die Folge nicht mehr in die Liste
        if found and not answer['why'] and player.isPlayingVideo() and player.getPlayingFile() == job['file'] and HOME.getProperty('aska.ahead'):
            queue.clear()
            queue.add(*found)
            answer['ok'] = True
    except Exception as error:
        xbmc.log('[Aska] Nächste Folge vorbereiten: %r' % error, xbmc.LOGWARNING)
    HOME.setProperty('aska.ahead.done', json.dumps(answer))


main()
