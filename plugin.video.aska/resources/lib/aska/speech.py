"""Sprache und Untertitel des laufenden Videos."""
import re

import xbmc
import xbmcgui

from . import loader

_GERMAN = re.compile(r'^(de|deu|ger|german|deutsch)\b', re.I)
_NAMES = {'de': 'Deutsch', 'en': 'Englisch', 'fr': 'Französisch', 'es': 'Spanisch', 'it': 'Italienisch', 'tr': 'Türkisch',
          'ja': 'Japanisch', 'ru': 'Russisch', 'pl': 'Polnisch', 'pt': 'Portugiesisch', 'ar': 'Arabisch', 'nl': 'Niederländisch'}


def german(streams):
    """Platz der deutschen Spur. None, wenn es keine gibt oder nichts zu wählen ist."""
    if len(streams) < 2:
        return None
    return next((n for n, name in enumerate(streams) if _GERMAN.match(name or '')), None)


def _state():
    for player in loader.rpc('Player.GetActivePlayers') or []:
        if player.get('type') == 'video':
            return loader.rpc('Player.GetProperties', playerid=player['playerid'],
                              properties=['currentaudiostream', 'audiostreams', 'currentsubtitle', 'subtitleenabled', 'subtitles']) or {}
    return {}


def current(name):
    return (_state().get('current' + name) or {}).get('index', -1)


def _label(stream, plain='Untertitel'):
    code = xbmc.convertLanguage(stream.get('language') or '', xbmc.ISO_639_1)
    name = _NAMES.get(code) or xbmc.convertLanguage(stream.get('language') or '', xbmc.ENGLISH_NAME) or '%s %d' % (plain, stream['index'] + 1)
    return name + (' (nur Schilder und Fremdsprache)' if stream.get('isforced') else ' (für Hörgeschädigte)' if stream.get('isimpaired') else '')


def tracks():
    """Untertitel und Tonspuren zur Auswahl auf dem Handy"""
    state = _state()
    order = lambda streams: sorted(streams or [], key=lambda s: not _GERMAN.match(s.get('language') or ''))
    now = (state.get('currentsubtitle') or {}).get('index', -1) if state.get('subtitleenabled') else -1
    return {'subtitles': [[s['index'], _label(s)] for s in order(state.get('subtitles'))], 'subtitle': now,
            'audio': [[s['index'], _label(s, 'Ton')] for s in order(state.get('audiostreams'))],
            'track': (state.get('currentaudiostream') or {}).get('index', -1)}


def choose_subtitles():
    state = _state()
    streams = state.get('subtitles') or []
    if not streams:
        return
    # Deutsch zuerst
    streams = sorted(streams, key=lambda s: not _GERMAN.match(s.get('language') or ''))
    now = (state.get('currentsubtitle') or {}).get('index') if state.get('subtitleenabled') else None
    line = next((n + 1 for n, s in enumerate(streams) if s['index'] == now), 0)
    line = xbmcgui.Dialog().select('Untertitel', ['Aus'] + [_label(s) for s in streams], preselect=line)
    if line < 0:
        return
    player = xbmc.Player()
    if line:
        player.setSubtitleStream(streams[line - 1]['index'])
    player.showSubtitles(line > 0)
