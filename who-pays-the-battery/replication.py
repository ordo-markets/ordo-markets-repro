"""who-pays-the-battery/replication.py: recompute the figures of *Who Pays the Battery*.

    python3 who-pays-the-battery/replication.py

Python 3.9+, standard library only. It reads the three small files in ./data/ (the day sets, ENTSO-E 17.1
reserve volumes, a register extract) and, once you have fetched them with your own ENTSO-E token, the hourly
day-ahead prices in ../data/ (A44, written by broken-thermostat/fetch.py) and the series in ./fetched/ (written by
fetch.py here). For every figure it prints the value the essay states, the value recomputed here, and PASS or FAIL.
A figure is a PASS when the recomputed value, written to the precision the essay prints, is the essay's string.
Figures whose input is not fetched are SKIP; quoted public figures [P] are listed as QUOTED with their source.

Exit code 0 when nothing FAILs. `result.json` is the output; delete it and it comes back.
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / 'data'
OWN = HERE / 'data'
FETCHED = HERE / 'fetched'
UTC = dt.timezone.utc
BERLIN = ZoneInfo('Europe/Berlin')
ETA = 0.85                 # round trip, applied once on discharge
X_ONSHORE = 73.5           # [P] the 2025 BNetzA ceiling bid for onshore wind, EUR/MWh
RUN_MW = 10.0
FOSSIL = {'Fossil Brown coal/Lignite', 'Fossil Peat', 'Fossil Oil shale', 'Fossil Hard coal',
          'Fossil Coal-derived gas', 'Fossil Gas', 'Fossil Oil'}
SINGLE = {'AT': 'AT', 'BE': 'BE', 'BG': 'BG', 'CH': 'CH', 'CZ': 'CZ', 'DE': 'DE_LU', 'EE': 'EE', 'ES': 'ES',
          'FI': 'FI', 'FR': 'FR', 'GR': 'GR', 'HR': 'HR', 'HU': 'HU', 'LT': 'LT', 'LV': 'LV', 'NL': 'NL', 'PL': 'PL',
          'PT': 'PT', 'RO': 'RO', 'SI': 'SI', 'SK': 'SK'}
MULTI = {'DK': ['DK_1', 'DK_2'], 'IT': ['IT_NORD', 'IT_CNOR', 'IT_CSUD', 'IT_SUD', 'IT_SICI', 'IT_SARD'],
         'NO': ['NO_1', 'NO_2', 'NO_3', 'NO_4', 'NO_5'], 'SE': ['SE_1', 'SE_2', 'SE_3', 'SE_4']}
TZ = {'AT': 'Europe/Vienna', 'BE': 'Europe/Brussels', 'BG': 'Europe/Sofia', 'CH': 'Europe/Zurich',
      'CZ': 'Europe/Prague', 'DE': 'Europe/Berlin', 'DK': 'Europe/Copenhagen', 'EE': 'Europe/Tallinn',
      'ES': 'Europe/Madrid', 'FI': 'Europe/Helsinki', 'FR': 'Europe/Paris', 'GR': 'Europe/Athens',
      'HR': 'Europe/Zagreb', 'HU': 'Europe/Budapest', 'IT': 'Europe/Rome', 'LT': 'Europe/Vilnius',
      'LV': 'Europe/Riga', 'NL': 'Europe/Amsterdam', 'NO': 'Europe/Oslo', 'PL': 'Europe/Warsaw',
      'PT': 'Europe/Lisbon', 'RO': 'Europe/Bucharest', 'SE': 'Europe/Stockholm', 'SI': 'Europe/Ljubljana',
      'SK': 'Europe/Bratislava'}

RESULTS = []


# ------------------------------------------------------------------ reporting
def check(fid, cls, section, what, stated, got, fmt):
    """PASS when fmt(got) is the essay's string `stated`."""
    shown = fmt(got)
    RESULTS.append({'id': fid, 'class': cls, 'section': section, 'what': what, 'stated': stated,
                    'recomputed': got, 'recomputed_as_printed': shown,
                    'status': 'PASS' if shown == stated else 'FAIL'})


def check_near(fid, cls, section, what, stated, got, tol, fmt):
    """PASS when got is within tol of the stated number (for a statistic drawn at random, as a bootstrap is)."""
    shown = fmt(got)
    RESULTS.append({'id': fid, 'class': cls, 'section': section, 'what': what, 'stated': stated,
                    'recomputed': got, 'recomputed_as_printed': shown, 'tolerance': tol,
                    'status': 'PASS' if abs(float(shown) - float(stated)) <= tol + 1e-9 else 'FAIL'})


def skip(fid, cls, section, what, stated, needs):
    RESULTS.append({'id': fid, 'class': cls, 'section': section, 'what': what, 'stated': stated,
                    'status': 'SKIP', 'needs': needs})


