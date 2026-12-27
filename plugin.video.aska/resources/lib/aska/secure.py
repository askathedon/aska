"""Eine sichere Adresse (https) für die Handy-Seite, damit auch Safari sie ohne Umstellen öffnet.

Der Name kommt von DuckDNS und zeigt auf die Nummer des Fernsehers im eigenen Netz. Das Zertifikat kommt von Let's Encrypt,
bestätigt wird es über einen Eintrag beim Namen (ACME, dns-01). Von außen muss dafür nichts erreichbar sein.
Alles hier ist reines Python, weil Kodi auf Android keine Zusatzpakete für Zertifikate mitbringt."""
import base64
import calendar
import hashlib
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import xbmc
import xbmcvfs

from . import loader, store

DIRECTORY = 'https://acme-v02.api.letsencrypt.org/directory'
DUCK = 'https://www.duckdns.org/update'
ZONE = '.duckdns.org'
WAITS = (40, 90, 180)                       # so lange darf der Eintrag brauchen, bis ihn alle sehen, je Versuch
PAUSES = (3600, 6 * 3600, 24 * 3600)        # nach einem Fehlschlag, damit Let's Encrypt nicht sperrt


# Schlüssel (Kurve P-256) ----------------------------------------------------------------
_P = 2 ** 256 - 2 ** 224 + 2 ** 192 + 2 ** 96 - 1
_N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
_G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
      0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _double(point):
    x, y, z = point
    if not z:
        return point
    delta, gamma = z * z % _P, y * y % _P
    beta, alpha = x * gamma % _P, 3 * (x - delta) * (x + delta) % _P
    left = (alpha * alpha - 8 * beta) % _P
    return left, (alpha * (4 * beta - left) - 8 * gamma * gamma) % _P, ((y + z) ** 2 - gamma - delta) % _P


def _plus(one, two):
    if not one[2]:
        return two
    if not two[2]:
        return one
    (x1, y1, z1), (x2, y2, z2) = one, two
    q1, q2 = z1 * z1 % _P, z2 * z2 % _P
    u1, u2, s1, s2 = x1 * q2 % _P, x2 * q1 % _P, y1 * z2 * q2 % _P, y2 * z1 * q1 % _P
    if u1 == u2:
        return _double(one) if s1 == s2 else (1, 1, 0)
    h, r = (u2 - u1) % _P, (s2 - s1) % _P
    h2 = h * h % _P
    h3, v = h * h2 % _P, u1 * h2 % _P
    x = (r * r - h3 - 2 * v) % _P
    return x, (r * (v - x) - s1 * h3) % _P, h * z1 * z2 % _P


def _public(key):
    """-> Punkt (x, y) zu einem geheimen Schlüssel"""
    found, step = (1, 1, 0), (_G[0], _G[1], 1)
    for bit in range(256):
        added = _plus(found, step)
        if key >> bit & 1:
            found = added
        step = _double(step)
    back = pow(found[2], -1, _P)
    return found[0] * back * back % _P, found[1] * back * back * back % _P


def new_key():
    return 1 + secrets.randbelow(_N - 1)


def sign(key, data):
    """-> (r, s)"""
    digest = int.from_bytes(hashlib.sha256(data).digest(), 'big')
    while True:
        once = new_key()
        r = _public(once)[0] % _N
        s = pow(once, -1, _N) * (digest + r * key) % _N
        if r and s:
            return r, s


