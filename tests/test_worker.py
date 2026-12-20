"""Standalone check of the worker against a verified local build.

    python tests/test_worker.py data

Runs with nothing but this repository, its requirements and a built data
directory (swiss-fetch.py, swiss-build.py). It never skips.
"""
import datetime, json, math, pathlib, subprocess, sys, tempfile, warnings
import erfa
warnings.simplefilter('ignore')
root = pathlib.Path(__file__).resolve().parents[1]
if len(sys.argv) < 2: sys.exit('usage: python tests/test_worker.py <built data directory>')
data = sys.argv[1]

def ms(text): return int(datetime.datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp() * 1000)
def arcsec(a, b): return abs((a - b + 540) % 360 - 180) * 3600

class Worker:
    def __init__(self, mode):
        self.log = tempfile.TemporaryFile(mode='w+')
        self.p = subprocess.Popen([sys.executable, '-W', 'ignore', '-u', str(root / 'swiss-worker.py'), data, mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True)
        ready = json.loads(self.p.stdout.readline())
        if ready.get('ready') is not True:
            self.p.wait(timeout=10); self.log.seek(0); sys.exit('Worker did not start (' + mode + '). ' + (self.log.read().strip() or str(ready)) + '\nRun: python swiss-fetch.py ' + data + ' && python swiss-build.py ' + data)
        self.n = 0
    def ask(self, epoch, observer=None):
        self.n += 1; q = {'id': self.n, 'epoch_ms': epoch}
        if observer: q['observer'] = observer
        self.p.stdin.write(json.dumps(q) + '\n'); self.p.stdin.flush()
        r = json.loads(self.p.stdout.readline()); assert r['id'] == self.n, r
        return r
    def close(self): self.p.stdin.close(); self.p.wait(timeout=10)

sky, apparent = Worker('sky'), Worker('apparent')
try:
    now = ms('2026-12-20T00:00:00Z')
    a, b = sky.ask(now)['result'], apparent.ask(now)['result']
    # The sky profile adds to the apparent profile; it does not change a position.
    assert a['chart']['bodies'] == b['chart']['bodies'] and a['tt_jd'] == b['tt_jd'] and a['observer'] is None
    assert [x['system'] for x in a['ayanamsa']] == ['lahiri', 'raman', 'krishnamurti', 'fagan-bradley']
    # Lahiri is defined as 23°15'00.658" on 21 March 1956.
    defined = sky.ask(ms('1956-03-21T00:00:00Z'))['result']
    assert defined['chart']['timescale'] == 'UT1' and abs(defined['ayanamsa'][0]['degrees'] - (23 + 15 / 60 + 0.658 / 3600)) * 3600 < 0.5
    # New Moon of 20 December 2025, 01:43 UTC.
    new = sky.ask(ms('2025-12-20T01:43:00Z'))['result']['chart']['bodies']
    assert arcsec(new[0]['longitude_deg'], new[1]['longitude_deg']) < 300
    # Ascendant and Midheaven against an independent derivation: ERFA sidereal time,
    # nutation and obliquity, with UT1 taken as UTC (under a second, about 15").
    place = {'latitude': 41.3114, 'longitude': -105.5911}
    for text in ['2026-12-20T00:00:00Z', '2012-06-21T13:30:00Z', '1999-01-01T06:00:00Z']:
        d = datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))
        utc = erfa.dtf2d('UTC', d.year, d.month, d.day, d.hour, d.minute, d.second); tt = erfa.taitt(*erfa.utctai(*utc))
        dpsi, deps = erfa.nut06a(*tt); eps = erfa.obl06(*tt) + deps
        ramc = erfa.gst06a(utc[0], utc[1], tt[0], tt[1]) + math.radians(place['longitude']); phi = math.radians(place['latitude'])
        asc = math.degrees(math.atan2(math.cos(ramc), -(math.sin(ramc) * math.cos(eps) + math.tan(phi) * math.sin(eps)))) % 360
        mc = math.degrees(math.atan2(math.sin(ramc), math.cos(ramc) * math.cos(eps))) % 360
        seen = sky.ask(ms(text), place)['result']['observer']
        assert arcsec(seen['angles']['ascendant_deg'], asc) < 30, (text, seen['angles']['ascendant_deg'], asc)
        assert arcsec(seen['angles']['midheaven_deg'], mc) < 30, (text, seen['angles']['midheaven_deg'], mc)
    # A widely published chart: 4 August 1961, 19:24 in Honolulu. Ascendant 18°03' Aquarius, Moon 3°21' Gemini.
    ref = sky.ask(ms('1961-08-05T05:24:00Z'), {'latitude': 21.3069, 'longitude': -157.8583})['result']
    assert arcsec(ref['observer']['angles']['ascendant_deg'], 318 + 3 / 60) < 120 and arcsec(ref['chart']['bodies'][1]['longitude_deg'], 63 + 21 / 60) < 120
    # The observed Moon stays within lunar parallax of the geocentric Moon; rise precedes set when the Moon is down.
    o = ref['observer']; assert arcsec(o['moon']['longitude_deg'], ref['chart']['bodies'][1]['longitude_deg']) < 3600 and o['moon']['altitude_deg'] < 0
    assert ref['epoch_ms'] < o['moonrise_ms'] < o['moonset_ms'] < ref['epoch_ms'] + 2 * 86400000
    rise = sky.ask(o['moonrise_ms'], {'latitude': 21.3069, 'longitude': -157.8583})['result']['observer']['moon']
    assert -1.3 < rise['altitude_deg'] < 0.2 and 0 < rise['azimuth_deg'] < 180, rise
    # Range, eras and refusals.
    assert sky.ask(ms('1900-01-01T00:00:00Z'))['result']['chart']['timescale'] == 'UT1'
    assert sky.ask(ms('2029-12-31T23:59:59Z'))['result']['chart']['timescale'] == 'UTC'
    assert sky.ask(ms('2030-01-01T00:00:00Z'))['result']['chart']['timescale'] == 'UT1'
    for outside in ['1899-12-31T23:59:59Z', '2100-01-01T00:00:00Z']: assert sky.ask(ms(outside))['error'] == 'UNSUPPORTED_EPOCH'
    assert sky.ask(now, {'latitude': 95, 'longitude': 0})['error'] == 'INVALID_QUERY'
    assert apparent.ask(now, place)['error'] == 'INVALID_QUERY'
    print('Swiss-Sync worker: positions, ayanamsa of date, independent Ascendant and Midheaven, reference chart, observed Moon, range and refusals: PASS')
finally:
    sky.close(); apparent.close()