def quoted(fid, section, what, stated, source):
    RESULTS.append({'id': fid, 'class': 'P', 'section': section, 'what': what, 'stated': stated,
                    'status': 'QUOTED', 'source': source})


def absent(fid, cls, section, what, stated, why):
    RESULTS.append({'id': fid, 'class': cls, 'section': section, 'what': what, 'stated': stated,
                    'status': 'NOT IN KIT', 'why': why})


def n0(x):
    return f'{x:,.0f}'


def n1(x):
    return f'{x:,.1f}'


def n2(x):
    return f'{x:,.2f}'


def pct0(x):
    return f'{100 * x:.0f}'


def pct1(x):
    return f'{100 * x:.1f}'


# ------------------------------------------------------------------ inputs
def rows(path):
    with (gzip.open(path, 'rt', newline='') if str(path).endswith('.gz') else open(path, newline='')) as f:
        yield from csv.DictReader(f)


# The A44 files this script reads from ../data/ (fetched by broken-thermostat/fetch.py; listed in ../data/SHA256SUMS).
DATA_FILES = sorted({f'e2_zones_2025/{z}.csv' for z in SINGLE.values()}) + ['e2_history/DE_LU_2022.csv',
                                                                           'e2_history/DE_LU_2024.csv']
NEEDS_DATA = 'the A44 prices in ../data/ (python3 broken-thermostat/fetch.py --only zones, then --only history)'


def data_state():
    """('missing', names) if a file is absent; else ('ok' | 'differs', names that differ from ../data/SHA256SUMS)."""
    missing = [n for n in DATA_FILES if not (DATA / n).exists()]
    if missing:
        return 'missing', missing
    want = {n.strip().lstrip('*'): h for h, n in (l.split(None, 1) for l in (DATA / 'SHA256SUMS').read_text()
                                                  .splitlines() if l.strip())}
    differ = [n for n in DATA_FILES if hashlib.sha256((DATA / n).read_bytes()).hexdigest() != want.get(n)]
    return ('differs' if differ else 'ok'), differ


# The figures that rest on those prices, in the order the sections check them: (id, class, section, stated, what).
# Listed as SKIP when the prices are not fetched; a full run asserts that the sections check exactly these.
ON_PRICES = [
    ('B1', 'C', '§I', '64,869', 'DE: perfect-foresight revenue, 1 MW / 2 MWh, 352 days, EUR per MW'),
    ('B2', 'C', '§I', '87.5', "DE: scheduled on yesterday's prices, share of the ceiling, %"),
    ('B3', 'C', '§I', '83.6', "DE: scheduled on last week's prices, share of the ceiling, %"),
    ('B9', 'C', '§I', '87,345', 'BG: perfect-foresight revenue, the highest of 25 zones, EUR per MW'),
    ('FIG1-DE', 'M', '§I', '125', 'Figure 1: DE mean daily spread on the 352 days, EUR/MWh'),
    ('FIG1-days', 'C', '§I', '352', 'Figure 1: days per zone'),
    ('B7', 'C', '§I', '0.997', 'correlation across 25 zones: mean daily spread vs perfect-foresight revenue'),
    ('B8', 'C', '§I', '17,101', 'NO: perfect-foresight revenue, the lowest of 25 zones'),
    ('B9-rank', 'C', '§I', 'BG', 'BG is the highest of the 25 zones'),
    ('M1', 'M', '§I', '124', 'DE 2025 mean daily spread, all local days, EUR/MWh'),
    ('M2', 'M', '§II', '4.3', 'share of the DE 2025 daily spread below zero, %'),
    ('M2-band', 'M', '§II', '1.6', '95% bootstrap half-width of that share, points'),
    ('M2-day', 'M', '§II', '5.3', 'the below-zero part per day, EUR'),
    ('M3', 'M', '§II', '576', 'DE negative-price hours, 2025'),
    ('M4', 'M', '§II', '6.6', 'negative hours as a share of all hours, %'),
    ('M8', 'M', '§II', '-250.32', 'the deepest hourly price, EUR/MWh'),
    ('M7', 'M', '§II', '16', 'hours below -73.50, the 2025 onshore ceiling bid'),
    ('FIG2', 'M', '§II', '5 / 14 / 39 / 128 / 390', 'Figure 2: negative hours by run length 1 / 2 / 3 / 4-5 / >= 6 h'),
    ('M5', 'M', '§II', '390', 'negative hours in runs of six hours or more'),
    ('M6', 'M', '§II', '68', 'the same, % of negative hours'),
    ('M10_2024', 'M', '§II', '457', 'DE negative-price hours, 2024 (local calendar year)'),
    ('M11_2024', 'M', 'objection 3', '3.5', 'share of the DE 2024 daily spread below zero, %'),
    ('M10_2022', 'M', '§II', '68', 'DE negative-price hours, 2022 (local calendar year)'),
    ('M11_2022', 'M', 'objection 3', '0.1', 'share of the DE 2022 daily spread below zero, %'),
    ('B16', 'C', '§II', '364', 'days with a day before them, 2025'),
    ('B10', 'C', '§II', '66,602', 'perfect-foresight net revenue on those days, EUR per MW'),
    ('B11', 'C', '§II', '5', 'share of it earned by being paid to charge below zero, %'),
    ('B13', 'C', '§II', '0', 'days it discharged in an hour below zero'),
    ('B12', 'C', '§II', '6', "the same share, dispatched on the day before's prices, %"),
    ('B14', 'C', '§II', '27', 'share of the MWh it charged that were bought below zero, %'),
    ('B15', 'C', '§II', '-18.40', 'their mean price, EUR/MWh'),
    ('PEAK-days', 'C', '§III', '362 / 3', "peak-hour days, and days whose peak hour is not the day's highest price"),
    ('M14', 'M', '§III', '158.76', "mean price in each day's peak hour, EUR/MWh"),
]


