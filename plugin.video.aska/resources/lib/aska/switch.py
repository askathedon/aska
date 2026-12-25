"""Schaltet Aska über einen Neustart von Kodi ein und stellt den alten Skin zurück, falls man nichts sieht."""
import os
import re

import xbmc
import xbmcgui
import xbmcvfs

from . import loader, renew, store

SKIN = 'skin.aska'
NORMAL = 'skin.estuary'
YES = 11             # Knopf „Ja“ in Kodis Rückfrage
SEE_SECONDS = 60
KEEP = re.compile(r'GL_(VENDOR|RENDERER|VERSION)|Running on|Starting Kodi|Kodi compiled|GUI format|load skin from|skin loaded'
                  r'|(error|fatal|warning) <[^>]*>.*(skin|shader|texture|font|gles|egl|gui|aska|memory)', re.I)
DROP = re.compile(r'GL_EXTENSIONS|https?://|plugin://(?!plugin\.video\.aska)', re.I)


def state(**changes):
    data = dict(store.read('switch', {}))
    if changes:
        data.update(changes)
        store.write('switch', data)
    return data


def _wait(test, seconds):
    monitor = xbmc.Monitor()
    for _ in range(int(seconds * 5)):
        if test():
            return True
        if monitor.waitForAbort(.2):
            return False
    return False


def _set(skin):
    """Stellt den Skin um, bestätigt Kodis Rückfrage und beendet Kodi. Der neue Skin lädt beim nächsten Start frisch."""
    loader.rpc('Settings.SetSettingValue', setting='lookandfeel.skin', value=skin)
    if not _wait(lambda: xbmc.getSkinDir() == skin and xbmc.getCondVisibility('Window.IsActive(yesnodialog)'), 60):
        loader.log('Skin-Wechsel zu %s nicht bestätigt' % skin, xbmc.LOGERROR)
        return False
    xbmc.executebuiltin('SendClick(10100,%d)' % YES)
    _wait(lambda: not xbmc.getCondVisibility('Window.IsActive(yesnodialog)'), 5)
    xbmc.Monitor().waitForAbort(1)
    xbmc.executebuiltin('Quit')
    return True


def installed():
    return xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % SKIN)


def turn_on():
    if not xbmcgui.Dialog().yesno('Aska einschalten?',
                                  'Der Bildschirm wird kurz schwarz und Kodi schließt sich.[CR]Öffne Kodi danach wieder, dann startet Aska.',
                                  nolabel='Später', yeslabel='Einschalten'):
        return False
    state(asked=True, seen=False, failed=False)
    if not _set(SKIN):
        xbmcgui.Dialog().ok('Aska', 'Das Einschalten hat nicht geklappt. Bitte versuche es noch einmal.')
        return False
    return True


def renew_skin(ask=True):
    """Bringt den Skin auf den Stand, der dem Helfer beiliegt."""
    if not renew.pending():
        return
    if ask and not xbmcgui.Dialog().yesno('Neuer Aska-Skin', 'Jetzt erneuern? Danach schließt sich Kodi.[CR]'
                                          'Öffne es dann einfach wieder.', nolabel='Später', yeslabel='Erneuern'):
        return
    bar = xbmcgui.DialogProgressBG()
    bar.create('Aska', 'Skin wird erneuert …')
    error = ''
    try:
        loader.log('Skin erneuert, %d Dateien geschrieben' % renew.run(bar.update))
    except Exception as problem:  # Kodi soll weiterlaufen, der alte Skin tut es ja noch
        error = '%s: %s' % (type(problem).__name__, problem)
        loader.log('Skin nicht erneuert: ' + error, xbmc.LOGERROR)
    finally:
        bar.close()
    if not ask:
        return
    if error:
        xbmcgui.Dialog().ok('Skin nicht erneuert', 'Bitte schick ein Foto davon:[CR]' + error.replace('[', '(').replace(']', ')'))
    else:
        xbmc.executebuiltin('Quit')


def report():
    """Kurzer Auszug aus Kodis Protokoll, der auf ein Foto passt."""
    lines = []
    for name in ('kodi.old.log', 'kodi.log'):
        path = xbmcvfs.translatePath('special://logpath/' + name)
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8', errors='replace') as handle:
            for line in handle:
                line = re.sub(r'^\S+ \S+ T:\d+\s+', '', line.strip())
                if KEEP.search(line) and not DROP.search(line) and line not in lines:
                    lines.append(line)
    return '[CR]'.join(line[:150].replace('[', '(').replace(']', ')') for line in lines[:12] + lines[12:][-18:]) or 'Keine Einträge gefunden.'


def show_report():
    xbmcgui.Dialog().textviewer('Aska-Diagnose: bitte fotografieren', report())


def check():
    """Läuft einmal nach jedem Start von Kodi oder einem Update des Helfers."""
    window = loader.home()
    version = xbmc.getInfoLabel('System.AddonVersion(%s)' % store.ADDON_ID)
    if window.getProperty('aska.checked') == version + xbmc.getSkinDir():
        return
    window.setProperty('aska.checked', version + xbmc.getSkinDir())
    free = 'Window.IsVisible(home)' if xbmc.getSkinDir() == SKIN else '!System.HasModalDialog + !Player.HasVideo'
    if not _wait(lambda: xbmc.getCondVisibility(free), 300):
        return
    now = state()
    if xbmc.getSkinDir() == SKIN:
        if now.get('seen'):
            renew_skin()
            return
        # „Nein“ ist vorausgewählt: Wer nichts sieht, kommt durch Warten oder blindes OK zurück
        if xbmcgui.Dialog().yesno('Aska', 'Siehst du dieses Fenster?[CR]Ohne Antwort stellt sich Kodi in einer Minute zurück.',
                                  nolabel='Nein', yeslabel='Ja', autoclose=SEE_SECONDS * 1000):
            state(seen=True, failed=False)
            renew_skin()
        elif not xbmc.Monitor().abortRequested():
            state(failed=True)
            _set(NORMAL)
        return
    renew_skin(ask=False)
    if now.get('failed') and not now.get('reported'):
        state(reported=True)
        show_report()
    elif installed() and not now.get('asked'):
        state(asked=True)
        turn_on()
