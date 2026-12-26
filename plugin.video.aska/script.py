import os
import sys

import xbmc
import xbmcgui

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', 'lib'))
if 'action=start' in sys.argv:   # vom Skin gerufen, wenn der Dienst nicht läuft: so wenig wie möglich laden
    from aska import start
    if not xbmcgui.Window(10000).getProperty('aska.ready'):
        start.run()
    sys.exit()

from aska import loader, play, setup, speech, store, switch, ui  # noqa: E402

SECTIONS = ('start', 'movies', 'series', 'anime', 'favs')


def go(target):
    """Folgt der Seitenleiste, bis ein Bereich der Startseite oder ein Kodi-Fenster erreicht ist."""
    while target:
        if target in SECTIONS:
            loader.home().setProperty('aska.section', target)
            return
        if target == 'search':
            target = ui.search()
        elif target == 'settings':
            target = ui.settings()
        else:
            xbmc.executebuiltin({'power': 'ActivateWindow(shutdownmenu)',
                                 'addons': 'ActivateWindow(addonbrowser)',
                                 'open': 'ActivateWindow(videos,"addons://sources/video/",return)',
                                 'kodi': 'ActivateWindow(settings)'}[target])
            return


def main():
    args = dict(a.split('=', 1) for a in sys.argv[1:] if '=' in a)
    action, key = args.get('action', ''), args.get('key', '')
    if action in ('search', 'settings'):
        go(action)
    elif action == 'detail' and key:
        go(ui.detail(key))
    elif action == 'letter':
        go(ui.letters(args.get('area', 'movies'), '#' if args.get('letter') == 'num' else args.get('letter', ''), args.get('genre', '')))
    elif action == 'continue' and key:
        saved = store.progress(key) or {}
        if not saved.get('path'):
            go(ui.detail(key))
        elif saved.get('episode') and store.title(key):   # die Seite der Serie wartet hinter dem Video
            go(ui.detail(key, going=True))
        else:
            play.carry_on(key)
    elif action == 'play' and key:
        entry = store.title(key)
        if entry and entry['area'] in ('movies', 'anime_movies'):
            play.movie(entry, resume=True)
        elif entry:
            go(ui.detail(key))
    elif action == 'fav' and key:
        entry = store.title(key)
        if entry:
            added = store.toggle_fav(entry)
            loader.bump_history()
            xbmcgui.Dialog().notification(entry['title'], 'Zu Favoriten hinzugefügt' if added else 'Aus Favoriten entfernt',
                                          xbmcgui.NOTIFICATION_INFO, 2500)
    elif action == 'away' and key:
        store.put_away(key)
        loader.bump_history()
    elif action == 'on':
        switch.turn_on()
    elif action == 'report':
        switch.show_report()
    elif action == 'add':
        if setup.add():
            loader.request_refresh()


def guarded():
    """Doppelklicks sollen kein zweites Fenster öffnen."""
    window = loader.home()
    if window.getProperty('aska.busy'):
        return
    window.setProperty('aska.busy', '1')
    try:
        main()
    finally:
        window.clearProperty('aska.busy')


if 'action=next' in sys.argv:   # hinter dem Player ist die Serienseite oft noch offen und hält die Sperre
    play.following()
elif 'action=subtitles' in sys.argv:
    speech.choose_subtitles()
else:
    guarded()
