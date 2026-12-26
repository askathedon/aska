"""Prüft einen Link, bevor er gebraucht wird: Kommt vom Server wirklich ein Video?

Liest nur den Anfang, mit denselben Mitteln wie Kodis Player. Was sich so nicht prüfen lässt, gilt als gut."""
import re

import xbmcvfs

START = 16384   # Bytes
_PAGE = re.compile(rb'\s*(?:\xef\xbb\xbf)?\s*(?:<!doctype html|<html|<head|<body|\{)', re.I)
_NOTE = re.compile(r'\b(trailer|download|abbrechen|cancel|einstellungen|settings|zur(ü|ue)ck|back)\b', re.I)
_FOREIGN = re.compile(r'\b(english|englisch|eng?|sub(bed|s)?|omu|omdu|ov|untertitel|jap(anese|anisch)?)\b', re.I)


def _headers(item):
    """Manche Add-ons geben die Angaben für den Server getrennt vom Link mit."""
    for name in ('manifest_headers', 'stream_headers', 'common_headers'):
        found = item.getProperty('inputstream.adaptive.' + name) if item else ''
        if found:
            return found
    return ''


def _begin(path):
    handle = xbmcvfs.File(path)
    try:
        return bytes(handle.readBytes(START))
    finally:
        handle.close()


def dead(path, item=None, depth=0):
    """-> Grund, warum der Link nicht geht, sonst ''"""
    if not path.lower().startswith(('http://', 'https://')):
        return ''
    address, _, extra = path.partition('|')
    extra = extra or _headers(item)
    data = _begin(address + ('|' + extra if extra else ''))
    if not data.strip():
        # Schickt ein Server die Länge nicht mit, liest Kodi hier nichts, der Player aber schon
        return '' if xbmcvfs.exists(address + ('|' + extra if extra else '')) else 'keine Antwort'
    if _PAGE.match(data):
        return 'kein Video'
    if data.lstrip(b'\xef\xbb\xbf \r\n').startswith(b'#EXTM3U') and depth < 2:
        rows = [r.strip() for r in data.decode('utf-8', 'replace').splitlines()]
        parts = [r for r in rows if r and not r.startswith('#')]
        if not parts and not any('URI=' in r for r in rows):
            return 'leere Liste'
        # Steht der Rest nur verkürzt da, kann er nach einer Weiterleitung woanders liegen: dann nicht raten
        if len(rows) > 1 and parts and parts[0].lower().startswith('http') and (parts[0] != rows[-1] or len(data) < START):
            return dead(parts[0] + ('|' + extra if extra else ''), None, depth + 1)
    return ''


def spare(rows, chosen, tried):
    """Welche anderen Zeilen einer Auswahl kommen infrage? Nur dieselbe Sprache, keine Trailer."""
    foreign = bool(_FOREIGN.search(chosen))
    return [r for r in rows if r and r not in tried and not _NOTE.search(r) and bool(_FOREIGN.search(r)) == foreign]
