"""Tasten während der Wiedergabe: Hoch und Runter zeigen die Leiste, statt gleich zehn Minuten zu springen.
Links und Rechts springen immer zehn Sekunden, auch wenn man die Taste hält.

Kodi legt Tasten nur in einer Datei des Benutzers um, der Skin allein kann das nicht. Was beim zweiten und dritten
Druck passiert, steht in VideoOSD.xml."""
import os

import xbmc
import xbmcvfs

from . import loader, store

FILE = 'special://profile/keymaps/aska.xml'
_KEYS = '<up>OSD</up><down>OSD</down>'
TEXT = ('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Von Aska. Verschwindet, wenn ein anderer Skin eingestellt ist. -->\n<keymap><FullscreenVideo>'
        '<keyboard>%s<up mod="longpress">OSD</up></keyboard><remote>%s</remote><gamepad><dpadup>OSD</dpadup><dpaddown>OSD</dpaddown></gamepad>'
        '</FullscreenVideo></keymap>\n' % (_KEYS, _KEYS))

STEPS = 'videoplayer.seeksteps'
KODI = [-600, -300, -180, -60, -30, -10, 10, 30, 60, 180, 300, 600]   # wird beim Halten immer größer: in einer Sekunde am Ende der Folge
ASKA = [-10, 10]


def steps(wanted):
    """Stellt die Schritte beim Spulen um, aber nur von Kodis Vorgabe aus. Eigene Einstellungen bleiben."""
    now = (loader.rpc('Settings.GetSettingValue', setting=STEPS) or {}).get('value')
    if wanted and now == KODI:
        loader.rpc('Settings.SetSettingValue', setting=STEPS, value=ASKA)
        store.write('steps', {'set': True})
    elif not wanted and now == ASKA and store.read('steps', {}).get('set'):
        loader.rpc('Settings.SetSettingValue', setting=STEPS, value=KODI)


def check():
    """Passt die Datei an den eingestellten Skin an."""
    path, wanted = xbmcvfs.translatePath(FILE), xbmc.getSkinDir() == 'skin.aska'
    steps(wanted)
    try:
        text = ''
        if os.path.isfile(path):
            with open(path, encoding='utf-8') as handle:
                text = handle.read()
        if text == (TEXT if wanted else ''):
            return
        if wanted:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(TEXT)
        else:
            os.remove(path)
        xbmc.executebuiltin('Action(reloadkeymaps)')
    except OSError as error:
        loader.log('Tasten: %r' % error, xbmc.LOGERROR)
