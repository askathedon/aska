"""Startet den Hintergrundteil und zeigt dem Skin, wie weit er gekommen ist oder woran er scheitert."""
import traceback

import xbmc
import xbmcgui


def run():
    window = xbmcgui.Window(10000)
    window.clearProperty('aska.error')
    window.setProperty('aska.step', 'Helfer gestartet')
    try:
        from . import background
        window.setProperty('aska.step', 'Programmteile geladen')
        background.main(window)
    except Exception as error:
        xbmc.log('[Aska] ' + traceback.format_exc(), xbmc.LOGERROR)
        last = traceback.extract_tb(error.__traceback__)[-1]
        window.setProperty('aska.error', '%s: %s (%s, Zeile %s)' % (
            type(error).__name__, error, last.filename.replace('\\', '/').rsplit('/', 1)[-1], last.lineno))
