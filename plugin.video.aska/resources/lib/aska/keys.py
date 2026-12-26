"""Tasten während der Wiedergabe: Hoch und Runter zeigen die Leiste, statt gleich zehn Minuten zu springen.

Kodi legt Tasten nur in einer Datei des Benutzers um, der Skin allein kann das nicht. Was beim zweiten und dritten
Druck passiert, steht in VideoOSD.xml."""
import os

import xbmc
import xbmcvfs

from . import loader

FILE = 'special://profile/keymaps/aska.xml'
_KEYS = '<up>OSD</up><down>OSD</down>'
TEXT = ('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Von Aska. Verschwindet, wenn ein anderer Skin eingestellt ist. -->\n<keymap><FullscreenVideo>'
        '<keyboard>%s<up mod="longpress">OSD</up></keyboard><remote>%s</remote><gamepad><dpadup>OSD</dpadup><dpaddown>OSD</dpaddown></gamepad>'
        '</FullscreenVideo></keymap>\n' % (_KEYS, _KEYS))


def check():
    """Passt die Datei an den eingestellten Skin an."""
    path, wanted = xbmcvfs.translatePath(FILE), xbmc.getSkinDir() == 'skin.aska'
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