# Dateiformate (DER) ---------------------------------------------------------------------
def _der(tag, *parts):
    body = b''.join(parts)
    size = len(body)
    length = bytes([size]) if size < 128 else (lambda raw: bytes([128 + len(raw)]) + raw)(size.to_bytes((size.bit_length() + 7) // 8, 'big'))
    return bytes([tag]) + length + body


def _int(value):
    return _der(2, value.to_bytes(value.bit_length() // 8 + 1, 'big'))


_EC = _der(0x30, bytes.fromhex('06072a8648ce3d0201'), bytes.fromhex('06082a8648ce3d030107'))   # Schlüssel auf P-256
_ECDSA = _der(0x30, bytes.fromhex('06082a8648ce3d040302'))                                      # unterschrieben mit SHA-256


def _point(key):
    x, y = _public(key)
    return _der(3, b'\0\4' + x.to_bytes(32, 'big') + y.to_bytes(32, 'big'))


def request(key, host):
    """Antrag für ein Zertifikat (CSR)"""
    names = _der(0x30, _der(0x82, host.encode()))
    wish = _der(0x30, _der(0x30, bytes.fromhex('0603551d11'), _der(4, names)))
    extra = _der(0xa0, _der(0x30, bytes.fromhex('06092a864886f70d01090e'), _der(0x31, wish)))
    info = _der(0x30, _int(0), _der(0x30), _der(0x30, _EC, _point(key)), extra)
    r, s = sign(key, info)
    return _der(0x30, info, _ECDSA, _der(3, b'\0', _der(0x30, _int(r), _int(s))))


def key_file(key):
    body = _der(0x30, _int(1), _der(4, key.to_bytes(32, 'big')), _der(0xa0, bytes.fromhex('06082a8648ce3d030107')), _der(0xa1, _point(key)))
    text = base64.b64encode(body).decode()
    return '-----BEGIN EC PRIVATE KEY-----\n%s\n-----END EC PRIVATE KEY-----\n' % '\n'.join(text[i:i + 64] for i in range(0, len(text), 64))


def _read(data, at=0):
    """-> (Art, Anfang des Inhalts, Ende)"""
    size, start = data[at + 1], at + 2
    if size > 127:
        start += size - 128
        size = int.from_bytes(data[at + 2:start], 'big')
    return data[at], start, start + size


def validity(chain):
    """-> (gültig ab, gültig bis) des ersten Zertifikats"""
    data = ssl.PEM_cert_to_DER_cert(chain[:chain.index('-----END CERTIFICATE-----') + 25])
    at = _read(data, _read(data)[1])[1]
    if data[at] == 0xa0:          # Version
        at = _read(data, at)[2]
    for _ in range(3):            # Nummer, Verfahren, Aussteller
        at = _read(data, at)[2]
    at, found = _read(data, at)[1], []
    for _ in range(2):
        kind, start, at = _read(data, at)
        text = data[start:at].decode()
        found.append(calendar.timegm(time.strptime(text if kind == 0x18 else '20' + text, '%Y%m%d%H%M%SZ')))
    return tuple(found)


# Netz -----------------------------------------------------------------------------------
class Trouble(Exception):
    """Mit einem Satz, den man zeigen kann. soon: Es liegt nur am Netz, gleich noch einmal versuchen"""

    def __init__(self, text, soon=False):
        super().__init__(text)
        self.soon = soon


def _trust():
    """Prüft wie üblich, nimmt aber die Liste von Kodi dazu: Python findet auf Android sonst keine."""
    context = ssl.create_default_context()
    try:
        context.load_verify_locations(xbmcvfs.translatePath('special://xbmc/system/certs/cacert.pem'))
    except OSError:
        pass
    return context


def _open(url, data=None, kind=None, method=None):
    """-> (Antwort, Kopfzeilen). Auch Absagen kommen als Antwort zurück."""
    headers = {'User-Agent': 'acme-client'}
    if kind:
        headers['Content-Type'] = kind
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=20, context=_trust()) as answer:
            return answer.read(), answer.headers
    except urllib.error.HTTPError as error:
        return error.read(), error.headers


def duck(name, code, **args):
    """Ändert einen Eintrag beim Namen."""
    try:
        said = _open(DUCK + '?' + urllib.parse.urlencode(dict(args, domains=name, token=code)))[0]
    except OSError:
        raise Trouble('DuckDNS antwortet gerade nicht.', True) from None     # ohne die Adresse, darin steht der Code
    if said[:2] == b'KO':
        raise Trouble('Name oder Code stimmt nicht.')
    if said[:2] != b'OK':
        raise Trouble('DuckDNS antwortet gerade nicht.', True)


_b64 = lambda data: base64.urlsafe_b64encode(data).rstrip(b'=').decode()


class Acme:
    """Das Gespräch mit Let's Encrypt"""

    def __init__(self, key):
        self.key, self.account, self.nonce = key, None, None
        x, y = _public(key)
        self.jwk = {'crv': 'P-256', 'kty': 'EC', 'x': _b64(x.to_bytes(32, 'big')), 'y': _b64(y.to_bytes(32, 'big'))}
        self.thumb = _b64(hashlib.sha256(json.dumps(self.jwk, sort_keys=True, separators=(',', ':')).encode()).digest())
        self.where = json.loads(_open(DIRECTORY)[0])
        self.account = self.post(self.where['newAccount'], {'termsOfServiceAgreed': True})[1]['Location']

    def post(self, url, body=None, tries=4):
        """-> (Antwort, Kopfzeilen); ohne body wird nur gelesen"""
        nonce = self.nonce or _open(self.where['newNonce'], method='HEAD')[1]['Replay-Nonce']
        head = {'alg': 'ES256', 'nonce': nonce, 'url': url}
        head.update({'kid': self.account} if self.account else {'jwk': self.jwk})
        first, second = _b64(json.dumps(head).encode()), '' if body is None else _b64(json.dumps(body).encode())
        r, s = sign(self.key, ('%s.%s' % (first, second)).encode())
        data, headers = _open(url, json.dumps({'protected': first, 'payload': second, 'signature': _b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}).encode(),
                              'application/jose+json')
        self.nonce = headers.get('Replay-Nonce')
        if 'problem' in (headers.get('Content-Type') or ''):
            error = json.loads(data)
            if error.get('type', '').endswith(':badNonce') and tries:
                return self.post(url, body, tries - 1)
            loader.log('Zertifikat: %s %s' % (error.get('type'), error.get('detail')), xbmc.LOGWARNING)
            raise Trouble('Let’s Encrypt bremst gerade.' if error.get('type', '').endswith(':rateLimited') else 'Let’s Encrypt hat abgelehnt.')
        return data, headers

    def until(self, url, good, rest, stop):
        """Fragt nach, bis der Stand passt."""
        for _ in range(40):
            now = json.loads(self.post(url)[0])
            if now['status'] in good:
                return now
            if now['status'] == 'invalid':
                loader.log('Zertifikat: %s' % json.dumps([c.get('error') for c in now.get('challenges', [])] or now.get('error'))[:600], xbmc.LOGWARNING)
                raise Trouble('Der Name ließ sich nicht bestätigen.')
            rest(3, stop)
        raise Trouble('Let’s Encrypt braucht zu lange.')

    def certificate(self, host, publish, wait, rest, stop):
        """-> (Schlüssel, Zertifikat). publish(text) trägt die Bestätigung beim Namen ein."""
        order, headers = self.post(self.where['newOrder'], {'identifiers': [{'type': 'dns', 'value': host}]})
        order, place = json.loads(order), headers['Location']
        for url in order['authorizations']:
            now = json.loads(self.post(url)[0])
            if now['status'] == 'valid':
                continue
            task = next(c for c in now['challenges'] if c['type'] == 'dns-01')
            publish(_b64(hashlib.sha256(('%s.%s' % (task['token'], self.thumb)).encode()).digest()))
            rest(wait, stop)
            self.post(task['url'], {})
            self.until(url, ('valid',), rest, stop)
        self.until(place, ('ready', 'valid'), rest, stop)
        key = new_key()
        self.post(order['finalize'], {'csr': _b64(request(key, host))})
        done = self.until(place, ('valid',), rest, stop)
        return key, self.post(done['certificate'])[0].decode()


# Stand ----------------------------------------------------------------------------------
def state():
    return store.read('secure', {})


def pem():
    return os.path.join(store.PATH, 'secure.pem')


def host(data=None):
    name = (state() if data is None else data).get('name')
    return name + ZONE if name else ''


def ready(data=None):
    data = state() if data is None else data
    return bool(data.get('name') and data.get('until', 0) > time.time() and os.path.exists(pem()))


def reaches(name, address):
    """Findet dieses Netz den Namen? Manche Router sperren Namen, die auf eine eigene Nummer zeigen."""
    try:
        return any(found[4][0] == address for found in socket.getaddrinfo(name, None, socket.AF_INET))
    except OSError:
        return False


def _rest(seconds, stop):
    if stop.wait(seconds):
        raise Trouble('')


class Keeper:
    """Hält Name und Zertifikat aktuell. Der Dienst fragt jede Sekunde nach, gearbeitet wird nebenher."""

    def __init__(self, address):
        self.address, self.stop, self.busy, self.step = address, threading.Event(), threading.Lock(), ''
        self.looked = 0

    def setup(self, name, code):
        """Vom Handy: Name und Code. -> Satz, wenn etwas nicht passt"""
        name = re.sub(r'^https?://', '', name.strip().lower()).split('/')[0]
        name, code = (name[:-len(ZONE)] if name.endswith(ZONE) else name), code.strip()
        if not re.fullmatch(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?', name):
            return 'Der Name darf nur Buchstaben, Zahlen und Striche haben.'
        if not re.fullmatch(r'[A-Za-z0-9-]{8,80}', code):
            return 'Der Code ist nicht vollständig.'
        if not self.busy.acquire(blocking=False):
            return 'Aska arbeitet noch daran. Einen Moment bitte.'
        try:
            address = self.address()
            if not address:
                return 'Der Fernseher hat gerade kein Netz.'
            duck(name, code, ip=address)
            before = state()
            keep = before if before.get('name') == name else {'account': before.get('account')}
            store.write('secure', dict(keep, name=name, code=code, ip=address, error='', tries=0, next=0, again=0))
            self.looked = 0
        except Trouble as error:
            return str(error)
        finally:
            self.busy.release()
        return ''

    def forget(self):
        if not self.busy.acquire(blocking=False):
            return 'Aska arbeitet noch daran. Einen Moment bitte.'
        try:
            store.write('secure', {})
            if os.path.exists(pem()):
                os.remove(pem())
        finally:
            self.busy.release()
        return ''

    def tick(self):
        if time.time() - self.looked < 10 or not self.busy.acquire(blocking=False):
            return
        self.looked, data = time.time(), state()
        address = self.address() if data.get('name') else ''
        moved = address and address != data.get('ip') and time.time() >= data.get('again', 0)
        due = address and time.time() >= data.get('next', 0) and (time.time() >= data.get('renew', 0) or not os.path.exists(pem()))
        if not (moved or due):
            return self.busy.release()
        threading.Thread(target=self.work, args=(data, address, due), daemon=True).start()

    def work(self, data, address, due):
        try:
            if address != data.get('ip'):
                self.step = 'Die Adresse wird eingetragen …'
                duck(data['name'], data['code'], ip=address)
                data = dict(data, ip=address)
                store.write('secure', data)
            if due:
                data = self.order(data)
                store.write('secure', data)
        except Exception as error:   # auch ein fehlendes Netz: später noch einmal
            if self.stop.is_set():
                return
            known = isinstance(error, Trouble)
            if not known:
                loader.log('Sichere Adresse: %s' % type(error).__name__, xbmc.LOGWARNING)
            data = dict(state(), error=str(error) if known else 'Das Netz antwortet gerade nicht.')
            if not known or error.soon:
                data.update(next=time.time() + 90, again=time.time() + 60)
            else:
                data.update(tries=data.get('tries', 0) + 1, again=time.time() + 600)
                data['next'] = time.time() + PAUSES[min(data['tries'], len(PAUSES)) - 1]
            store.write('secure', data)
        finally:
            self.step = ''
            self.busy.release()

    def order(self, data):
        name, code = data['name'], data['code']
        if not data.get('account'):
            data = dict(data, account='%064x' % new_key())
            store.write('secure', data)     # gleich merken, sonst entsteht bei jedem Versuch ein neues Konto
        for wait in WAITS:
            self.step = 'Das Zertifikat wird geholt …'
            try:
                key, chain = Acme(int(data['account'], 16)).certificate(name + ZONE, lambda text: duck(name, code, txt=text), wait, _rest, self.stop)
                break
            except Trouble as error:
                if wait == WAITS[-1] or 'bestätigen' not in str(error):
                    raise
        since, until = validity(chain)
        path = '%s.%d.tmp' % (pem(), time.time_ns())
        with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), 'w', encoding='ascii') as handle:
            handle.write(key_file(key) + chain)
        os.replace(path, pem())
        try:
            duck(name, code, txt='', clear='true')
        except Trouble:
            pass
        loader.log('Zertifikat gültig bis %s' % time.strftime('%d.%m.%Y', time.gmtime(until)))
        return dict(data, until=until, renew=until - (until - since) / 3, error='', tries=0, next=0)