def ts(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(UTC)


def price_file(path):
    """{UTC datetime: EUR/MWh}; an hour without a published price is absent."""
    out = {}
    for r in rows(path):
        v = float(r['price_eur_mwh'] or 'nan')
        if math.isfinite(v):
            out[ts(r['ts_utc'])] = v
    return out


def weighted(bzs):
    """Consumption-weighted price of a multi-zone country: sum(p * load) / sum(load) in each hour; an hour
    missing any zone's load takes the plain mean of the prices it has (the fallback is counted)."""
    P = {bz: price_file(FETCHED / f'a44_{bz}_2025.csv.gz') for bz in bzs}
    L = {bz: {ts(r['ts_utc']): float(r['load_mw']) for r in rows(FETCHED / f'a65_{bz}_2025.csv.gz')} for bz in bzs}
    out, fb = {}, 0
    for t in sorted(set().union(*P.values())):
        ps = {bz: P[bz][t] for bz in bzs if t in P[bz]}
        ls = {bz: L[bz].get(t) for bz in bzs}
        den = sum(v for v in ls.values() if v is not None)
        if all(v is not None for v in ls.values()) and den > 0 and len(ps) == len(bzs):
            out[t] = sum(ps[bz] * ls[bz] for bz in bzs) / den
        else:
            out[t] = sum(ps.values()) / len(ps)
            fb += 1
    return out, fb


def zone_prices(zone):
    if zone in SINGLE:
        return price_file(DATA / 'e2_zones_2025' / f'{SINGLE[zone]}.csv')
    return weighted(MULTI[zone])[0]


def local_days(series, tz):
    """{local date: [(utc, price), ...] in time order}"""
    z = ZoneInfo(tz)
    days = {}
    for t in sorted(series):
        days.setdefault(t.astimezone(z).date(), []).append((t, series[t]))
    return days


def persistence(series, tz, lag_days):
    """The real price at the same LOCAL wall-clock hour `lag_days` earlier (the repeated autumn hour: the first)."""
    z = ZoneInfo(tz)
    by_local = {}
    for t in sorted(series):
        by_local.setdefault(t.astimezone(z).replace(tzinfo=None), series[t])
    lag = dt.timedelta(days=lag_days)
    return {t: by_local.get(t.astimezone(z).replace(tzinfo=None) - lag) for t in series}


# ------------------------------------------------------------------ the battery
def dispatch(F, e_mwh=2, cycles=1):
    """The revenue-maximising schedule on forecast prices F (one local day, in order): 1 MW, e_mwh MWh,
    at most `cycles` full cycles, empty at both ends, idle on ties. -1 charge, 0 idle, +1 discharge.
    A dynamic programme over (state of charge, energy charged so far); 1 MWh steps are exact here."""
    S, C, H = e_mwh + 1, e_mwh * cycles + 1, len(F)
    NEG = -1e18
    V = [[0.0 if s == 0 else NEG for _ in range(C)] for s in range(S)]
    choice = []
    for t in range(H - 1, -1, -1):
        p = F[t]
        W = [[V[s][c] for c in range(C)] for s in range(S)]
        A = [[0] * C for _ in range(S)]
        for s in range(S):
            for c in range(C):
                best = V[s][c]
                if s >= 1 and V[s - 1][c] + ETA * p > best + 1e-9:
                    best, A[s][c] = V[s - 1][c] + ETA * p, 1
                if s + 1 < S and c + 1 < C and V[s + 1][c + 1] - p > best + 1e-9:
                    best, A[s][c] = V[s + 1][c + 1] - p, -1
                W[s][c] = best
        V = W
        choice.append(A)
    choice.reverse()
    a, s, c = [], 0, 0
    for t in range(H):
        x = choice[t][s][c]
        a.append(x)
        s, c = s - (x == 1) + (x == -1), c + (x == -1)
    assert s == 0
    return a


def settle(a, R):
    return sum(ETA * r if x == 1 else (-r if x == -1 else 0.0) for x, r in zip(a, R))


def battery_days(series, tz, dates, excluded, lags=(1, 7)):
    """Per local date in `dates`: the real prices and the persistence forecasts on the hours used."""
    per = {lag: persistence(series, tz, lag) for lag in lags}
    days = local_days(series, tz)
    out = []
    for d in dates:
        hrs = [(t, p) for t, p in days[d] if t not in excluded]
        R = [p for _, p in hrs]
        Fs = {lag: [per[lag][t] for t, _ in hrs] for lag in lags}
        assert all(v is not None for F in Fs.values() for v in F), d
        out.append((d, R, Fs))
    return out


# ------------------------------------------------------------------ statistics
def percentile(xs, q):
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    f = math.floor(k)
    return xs[f] + (xs[min(f + 1, len(xs) - 1)] - xs[f]) * (k - f)


def boot_hw(num, den, B=2000, seed=42):
    """Half-width of the 95% bootstrap interval of sum(num)/sum(den), resampling days."""
    rng = random.Random(seed)
    n = len(num)
    r = []
    for _ in range(B):
        idx = [rng.randrange(n) for _ in range(n)]
        r.append(sum(num[i] for i in idx) / sum(den[i] for i in idx))
    return (percentile(r, 0.975) - percentile(r, 0.025)) / 2


def spread_split(series, tz, year, min_hours=20):
    """Per local day of `year` with >= min_hours: S = max - min, NEG = the part of S below zero."""
    days = [(d, [p for _, p in h]) for d, h in local_days(series, tz).items() if d.year == year and len(h) >= min_hours]
    S = [max(p) - min(p) for _, p in days]
    N = [max(0.0, min(max(p), 0.0) - min(p)) for _, p in days]
    return S, N


def runs(series):
    """Run length (consecutive negative UTC hours) of each negative hour."""
    neg = sorted(t for t, p in series.items() if p < 0)
    out, i = {}, 0
    while i < len(neg):
        j = i
        while j + 1 < len(neg) and neg[j + 1] - neg[j] == dt.timedelta(hours=1):
            j += 1
        for k in range(i, j + 1):
            out[neg[k]] = j - i + 1
        i = j + 1
    return out


def in_local_year(series, year, tz=BERLIN):
    return {t: p for t, p in series.items() if t.astimezone(tz).year == year}


def pearson(x, y):
    mx, my = statistics.fmean(x), statistics.fmean(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


# ------------------------------------------------------------------ the essay, section by section
def section_I(days):
    """§I and Figure 1: the battery on the 352 days, 25 zones."""
    p1 = days['p1_352']
    dates = [dt.date.fromisoformat(d) for d in p1['dates']]
    excl = {z: {ts(t) for t in v} for z, v in p1['excluded_utc_hours'].items()}
    multi_ok = all((FETCHED / f'a44_{bz}_2025.csv.gz').exists() and (FETCHED / f'a65_{bz}_2025.csv.gz').exists()
                   for bzs in MULTI.values() for bz in bzs)
    zones = sorted(TZ) if multi_ok else sorted(SINGLE)
    res = {}
    for z in zones:
        D = battery_days(zone_prices(z), TZ[z], dates, excl.get(z, set()))
        perfect = sum(settle(dispatch(R), R) for _, R, _ in D)
        p24 = sum(settle(dispatch(F[1]), R) for _, R, F in D)
        p168 = sum(settle(dispatch(F[7]), R) for _, R, F in D)
        spread = statistics.fmean(max(R) - min(R) for _, R, _ in D)
        res[z] = {'days': len(D), 'perfect': perfect, 'p24': p24, 'p168': p168, 'spread': spread}
    de = res['DE']
    sec = '§I'
    check('B1', 'C', sec, 'DE: perfect-foresight revenue, 1 MW / 2 MWh, 352 days, EUR per MW', '64,869',
          de['perfect'], n0)
    check('B2', 'C', sec, 'DE: scheduled on yesterday\'s prices, share of the ceiling, %', '87.5',
          de['p24'] / de['perfect'], pct1)
    check('B3', 'C', sec, 'DE: scheduled on last week\'s prices, share of the ceiling, %', '83.6',
          de['p168'] / de['perfect'], pct1)
    check('B9', 'C', sec, 'BG: perfect-foresight revenue, the highest of 25 zones, EUR per MW', '87,345',
          res['BG']['perfect'], n0)
    check('FIG1-DE', 'M', sec, 'Figure 1: DE mean daily spread on the 352 days, EUR/MWh', '125', de['spread'], n0)
    check('FIG1-days', 'C', sec, 'Figure 1: days per zone', '352', min(v['days'] for v in res.values()), n0)
    if multi_ok:
        zs = sorted(res)
        r = pearson([res[z]['spread'] for z in zs], [res[z]['perfect'] for z in zs])
        check('B7', 'C', sec, 'correlation across 25 zones: mean daily spread vs perfect-foresight revenue', '0.997',
              r, lambda x: f'{x:.3f}')
        lo = min(zs, key=lambda z: res[z]['perfect'])
        check('B8', 'C', sec, f'the lowest of 25 zones ({lo}): perfect-foresight revenue, EUR per MW', '17,101',
              res['NO']['perfect'] if lo == 'NO' else float('nan'), n0)
        hi = max(zs, key=lambda z: res[z]['perfect'])
        check('B9-rank', 'C', sec, 'BG is the highest of the 25 zones', 'BG', hi, str)
    else:
        for fid, what, stated in (('B7', 'correlation across 25 zones', '0.997'),
                                  ('B8', 'NO: perfect-foresight revenue, the lowest of 25 zones', '17,101')):
            skip(fid, 'C', sec, what, stated, 'fetch.py prices (DK, IT, NO and SE are weighted over their '
                                              'bidding zones by load)')
    return res


def section_II(days, de25):
    sec = '§II'
    S, N = spread_split(de25, 'Europe/Berlin', 2025)
    check('M1', 'M', '§I', 'DE 2025 mean daily spread, all local days, EUR/MWh', '124', statistics.fmean(S), n0)
    share = sum(N) / sum(S)
    check('M2', 'M', sec, 'share of the DE 2025 daily spread below zero, %', '4.3', share, pct1)
    check_near('M2-band', 'M', sec, '95% bootstrap half-width of that share, points (2,000 draws over days; this '
               'generator is not the one the essay used, so the band is checked to within 0.2 points)', '1.6',
               boot_hw(N, S), 0.2, pct1)
    check('M2-day', 'M', sec, 'the below-zero part per day, EUR', '5.3', statistics.fmean(N), n1)
    neg = {t: p for t, p in de25.items() if p < 0}
    check('M3', 'M', sec, 'DE negative-price hours, 2025', '576', len(neg), n0)
    check('M4', 'M', sec, 'negative hours as a share of all hours, %', '6.6', len(neg) / len(de25), pct1)
    check('M8', 'M', sec, 'the deepest hourly price, EUR/MWh', '-250.32', min(de25.values()), n2)
    check('M7', 'M', sec, f'hours below -{X_ONSHORE:.2f}, the 2025 onshore ceiling bid', '16',
          sum(1 for p in de25.values() if p < -X_ONSHORE), n0)
    rl = runs(de25)
    bins = (('1 h', 1, 1), ('2 h', 2, 2), ('3 h', 3, 3), ('4-5 h', 4, 5), ('>= 6 h', 6, 10 ** 6))
    got = {lab: sum(1 for v in rl.values() if a <= v <= b) for lab, a, b in bins}
    check('FIG2', 'M', sec, 'Figure 2: negative hours by run length 1 / 2 / 3 / 4-5 / >= 6 h', '5 / 14 / 39 / 128 / 390',
          [got[lab] for lab, _, _ in bins], lambda v: ' / '.join(str(x) for x in v))
    check('M5', 'M', sec, 'negative hours in runs of six hours or more', '390', got['>= 6 h'], n0)
    check('M6', 'M', sec, 'the same, % of negative hours', '68', got['>= 6 h'] / len(neg), pct0)
    for y, stated_n, stated_s in ((2024, '457', '3.5'), (2022, '68', '0.1')):
        s = in_local_year(price_file(DATA / 'e2_history' / f'DE_LU_{y}.csv'), y)
        Sy, Ny = spread_split(s, 'Europe/Berlin', y)
        check(f'M10_{y}', 'M', sec, f'DE negative-price hours, {y} (local calendar year)', stated_n,
              sum(1 for p in s.values() if p < 0), n0)
        check(f'M11_{y}', 'M', 'objection 3', f'share of the DE {y} daily spread below zero, %', stated_s,
              sum(Ny) / sum(Sy), pct1)
    # the battery's own below-zero income: every 2025 day with a day before it (E8's day set)
    p24 = persistence(de25, 'Europe/Berlin', 1)
    use = {t: p for t, p in de25.items() if p24[t] is not None}
    dd = [(d, h) for d, h in local_days(use, 'Europe/Berlin').items() if d.year == 2025 and len(h) >= 22]
    rows_ = {}
    for lab in ('perfect', 'p24'):
        tot = {'net': 0.0, 'I_neg': 0.0, 'mwh': 0, 'mwh_neg': 0, 'dis_neg_days': 0}
        for _, h in dd:
            R = [p for _, p in h]
            a = dispatch(R if lab == 'perfect' else [p24[t] for t, _ in h])
            tot['net'] += settle(a, R)
            tot['I_neg'] += sum(-r for x, r in zip(a, R) if x == -1 and r < 0)
            tot['mwh'] += sum(1 for x in a if x == -1)
            tot['mwh_neg'] += sum(1 for x, r in zip(a, R) if x == -1 and r < 0)
            tot['dis_neg_days'] += any(x == 1 and r < 0 for x, r in zip(a, R))
        rows_[lab] = tot
    pf = rows_['perfect']
    check('B16', 'C', sec, 'days with a day before them, 2025', '364', len(dd), n0)
    check('B10', 'C', sec, 'perfect-foresight net revenue on those days, EUR per MW', '66,602', pf['net'], n0)
    check('B11', 'C', sec, 'share of it earned by being paid to charge below zero, %', '5', pf['I_neg'] / pf['net'], pct0)
    check('B13', 'C', sec, 'days it discharged in an hour below zero', '0', pf['dis_neg_days'], n0)
    check('B12', 'C', sec, 'the same share, dispatched on the day before\'s prices, %', '6',
          rows_['p24']['I_neg'] / rows_['p24']['net'], pct0)
    check('B14', 'C', sec, 'share of the MWh it charged that were bought below zero, %', '27',
          pf['mwh_neg'] / pf['mwh'], pct0)
    check('B15', 'C', sec, 'their mean price, EUR/MWh', '-18.40', -pf['I_neg'] / pf['mwh_neg'], n2)
    return neg


def peak_days(days):
    """§III's 362 days, each with the UTC hour the study took as its peak (dates and hours only, from days.json)."""
    return [(dt.date.fromisoformat(d['date']), ts(d['h_r_utc'])) for d in days['peak_362']['days']]


def section_III_prices(de25, pk):
    sec = '§III'
    loc = local_days(de25, 'Europe/Berlin')
    not_max = sum(1 for d, h in pk if de25[h] != max(p for _, p in loc[d]))
    check('PEAK-days', 'C', sec, 'peak-hour days, and days whose peak hour is not the day\'s highest price (on 3 days '
          'that hour is absent from the stored model clearing the study matched, so it took the highest hour it had)',
          '362 / 3', (len(pk), not_max), lambda v: f'{v[0]} / {v[1]}')
    check('M14', 'M', sec, 'mean price in each day\'s peak hour, EUR/MWh', '158.76',
          statistics.fmean(de25[h] for _, h in pk), n2)


def section_III_open(pk):
    """The §III figures that rest only on open data shipped in ./data/ (17.1 reserve, the register)."""
    sec = '§III'
    q = {(r['local_date'], r['block'], r['process']): float(r['mw']) for r in rows(OWN / 'reserve_17_1_de_2025.csv.gz')}
    R = []
    for d, h in pk:
        lh = h.astimezone(BERLIN)
        blk = f'{lh.hour // 4 * 4:02d}_{lh.hour // 4 * 4 + 4:02d}'
        R.append(sum(q[(lh.date().isoformat(), blk, p)] for p in ('FCR', 'aFRR', 'mFRR')))
    check('R1', 'M', sec, 'positive reserve held in Germany in the peak hour\'s 4-hour block (FCR + aFRR+ + mFRR+), '
          'mean, GW', '3.1', statistics.fmean(R) / 1000, n1)
    st = list(rows(OWN / 'storage_mastr_de_2025.csv.gz'))
    psp = [r for r in st if r['kind'] == 'psp' and r['included'] == '1']
    bat = [r for r in st if r['kind'] == 'battery' and r['included'] == '1']
    check('P5', 'P', sec, 'pumped-storage plants in the register feeding the DE-LU zone', '36', len(psp), n0)
    check('P6', 'P', sec, 'their turbine MW', '9,401', sum(float(r['mw']) for r in psp), n0)
    check('P7', 'P', sec, 'German batteries >= 1 MW and >= 0.25 h in service in 2025', '358', len(bat), n0)
    check('P8', 'P', sec, 'their MW, each counted for the part of 2025 it was in service', '2,117',
          sum(float(r['mw']) for r in bat), n0)
    check('P9', 'P', sec, 'their MWh, counted the same way', '2,956', sum(float(r['mwh']) for r in bat), n0)
    return pk


def section_fetched(de25, pk):
    """The figures that need series ENTSO-E does not list for free re-use: fetched by the reader."""
    a75p = FETCHED / 'a75_DE_LU_2025.csv.gz'
    if a75p.exists():
        A = {}
        for r in rows(a75p):
            A.setdefault(r['series'], {})[ts(r['ts_utc'])] = float(r['mw'])
        check('M12', 'M', '§III', 'pumped storage 2025, generation, TWh', '9.89',
              sum(A['Hydro Pumped Storage'].values()) / 1e6, n2)
        check('M13', 'M', '§III', 'pumped storage 2025, pumping, TWh', '12.74',
              sum(A['Hydro Pumped Storage consumption'].values()) / 1e6, n2)
        check('M15', 'M', '§III', 'pumped-storage discharge in each day\'s peak hour, mean, GW', '4.3',
              statistics.fmean(A['Hydro Pumped Storage'][h] for _, h in pk) / 1000, n1)
        fossil75 = {}
        for name, s in A.items():
            if name in FOSSIL:
                for t, v in s.items():
                    fossil75[t] = fossil75.get(t, 0.0) + v
    else:
        for fid, what, stated in (('M12', 'pumped storage 2025, generation, TWh', '9.89'),
                                  ('M13', 'pumped storage 2025, pumping, TWh', '12.74'),
                                  ('M15', 'pumped-storage discharge in the peak hour, GW', '4.3')):
            skip(fid, 'M', '§III', what, stated, 'fetch.py a75')
        fossil75 = None
    for year, stated in ((2025, None), (2024, '5,639')):
        p = FETCHED / f'a73_DE_{year}.csv.gz'
        if not p.exists() or de25 is None:
            if year == 2025:
                for fid, what, st_ in (('N1', 'fossil MW in the 576 negative hours, units published per unit, mean',
                                        '4,877'), ('N2', 'the same, median', '4,420'),
                                       ('N3', 'the same, minimum', '3,077'),
                                       ('N4', 'all fossil generation (per type) in those hours, mean MW', '6,697'),
                                       ('C3', 'N1 as a share of the same units\' 2025 mean', '0.31'),
                                       ('M16-M18', 'hours three units ran at >= 10 MW in 2025',
                                        '8,601 / 8,306 / 8,330')):
                    skip(fid, 'M', '§II', what, st_, 'fetch.py a73' + (' and a75' if fid == 'N4' else '')
                         + ('' if de25 is not None else ', and ' + NEEDS_DATA))
            else:
                skip('N5', 'M', '§II', 'fossil MW in the 457 negative hours of 2024, mean', stated,
                     'fetch.py a73 --year 2024' + ('' if de25 is not None else ', and ' + NEEDS_DATA))
            continue
        prices = de25 if year == 2025 else price_file(DATA / 'e2_history' / 'DE_LU_2024.csv')
        F, run_hours, published = {}, {}, set()
        for r in rows(p):
            t, mw = ts(r['ts_utc']), float(r['mw'])
            published.add(t)
            if r['psr'] in FOSSIL:
                F[t] = F.get(t, 0.0) + mw
            if mw >= RUN_MW:
                run_hours[r['eic']] = run_hours.get(r['eic'], 0) + 1
        negp = sorted(t for t, v in prices.items() if v < 0 and t in published)
        f = [F.get(t, 0.0) for t in negp]
        if year == 2024:
            check('N5', 'M', '§II', f'fossil MW in the {len(negp)} negative hours of 2024, published per unit, mean',
                  stated, statistics.fmean(f), n0)
            continue
        mean_all = statistics.fmean(F.get(t, 0.0) for t in published)
        check('N1', 'M', '§II', f'fossil MW in the {len(negp)} negative hours, units published per unit, mean',
              '4,877', statistics.fmean(f), n0)
        check('N2', 'M', '§II', 'the same, median', '4,420', statistics.median(f), n0)
        check('N3', 'M', '§II', 'the same, minimum', '3,077', min(f), n0)
        check('C3', 'C', '§II', 'N1 as a share of the same units\' mean over all 2025 hours ("about a third")', '0.31',
              statistics.fmean(f) / mean_all, n2)
        check('M16-M18', 'M', '§II', 'hours three thermal units ran at >= 10 MW in 2025 (Schwedt SE2 Block 2, '
              'Mittelsbueren 4, Scholven 1)', '8,601 / 8,306 / 8,330',
              [run_hours.get(e, 0) for e in ('11WD8SCHW5X---27', '11WD2BRE4000115K', '11W0-0000-0467-W')],
              lambda v: ' / '.join(f'{x:,}' for x in v))
        if fossil75 is not None:
            common = [t for t in negp if t in fossil75]
            check('N4', 'M', '§II', 'all fossil generation (per type, A75) in those hours, mean MW', '6,697',
                  statistics.fmean(fossil75[t] for t in common), n0)
        else:
            skip('N4', 'M', '§II', 'all fossil generation (per type) in those hours, mean MW', '6,697', 'fetch.py a75')


def section_quoted():
    quoted('P1', '§III, §IV', 'minimum up time of old lignite blocks, in a block marked "cannot be changed by TSOs"',
           '11 hours', 'ENTSO-E, ERAA 2024, Common Data (PEMMDB technical parameters)')
    quoted('P2', '§IV', 'minimum stable level, start-up time, ramps, minimum up and down times listed as',
           '"Not modelled"', 'ENTSO-E, ERAA 2024, Annex 2 (methodology), Table 5')
    quoted('P3', '§II', 'loss of the market premium in negative hours, by commissioning year',
           'before 2016 never; 2016-2020 runs >= 6 h; 2021-2022 >= 4 h; 2023 to 24 Feb 2025 3 h in 2025; '
           'from 25 Feb 2025 every negative period',
           'EEG 2017, 2021 and 2023, sec. 51, with the 2025 amendment (BGBl. 2025 I Nr. 51)')
    quoted('P4', '§II', 'the 2025 ceiling bid (Hoechstwert) for onshore wind', 'EUR 73.50/MWh (7.35 ct/kWh)',
           'Bundesnetzagentur, Festlegung of the Hoechstwerte for 2025')
    quoted('P10', '§VI', 'German solar generation 2025, net', '90.4 TWh',
           'AGEE-Stat, time series on renewable energy in Germany, September 2026 edition, Table 3.1')
    quoted('P11', '§VI', 'of which consumed where produced, never fed into the public grid', '19.5 TWh',
           'AGEE-Stat, the same edition')
    quoted('R4', '§III', 'every German reserve auction (FCR 08:00, aFRR 09:00, mFRR 10:00 on the day before, and the '
           'second rounds) has closed by the 12:00 day-ahead gate', '(a rule)',
           'regelleistung.net, tendering and bidding process; the SDAC gate time')
    quoted('R5', '§III', 'which units hold reserve, by unit or by technology', 'not published',
           'regelleistung.net and ENTSO-E 17.1 publish volumes and prices per control area, not per unit')
    absent('C1', 'C', '§III', 'lignite running at the peak hour over lignite available net of declared outages',
           '78% (8,927 of 11,510 MW)',
           'needs A73, the unit-to-production-unit register (A95) and the outage notices (A80/A77) processed by a '
           'rule this folder does not yet carry')
    absent('H1-H4', 'C', '§IV', 'the EU Transaction Log joined to A73: 26 installations, 47 units, 53.8% of peak-hour '
           'unit output; 13 multi-fuel, 7 combined heat and power', '26 / 47 / 53.8% / 13 / 7',
           'needs a name match between two registers that this folder does not ship')


def main():
    days = json.loads((OWN / 'days.json').read_text())
    pk = peak_days(days)
    state, names = data_state()
    if state == 'missing':
        de25 = None
        for fid, cls, sec, stated, what in ON_PRICES:
            skip(fid, cls, sec, what, stated, NEEDS_DATA)
    else:
        de25 = price_file(DATA / 'e2_zones_2025' / 'DE_LU.csv')
        n0_ = len(RESULTS)
        section_I(days)
        section_II(days, de25)
        section_III_prices(de25, pk)
        multi = all((FETCHED / f'a44_{bz}_2025.csv.gz').exists() and (FETCHED / f'a65_{bz}_2025.csv.gz').exists()
                    for bzs in MULTI.values() for bz in bzs)
        got = [(r['id'], r['stated']) for r in RESULTS[n0_:] if r['status'] != 'SKIP']
        want = [(fid, st) for fid, _, _, st, _ in ON_PRICES if multi or fid not in ('B7', 'B8', 'B9-rank')]
        assert got == want, f'ON_PRICES is out of date: {got}'
    section_III_open(pk)
    section_fetched(de25, pk)
    section_quoted()
    w = max(len(r['id']) for r in RESULTS)
    for r in RESULTS:
        got = r.get('recomputed_as_printed', '')
        tail = (f'stated {r["stated"]}  recomputed {got}' if r['status'] in ('PASS', 'FAIL') else
                f'stated {r["stated"]}  ' + (f'needs {r["needs"]}' if r['status'] == 'SKIP' else
                                             r.get('source') or r.get('why')))
        print(f'{r["status"]:<10} {r["id"]:<{w}}  [{r["class"]}]  {r["section"]:<11} {r["what"]}\n'
              f'{"":<{w + 18}}{tail}')
    count = {s: sum(1 for r in RESULTS if r['status'] == s) for s in ('PASS', 'FAIL', 'SKIP', 'QUOTED', 'NOT IN KIT')}
    print('\n../data/ (A44 prices): ' + {
        'missing': f'NOT FETCHED ({len(names)} of {len(DATA_FILES)} files absent): ' + NEEDS_DATA,
        'ok': f'{len(DATA_FILES)} files, byte for byte the files the essay used (../data/SHA256SUMS)',
        'differs': f'{len(names)} of {len(DATA_FILES)} files DIFFER from the files the essay used (ENTSO-E revises its '
                   f'series after publication); every figure is recomputed from the files as fetched: '
                   + ', '.join(names)}[state])
    print('\n' + '  '.join(f'{k} {v}' for k, v in count.items()))
    (HERE / 'result.json').write_text(json.dumps({'counts': count, 'prices_in_data': {'state': state, 'files': names},
                                                  'checks': RESULTS}, indent=1, default=str) + '\n')
    return 1 if count['FAIL'] else 0


if __name__ == '__main__':
    sys.exit(main())
