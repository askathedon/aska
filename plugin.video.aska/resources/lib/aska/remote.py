"""Aska auf dem Handy: ein kleiner Webserver im eigenen Netz.

Er läuft im Dienst, sobald in den Einstellungen „Handy verbinden“ geöffnet wurde. Nur wer den QR-Code gescannt hat, kennt
den Schlüssel in der Adresse. Alles, was das Handy zeigt, kommt aus derselben Sammlung wie auf dem Fernseher."""
import collections
import hashlib
import hmac
import http.server
import ipaddress
import json
import os
import secrets
import socket
import socketserver
import ssl
import struct
import threading
import time
import urllib.parse
import zlib

import xbmc
import xbmcgui
import xbmcvfs

from . import asking, health, library, lists, loader, play, seasons, secure, speech, store, voice
from . import titles as T

PORT = 8765
SAFE = 8775         # dasselbe mit https, siehe secure.py
PAGE = 60           # Titel je Nachladen
KEEP = 600          # so lange gelten gelesene Staffeln und Folgen
IMAGES = 4          # so viele Bilder gleichzeitig, der Fernseher soll flüssig bleiben
FILES = {'': ('index.html', 'text/html; charset=utf-8'), 'app.webmanifest': ('app.webmanifest', 'application/manifest+json'),
         'icon.png': ('icon.png', 'image/png'), 'aska-400.woff2': ('aska-400.woff2', 'font/woff2'),
         'aska-600.woff2': ('aska-600.woff2', 'font/woff2'), 'aska-700.woff2': ('aska-700.woff2', 'font/woff2')}
GROUPS = {'movies': ('movies',), 'series': ('series',), 'anime': ('anime_series', 'anime_movies')}
KINDS = {'movies': 'Film', 'series': 'Serie', 'anime_movies': 'Anime-Film', 'anime_series': 'Anime'}


# Zugang ---------------------------------------------------------------------------------
def settings():
    return store.read('phone', {})


def enable():
    """Schaltet die Handysteuerung ein. -> Schlüssel"""
    data = settings()
    if not data.get('token') or not data.get('on'):
        data = {'on': True, 'token': secrets.token_hex(8)}
        store.write('phone', data)
    return data['token']


def disable():
    store.write('phone', {'on': False})   # ohne Schlüssel: Beim nächsten Mal gibt es einen neuen


