"""Sichere Adresse: Schlüssel, Antrag und der Ablauf, wenn Name, Netz oder Bestätigung nicht mitspielen."""
import base64
import os
import subprocess
import sys
import tempfile
import time
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'plugin.video.aska', 'resources', 'lib'))
for name in ('xbmc', 'xbmcgui', 'xbmcvfs', 'xbmcaddon', 'xbmcplugin'):
    sys.modules[name] = types.ModuleType(name)
sys.modules['xbmc'].LOGWARNING = 2
memory, folder = {}, tempfile.mkdtemp()
for name, parts in (('store', {'PATH': folder, 'read': lambda n, d: dict(memory.get(n, d)), 'write': lambda n, d: memory.__setitem__(n, dict(d))}), ('loader', {'log': lambda *a: None})):
    sys.modules['aska.' + name] = types.ModuleType('aska.' + name)
    sys.modules['aska.' + name].__dict__.update(parts)
import aska  # noqa: E402
aska.store, aska.loader = sys.modules['aska.store'], sys.modules['aska.loader']
from aska import secure  # noqa: E402

CODE = '11111111-2222-3333-4444-555555555555'


def openssl(*args, data=None):
    return subprocess.run(('openssl',) + args, input=data, capture_output=True)


def test_keys():
    # bekannter Wert: das Doppelte des Grundpunkts
    assert secure._public(2)[0] == 0x7cf27b188d034f7e8a52380304b51ac3c08969e277f21b35a60b48fc47669978
    for _ in range(5):
        key = secure.new_key()
        done = openssl('req', '-inform', 'DER', '-noout', '-verify', '-text', data=secure.request(key, 'probe.duckdns.org'))
        assert done.returncode == 0 and b'DNS:probe.duckdns.org' in done.stdout, done.stderr
        x = secure._public(key)[0].to_bytes(32, 'big')
        assert x in openssl('ec', '-pubout', '-outform', 'DER', data=secure.key_file(key).encode()).stdout


def certificate(days):
    key, chain = os.path.join(folder, 'k'), os.path.join(folder, 'c')
    openssl('req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes', '-days', str(days), '-subj', '/CN=probe', '-keyout', key, '-out', chain)
    with open(chain, encoding='ascii') as file:
        text = file.read()
    os.remove(key), os.remove(chain)
    return text


def test_validity():
    since, until = secure.validity(certificate(30))
    assert abs(since - time.time()) < 60 and until - since == 30 * 86400
    assert secure.validity(certificate(20000))[1] > time.time() + 19000 * 86400     # ab 2050 anders geschrieben


def run(keeper):
    keeper.looked = 0
    keeper.tick()
    for _ in range(200):
        time.sleep(.01)
        if not keeper.busy.locked():
            return memory['secure']
    raise AssertionError('hängt')


def test_flow():
    calls, where, mode, orders = [], ['172.20.10.3'], {}, []

    def duck(name, code, **args):
        calls.append(args)
        if mode.get('duck'):
            raise secure.Trouble('DuckDNS antwortet gerade nicht.', True)
        if code != CODE:
            raise secure.Trouble('Name oder Code stimmt nicht.')

    class Acme:
        def __init__(self, key):
            orders.append(key)

        def certificate(self, host, publish, wait, rest, stop):
            if mode.get('acme'):
                raise mode['acme']
            return secure.new_key(), certificate(90)
    secure.duck, secure.Acme = duck, Acme
    keeper = secure.Keeper(lambda: where[0])
    keeper.tick()
    assert not calls and not keeper.busy.locked()                 # nichts eingerichtet: nichts tun
    for name in ('', 'mein name', '-a', 'a.b', 'ä' * 3):
        assert keeper.setup(name, CODE) and not calls
    assert keeper.setup('probe', 'kurz') and not calls
    assert keeper.setup('probe', CODE[:-1] + '6') == 'Name oder Code stimmt nicht.' and not memory.get('secure')
    assert keeper.setup(' https://Probe.duckdns.org/ ', CODE + ' ') == '' and memory['secure']['name'] == 'probe'
    data = run(keeper)
    assert secure.ready() and data['ip'] == where[0] and 59 < (data['renew'] - time.time()) / 86400 < 61
    assert oct(os.stat(secure.pem()).st_mode)[-3:] == '600'
    count = len(calls)
    assert run(keeper) == data and len(calls) == count            # alles aktuell: kein Netz nötig
    where[0] = ''
    assert run(keeper) == data and len(calls) == count            # Fernseher ohne Netz
    where[0], mode['duck'] = '192.168.1.50', True                 # neues WLAN, DuckDNS stumm
    data = run(keeper)
    assert data['ip'] == '172.20.10.3' and secure.ready() and data['again'] > time.time()
    count = len(calls)
    run(keeper)
    assert len(calls) == count                                    # nicht im Sekundentakt
    mode.clear()
    memory['secure']['again'] = 0
    assert run(keeper)['ip'] == '192.168.1.50' and len(orders) == 1
    for error, pause in ((OSError(), 90), (secure.Trouble('Let’s Encrypt bremst gerade.'), 3600), (secure.Trouble('Der Name ließ sich nicht bestätigen.'), 6 * 3600)):
        mode['acme'] = error
        memory['secure'].update(renew=0, next=0)
        data = run(keeper)
        assert abs(data['next'] - time.time() - pause) < 5 and data['error'] and secure.ready(), (error, data)
    mode.clear()
    memory['secure'].update(next=0)
    data = run(keeper)
    assert not data['error'] and data['tries'] == 0 and len(set(orders)) == 1     # immer dasselbe Konto
    os.remove(secure.pem())
    assert not secure.ready() and run(keeper) and secure.ready()  # Datei weg: neu holen
    assert keeper.forget() == '' and not secure.ready() and not os.path.exists(secure.pem()) and not memory['secure']


for name, test in list(globals().items()):
    if name.startswith('test_'):
        test()
        print('ok', name)