def own_address():
    """Adresse dieses Geräts im eigenen Netz. Es wird nichts gesendet."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(('9.9.9.9', 53))
        found = probe.getsockname()[0]
    except OSError:
        found = xbmc.getIPAddress()
    finally:
        probe.close()
    return '' if found.startswith('127.') or found == '0.0.0.0' else found


def qr_image(text):
    """Zeichnet den Code als PNG. -> Dateiname"""
    from . import qrcodegen
    code = qrcodegen.QrCode.encode_text(text, qrcodegen.QrCode.Ecc.MEDIUM)
    scale, border = 12, 3
    size = (code.get_size() + 2 * border) * scale
    lines = []
    for y in range(-border, code.get_size() + border):
        line = b'\0' + b''.join((b'\0' if code.get_module(x, y) else b'\xff') * scale for x in range(-border, code.get_size() + border))
        lines.append(line * scale)
    chunk = lambda name, data: struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    data = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 0, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(b''.join(lines))) + chunk(b'IEND', b''))
    # Kodi merkt sich Bilder am Namen: neuer Inhalt, neuer Name
    name = 'qr_%s.png' % hashlib.md5(text.encode()).hexdigest()[:10]
    os.makedirs(store.PATH, exist_ok=True)
    for old in os.listdir(store.PATH):
        if old.startswith('qr_') and old != name:
            os.remove(os.path.join(store.PATH, old))
    path = os.path.join(store.PATH, name)
    with open(path, 'wb') as handle:
        handle.write(data)
    return path


# Bilder ---------------------------------------------------------------------------------
_urls, _slots, _guard = collections.OrderedDict(), threading.Semaphore(IMAGES), threading.Lock()


def image(url):
    """Das Handy bekommt nur Kennungen, geladen wird über den Bildspeicher von Kodi."""
    if not url:
        return ''
    code = hashlib.md5(url.encode('utf-8', 'replace')).hexdigest()[:16]
    with _guard:
        _urls[code] = url
        _urls.move_to_end(code)
        while len(_urls) > 20000:
            _urls.popitem(last=False)
    return code


def load_image(code):
    """-> Bilddaten oder None"""
    url = _urls.get(code)
    if not url:
        return None
    path = url if url.startswith('image://') else 'image://%s/' % urllib.parse.quote(url, safe='')
    with _slots:
        handle = xbmcvfs.File(path)
        try:
            return bytes(handle.readBytes()) or None
        finally:
            handle.close()


def image_type(data):
    return 'image/png' if data[:4] == b'\x89PNG' else 'image/webp' if data[8:12] == b'WEBP' else 'image/gif' if data[:3] == b'GIF' else 'image/jpeg'


# Inhalte --------------------------------------------------------------------------------
def card(entry):
    art = entry['art']
    return {'key': entry['key'], 'title': entry['title'], 'poster': image(art.get('poster') or art.get('landscape'))}


def wide(entry):
    art = entry['art']
    return image(art.get('fanart') or art.get('landscape') or art.get('poster'))


def is_series(entry):
    return entry['area'].endswith('series') and bool(entry['src']) and entry['src'][0]['dir']


def facts(entry):
    parts = [str(entry['year']) if entry['year'] else '', entry['mpaa'], lists.meta(entry)]
    return ' · '.join(p for p in parts if p)


class Pages:
    """Beantwortet, was das Handy wissen will."""

    def __init__(self):
        self.kept, self.lock, self.home = {}, threading.Lock(), (None, None)

    def start(self, args):
        window = loader.home()
        stamp = window.getProperty('aska.rev') + window.getProperty('aska.hist')
        if self.home[0] == stamp:
            return self.home[1]
        going = []
        for row in lists.continue_rows():
            entry, done = row['title'], row['pos'] / row['dur'] if row.get('pos') and row.get('dur') else 0
            going.append({'key': entry['key'], 'title': entry['title'], 'sub': lists.progress_text(row), 'image': wide(entry), 'done': round(done, 3)})
        hero = next(iter(lists.featured()), None)
        rows = []
        for name, found in [('Vorschläge für dich', lists.suggestions(limit=20))] + [
                (label, [e for area in GROUPS[group] for e in lists.shelf(area, 'new', '')[:20 // len(GROUPS[group])]])
                for label, group in (('Neue Filme', 'movies'), ('Neue Serien', 'series'), ('Neue Anime', 'anime'))] + [
                ('Favoriten', lists.get('favs')[1][:30])]:
            if found:
                rows.append({'name': name, 'items': [card(e) for e in found]})
        out = {'going': going, 'rows': rows, 'hero': hero and dict(card(hero), image=wide(hero), kind=KINDS[hero['area']], facts=facts(hero))}
        self.home = stamp, out
        return out

    def list(self, args):
        areas, genre, skip = GROUPS[args.get('group', 'movies')], args.get('genre', ''), int(args.get('skip', 0))
        names = {}
        for area in areas:
            for gid, label in lists.genres(area):
                names.setdefault(gid, label)
        size, more = PAGE // len(areas), False
        found = []
        for area in areas:
            rows = library.page(area, genre, limit=size, skip=skip)
            more = more or len(rows) == size
            found.append(lists.lively(rows))
        mixed = [e for n in range(size) for rows in found for e in rows[n:n + 1]]
        return {'genres': list(names.items()), 'items': [card(e) for e in mixed], 'next': skip + size if more else 0}

    def search(self, args):
        found = lists.search(args.get('q', '')[:60], 40)
        rows = [lists.unique(lists.shown(rows)) for rows in found.values()]
        query = T.norm(args.get('q', ''))
        mixed = sorted((e for n in range(40) for part in rows for e in part[n:n + 1]), key=lambda e: not T.norm(e['title']).startswith(query))
        return {'items': [card(e) for e in mixed[:60]]}

    def title(self, args):
        entry = store.title(args.get('key', ''))
        if not entry:
            return None
        usable = health.usable(entry['src'])
        saved = store.progress(entry['key']) or {}
        going = bool(saved.get('path')) and not saved.get('done')
        label = ''
        if going:
            code = lists.episode_code(saved.get('episode'))
            label = '%s %s' % (code, 'fortsetzen' if saved.get('pos') else 'abspielen') if code else 'Fortsetzen'
        names, counted = [], collections.Counter()
        for own in usable:
            name = ' · '.join(x for x in (own['name'], own['quality']) if x)
            counted[name] += 1
            names.append('%s %d' % (name, counted[name]) if counted[name] > 1 else name)
        at = next((n for n, own in enumerate(usable) if own['name'] == saved.get('source')), 0)
        return dict(card(entry), image=wide(entry), kind=KINDS[entry['area']], facts=facts(entry), plot=entry['plot'], cast=', '.join(entry['cast'][:4]),
                    series=is_series(entry), sources=names, source=at, fav=store.is_fav(entry['key']), going=label,
                    similar=[card(e) for e in lists.similar(entry, 9)])

    def keep(self, name, work):
        """Merkt sich Gelesenes kurz und liest dasselbe nie zweimal gleichzeitig."""
        with self.lock:
            for old in [k for k, v in self.kept.items() if v[1] and time.time() - v[1] > KEEP]:
                del self.kept[old]
            slot = self.kept.setdefault(name, [threading.Lock(), 0, None])
        with slot[0]:
            if not slot[2]:
                slot[1:] = time.time(), work()
            return slot[2] or []

    def tabs(self, key, source):
        entry = store.title(key)
        own = health.usable(entry['src'])[source]
        return entry, own, self.keep(own['path'], lambda: seasons.tabs(own['path']))

    def seasons(self, args):
        entry, _, tabs = self.tabs(args['key'], int(args.get('source', 0)))
        now = ((store.progress(entry['key']) or {}).get('episode') or {}).get('tab')
        return {'tabs': [t['label'] for t in tabs], 'tab': next((n for n, t in enumerate(tabs) if t['label'] == now), 0)}

    def rows(self, args):
        """-> (Titel, Anbieter, Folgen)"""
        entry, own, tabs = self.tabs(args['key'], int(args.get('source', 0)))
        tab = tabs[int(args.get('tab', 0))]
        return entry, own, self.keep(own['path'] + '\n' + tab['label'], lambda: seasons.episodes(tab))

    def episodes(self, args):
        entry, _, rows = self.rows(args)
        saved = store.progress(entry['key']) or {}
        out = []
        for row in rows:
            at, total = saved.get('seen', {}).get(row['id'], (0, 0))
            done = at / total if total else 0
            name = row['title'] if row['title'][:1].isdigit() else '%d. %s' % (row['number'], row['title'])
            sub = 'gesehen' if done >= .93 else 'noch ' + lists.runtime(total - at) if done else lists.runtime(row['runtime']) if row['runtime'] else ''
            out.append({'name': name, 'sub': sub, 'done': round(done, 3), 'image': image(row['thumb']) or wide(entry), 'now': (saved.get('episode') or {}).get('id') == row['id']})
        return {'items': out}


# Steuern --------------------------------------------------------------------------------
KEYS = {'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'ok': 'Select', 'back': 'Back'}


class Control:
    """Was das Handy auslöst. player: der Player des Dienstes, er weiß, was gerade läuft."""

    def __init__(self, player, pages):
        self.player, self.pages = player, pages
        self.job, self.wish, self.note = 0, None, (0, '')

    def say(self, text):
        self.note = self.note[0] + 1, text

    def tell(self, text, args):
        self.say(text)
        if args.get('spoken'):   # auf das Handy schaut dann niemand
            xbmcgui.Dialog().notification('Aska', text, xbmcgui.NOTIFICATION_INFO, 5000)

    # Starten
    def play(self, args):
        entry = store.title(args.get('key', ''))
        if not entry:
            return False
        self.job += 1
        self.wish = {'job': self.job, 'title': entry['title'], 'sub': '', 'image': wide(entry), 'at': time.time()}
        threading.Thread(target=self._play, args=(self.job, entry, args), daemon=True).start()
        return True

    def _play(self, job, entry, args):
        try:
            started = self._start(entry, args, lambda: self.clear(job))
        except Exception as error:   # das Add-on antwortet anders als erwartet
            loader.log('Start vom Handy: %r' % error, xbmc.LOGERROR)
            started = False
        if job == self.job:
            self.wish = None
            if not started:
                self.tell('Dazu funktioniert gerade kein Link.', args)

    def clear(self, job):
        """Beendet, was noch läuft, erst wenn der neue Link da ist. Sonst liefe es hinter dem neuen Titel weiter."""
        if job == self.job and self.player.isPlayingVideo():
            self.player.stop()
            for _ in range(40):
                xbmc.sleep(100)
                if not self.player.isPlaying() and not self.player.play_info:
                    break
        return job == self.job

    def _start(self, entry, args, free):
        saved = store.progress(entry['key']) or {}
        if args.get('season') or args.get('number'):
            names = [own['name'] for own in health.usable(entry['src'])]
            source = names.index(saved['source']) if saved.get('source') in names else 0
            _, _, tabs = self.pages.tabs(entry['key'], source)
            found = seasons.pick(tabs, args['season'], args['number'], (saved.get('episode') or {}).get('tab', ''))
            if not found:
                self.tell('Diese Folge finde ich nicht.', args)
                return True
            args = {'key': entry['key'], 'source': source, 'tab': found[0], 'episode': found[1]}
        if 'episode' in args:
            _, own, rows = self.pages.rows(args)
            at = int(args['episode'])
            self.wish['sub'] = lists.episode_code(rows[at])
            seen, total = saved.get('seen', {}).get(rows[at]['id'], (0, 0))
            return play.direct(entry, own, rows[at], rows[at + 1:at + 31], seen if total and seen / total < .93 else 0, free)
        if saved.get('path') and not saved.get('done') and not args.get('fresh'):
            self.wish['sub'] = lists.episode_code(saved.get('episode'))
            return play.resume(entry, saved, free)
        source = int(args.get('source', 0))
        if is_series(entry):
            _, own, rows = self.pages.rows(dict(args, tab=0))
            if not rows:
                return False
            self.wish['sub'] = lists.episode_code(rows[0])
            return play.direct(entry, own, rows[0], rows[1:31], 0, free)
        usable = health.usable(entry['src'])
        return play.direct(entry, usable[min(source, len(usable) - 1)], free=free)

    # Gesprochenes
    def find(self, said):
        """Welcher Titel ist gemeint? -> Titel oder None"""
        norms = voice.spellings(said['title'])
        if not norms:
            return None
        rows = [e for n in norms for part in lists.search(n, 20, close=False).values() for e in part]
        rows += [e for e in map(store.title, voice.similar(norms, library.names())) if e] if not any(voice.closeness(e['title'], norms) > .9 for e in rows) else []
        rows = {e['key']: e for e in lists.lively(rows)}
        wanted = {'film': 'movies', 'serie': 'series', 'anime': 'anime'}.get(said['kind'], '')

        def rate(entry):
            value = voice.closeness(entry['title'], norms)
            fits = wanted and wanted in entry['area'] or (said['season'] or said['episode']) and is_series(entry)
            return value + (.1 if fits else 0) + (.05 if store.progress(entry['key']) else 0) + (.02 if store.is_fav(entry['key']) else 0) + (.01 if is_series(entry) else 0)

        best = max(rows.values(), key=rate, default=None)
        return best if best and voice.closeness(best['title'], norms) >= .62 else None

    def spoken(self, args):
        """Ein Satz von Siri oder aus dem Suchfeld. -> Antwort zum Vorlesen"""
        said = voice.understand(args.get('text', '')[:200])
        what, player = said.get('do'), self.player
        running = player.isPlayingVideo()
        if what == 'last' or what == 'go' and not running:
            row = next(iter(lists.continue_rows()), None)
            if not row:
                return 'Es gibt gerade nichts zum Weiterschauen.'
            self.play({'key': row['title']['key'], 'spoken': True})
            return '%s geht weiter.' % row['title']['title']
        if what in ('louder', 'softer', 'home', 'off', 'stop'):
            self.do({'do': what})
            return {'louder': 'Lauter.', 'softer': 'Leiser.', 'home': 'Startseite.', 'off': 'Tschüss.', 'stop': 'Beendet.'}[what]
        if what:
            if not running:
                return 'Es läuft gerade nichts.'
            if what in ('pause', 'go'):
                self.do({'do': 'pause', 'value': what == 'pause'})
                return 'Pause.' if what == 'pause' else 'Weiter gehts.'
            if what == 'jump':
                self.do({'do': 'seek', 'value': player.getTime() + said['by']})
                return 'Okay.'
            if not loader.home().getProperty('aska.now.' + what):
                return 'Es gibt keine nächste Folge.' if what == 'next' else 'Hier kenne ich kein Intro.'
            self.do({'do': what})
            return 'Nächste Folge.' if what == 'next' else 'Intro übersprungen.'
        if not said['title']:
            if not (said['season'] or said['episode']) or not running or not player.play_info:
                return 'Das habe ich nicht verstanden.'
            entry = store.title(player.play_info['key'])   # „Folge 5“ meint die Serie, die gerade läuft
        else:
            entry = self.find(said)
        if not entry:
            return '%s finde ich nicht.' % (said['title'][:1].upper() + said['title'][1:])
        series = is_series(entry)
        if not series and (said['season'] or said['episode']):
            return '%s ist keine Serie.' % entry['title']
        self.play({'key': entry['key'], 'spoken': True, 'season': said['season'], 'number': said['episode']})
        extra = ''.join(' %s %d' % (name, n) for name, n in (('Staffel', said['season']), ('Folge', said['episode'])) if n)
        return '%s%s startet.' % (entry['title'], extra)

    # Fernbedienung
    def do(self, args):
        what, value, player = args.get('do'), args.get('value'), self.player
        if what in KEYS:
            loader.rpc('Input.' + KEYS[what])
        elif what == 'home':
            loader.home().setProperty('aska.section', 'start')
            loader.rpc('Input.Home')
        elif what in ('louder', 'softer'):
            now = (loader.rpc('Application.GetProperties', properties=['volume']) or {}).get('volume', 100)
            loader.rpc('Application.SetVolume', volume=max(0, min(100, now + (5 if what == 'louder' else -5))))
        elif what == 'choose':
            if not player.asked.pick(int(value), args.get('label', '')):
                self.say('Das hat nicht geklappt.')
        elif what == 'fav':
            entry = store.title(args.get('key', ''))
            if entry:
                store.toggle_fav(entry)
                loader.bump_history()
        elif what == 'off':
            can = xbmc.getCondVisibility
            xbmc.executebuiltin('Powerdown' if can('System.CanPowerDown') else 'Suspend' if can('System.CanSuspend') else 'Quit')
        elif what == 'stop':
            if (self.wish or loader.home().getProperty('aska.play')) and xbmc.getCondVisibility(asking.OPEN):
                loader.rpc('Input.Back')   # die Frage nach dem Anbieter bliebe sonst offen
            self.job += 1   # auch, was gerade erst gesucht wird
            self.wish = None
            loader.home().clearProperty('aska.play')
            player.stop()
        elif player.isPlayingVideo():
            if what == 'pause':
                if bool(xbmc.getCondVisibility('Player.Paused')) != bool(value):
                    player.pause()
            elif what == 'seek':
                player.seekTime(max(0, min(float(value), player.getTotalTime() - 5)))
            elif what == 'intro':
                loader.home().setProperty('aska.now.go', '1')
            elif what in ('next', 'stay') and loader.home().getProperty('aska.now.outro'):
                loader.home().setProperty('aska.now.outro.go', what)
            elif what == 'next':
                threading.Thread(target=play.following, daemon=True).start()
            elif what == 'subtitle':
                if int(value) >= 0:
                    player.setSubtitleStream(int(value))
                player.showSubtitles(int(value) >= 0)
            elif what == 'audio':
                player.setAudioStream(int(value))
        return True

    def tracks(self, args):
        return speech.tracks()

    def state(self, args):
        """Was der Fernseher gerade macht. Das Handy fragt jede Sekunde."""
        out = {'note': self.note, 'playing': False, 'loading': False, 'volume': 0}
        wish, window, player = self.wish, loader.home(), self.player
        raw = window.getProperty('aska.play')
        if wish or raw:
            if not wish:
                info = json.loads(raw)
                entry = store.title(info['key'])
                wish = {'title': entry['title'], 'sub': lists.episode_code(info.get('episode')), 'image': wide(entry)} if entry else {'title': '', 'sub': '', 'image': ''}
            return dict(out, loading=True, ask=asking.choice(), title=wish['title'], sub=wish['sub'], image=wish['image'])
        try:
            if not player.isPlayingVideo():
                return out
            info = player.play_info
            entry = info and store.title(info['key'])
            out.update(playing=True, pos=round(player.getTime(), 1), length=round(player.getTotalTime(), 1), paused=bool(xbmc.getCondVisibility('Player.Paused')))
        except RuntimeError:   # genau jetzt zu Ende
            return out
        if entry:
            out.update(key=entry['key'], title=entry['title'], sub=window.getProperty('aska.now.sub'), image=wide(entry), series=bool(info.get('episode')))
        else:
            out.update(title=xbmc.getInfoLabel('VideoPlayer.Title') or 'Video', sub='', image='', series=False)
        out.update(intro=bool(window.getProperty('aska.now.intro')), next=bool(window.getProperty('aska.now.next')),
                   outro=bool(window.getProperty('aska.now.outro')))
        return out


# Server ---------------------------------------------------------------------------------
class Handler(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, timeout = 'Aska', '', 10
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def answer(self, code, data=b'', kind='application/json', keep=False):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'private, max-age=2592000, immutable' if keep else 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def route(self):
        """Prüft Netz und Schlüssel. -> (Pfad ohne Schlüssel, Angaben) oder None"""
        address = ipaddress.ip_address(self.client_address[0])
        address = getattr(address, 'ipv4_mapped', None) or address
        where = urllib.parse.urlsplit(self.path)
        parts = where.path.split('/', 2)
        given = parts[1] if len(parts) > 2 else ''
        if not (address.is_private or address.is_loopback) or not hmac.compare_digest(given.encode(), self.server.token.encode()):
            self.close_connection = True   # was noch in der Leitung steckt, gehört zu nichts
            self.answer(404)
            return None
        return parts[2], dict(urllib.parse.parse_qsl(where.query))

    def do_GET(self):
        found = self.route()
        if not found:
            return
        name, args = found
        if not name:   # ein Handy hat den Code geöffnet, das Fenster auf dem Fernseher kann zu
            loader.home().setProperty('aska.phone.seen', str(time.time()))
        if name in FILES:
            with open(os.path.join(store.addon_path(), 'resources', 'phone', FILES[name][0]), 'rb') as handle:
                self.answer(200, handle.read(), FILES[name][1], keep=name.endswith('.woff2'))
        elif name.startswith('image/'):
            data = load_image(name[6:])
            self.answer(200 if data else 404, data or b'', image_type(data or b''), keep=bool(data))
        else:
            self.run(self.server.reads.get(name), args)

    def do_POST(self):
        found = self.route()
        if not found:
            return
        size = int(self.headers.get('Content-Length') or 0)
        if size > 10000:
            self.close_connection = True
            return self.answer(413)
        self.run(self.server.writes.get(found[0]), json.loads(self.rfile.read(size) or b'{}'))
        loader.touched = time.time()

    def run(self, work, args):
        if not work:
            return self.answer(404)
        try:
            result = work(args)
        except Exception as error:
            loader.log('Handy, %s: %r' % (self.path.split('/', 2)[-1].split('?')[0], error), xbmc.LOGWARNING)
            return self.answer(500)
        if isinstance(result, str):   # zum Vorlesen
            return self.answer(200, result.encode('utf-8'), 'text/plain; charset=utf-8')
        self.answer(404 if result is None else 200, json.dumps(result, ensure_ascii=False).encode('utf-8'))


class SafeHandler(Handler):
    protocol_version = 'HTTP/1.1'      # Leitungen bleiben offen, sonst würde für jedes Bild neu verschlüsselt


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads, allow_reuse_address = True, True
    context = None

    def get_request(self):
        request, address = super().get_request()
        if self.context:   # begrüßt wird erst im eigenen Faden, ein stummes Gerät hält so niemanden auf
            request.settimeout(10)
            request = self.context.wrap_socket(request, server_side=True, do_handshake_on_connect=False)
        return request, address

    def handle_error(self, request, address):
        pass   # das Handy hat aufgelegt


class Remote:
    """Wird vom Dienst jede Sekunde gefragt, ob der Server laufen soll."""

    def __init__(self, player):
        self.player, self.server, self.tried, self.mark = player, None, 0, ''
        self.safe, self.safe_mark, self.until, self.checked = None, '', 0, 0
        self.keeper = secure.Keeper(own_address)

    def tick(self):
        data = settings()
        token = data.get('token', '') if data.get('on') else ''
        if self.server and self.server.token != token:
            self.stop()
        if token and not self.server and time.time() - self.tried > 5:
            self.tried = time.time()
            self.start(token)
        if self.server and loader.home().getProperty('aska.phone') != self.mark:
            loader.home().setProperty('aska.phone', self.mark)   # manche Add-ons löschen alles auf der Startseite
        if self.server:
            self.keeper.tick()
            self.keep_safe()

    def keep_safe(self):
        """Hält den Anschluss mit https bereit, sobald es ein Zertifikat gibt."""
        if time.time() - self.checked > 2:
            self.checked, data = time.time(), secure.state()
            until = data.get('until', 0) if secure.ready(data) else 0
            if until != self.until:
                self.until = until
                try:
                    if not until:
                        self.close_safe()
                    elif self.safe:
                        self.safe.context.load_cert_chain(secure.pem())   # gilt ab der nächsten Verbindung
                    else:
                        self.open_safe()
                except OSError as error:   # auch ssl.SSLError: Die Datei ist kaputt, dann eben eine neue
                    loader.log('Sichere Adresse: %r' % error, xbmc.LOGWARNING)
                    os.remove(secure.pem())
            self.safe_mark = '%d %s' % (self.safe.server_port, secure.host(data)) if self.safe else ''
        if loader.home().getProperty('aska.phone.safe') != self.safe_mark:
            loader.home().setProperty('aska.phone.safe', self.safe_mark)

    def open_safe(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(secure.pem())
        self.safe = self.listen(SAFE, SafeHandler)
        if self.safe:
            self.safe.context = context
            self.serve(self.safe, self.server)

    def close_safe(self):
        if self.safe:
            self.halt(self.safe)
            self.safe = None

    @staticmethod
    def listen(first, handler):
        for port in range(first, first + 5):
            try:
                return Server(('', port), handler)
            except OSError:
                continue
        loader.log('Handysteuerung: kein freier Anschluss', xbmc.LOGWARNING)
        return None

    @staticmethod
    def serve(server, like=None):
        if like:
            server.token, server.reads, server.writes = like.token, like.reads, like.writes
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .25}, daemon=True).start()

    @staticmethod
    def halt(server):
        server.token = secrets.token_hex(16)   # offene Leitungen kommen damit nicht mehr weiter
        server.shutdown()
        server.server_close()

    def safety(self, args):
        """Für das Handy: Wie steht es um die sichere Adresse? Der Code von DuckDNS geht nie zurück."""
        data, port = secure.state(), self.safe_mark.split(' ')[0]
        ready = bool(port and secure.ready(data))
        return {'name': data.get('name', ''), 'step': self.keeper.step, 'error': data.get('error', ''),
                'url': 'https://%s:%s/%s/' % (secure.host(data), port, self.server.token) if ready else ''}

    def set_safety(self, args):
        said = self.keeper.forget() if args.get('off') else self.keeper.setup(str(args.get('name', '')), str(args.get('code', '')))
        return dict(self.safety({}), said=said)

    def start(self, token):
        server = self.listen(PORT, Handler)
        if not server:
            return
        pages = Pages()
        control = Control(self.player, pages)
        self.player.tell = control.say
        server.token = token
        server.reads = {'start': pages.start, 'list': pages.list, 'search': pages.search, 'title': pages.title, 'seasons': pages.seasons,
                        'episodes': pages.episodes, 'state': control.state, 'tracks': control.tracks, 'sag': control.spoken, 'safety': self.safety}
        server.writes = {'play': control.play, 'do': control.do, 'sag': control.spoken, 'safety': self.set_safety}
        self.server, self.until, self.checked = server, 0, 0
        self.serve(server)
        self.mark = '%d %s' % (server.server_port, token[:4])
        loader.home().setProperty('aska.phone', self.mark)
        loader.log('Handysteuerung läuft, Anschluss %d' % server.server_port)

    def stop(self):
        if self.server:
            self.close_safe()
            self.halt(self.server)
            self.server, self.until, self.safe_mark = None, 0, ''
            loader.home().clearProperty('aska.phone')
            loader.home().clearProperty('aska.phone.safe')

    def end(self):
        self.keeper.stop.set()
        self.stop()
