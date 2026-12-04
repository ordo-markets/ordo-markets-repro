"""broken-thermostat/fetch.py: fetch the hourly ENTSO-E series The Broken Thermostat is computed on.

The essay's figures rest on ENTSO-E day-ahead prices (A44, Transparency Regulation article 12.1.D) and actual
generation per production type (A75, article 16.1.B&C). Neither is on ENTSO-E's list of data available for free
re-use, so this repository does not ship them. This script fetches them with YOUR OWN token and writes, under
../data/, exactly the files the essay was computed on:

    data/e2_zones_2025/<ZONE>.csv     33 zones, 2025: price, solar, wind, total generation       (parts 1-2)
    data/e2_history/<ZONE>_<YEAR>.csv DE_LU 2019-2025, ES and FR 2016-2025: price, solar, total   (part 3)
    data/e2_daily/<ZONE>_2025.csv     DE_LU and FR, 2025, local date and hour: price, solar      (part 4)

    pip install -r requirements.txt
    export ENTSOE_API_KEY=...            # free: transparency.entsoe.eu -> register -> API token
    python3 broken-thermostat/fetch.py                  # all of it: about 120 yearly requests
    python3 broken-thermostat/fetch.py --only history   # or zones, daily
    python3 broken-thermostat/fetch.py --verify         # no token: compare data/ with data/SHA256SUMS

data/SHA256SUMS holds the sha256 of each file as the essay used it. A file that matches is kept and not fetched
again, so an interrupted run resumes. `cd data && shasum -a 256 -c SHA256SUMS` checks the same thing.
*Who Pays the Battery* reads the 2025 zone files and DE_LU 2022 and 2024 from here too.

The token is read from the environment and is never printed or written.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / 'data'
SUMS = DATA / 'SHA256SUMS'
TZ = {'DE_LU': 'Europe/Berlin', 'ES': 'Europe/Madrid', 'FR': 'Europe/Paris'}
WINDOW_TZ = 'Europe/Brussels'          # the 2025 zone files run on the CET calendar year, whatever the zone
P_ROUND, G_ROUND = 6, 1                # quarter-hour DE/LU prices carry 4 dp; three hours sit at -0.0025


# ------------------------------------------------------------------ the list and the check
def sums():
    """{path relative to data/: sha256} from data/SHA256SUMS."""
    out = {}
    for line in SUMS.read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            h, name = line.split(None, 1)
            out[name.strip().lstrip('*')] = h
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def verify(names):
    S = sums()
    bad = 0
    for n in names:
        p = DATA / n
        st = 'missing' if not p.exists() else ('ok' if sha256(p) == S[n] else 'DIFFERS')
        bad += st != 'ok'
        print(f'  {st:<8} data/{n}')
    print(f'{len(names) - bad} of {len(names)} files match data/SHA256SUMS')
    return 1 if bad else 0


# ------------------------------------------------------------------ transforms (pandas in, rows out)
def first_col(d):
    return d.iloc[:, 0] if hasattr(d, 'columns') else d


def utc(s):
    """Index to UTC; a stamp published twice keeps its first value."""
    import pandas as pd
    s = s.copy()
    s.index = pd.to_datetime(s.index, utc=True)
    return s[~s.index.duplicated()]


def hourly_price(raw):
    """A44 at 15 or 60 minutes -> the mean of each UTC hour."""
    s = utc(first_col(raw).astype(float))
    return s.groupby(s.index.floor('h')).mean()


def actual(gen):
    """query_generation's frame -> its 'Actual Aggregated' columns, at the hour, by production type."""
    import pandas as pd
    if isinstance(gen.columns, pd.MultiIndex):
        gen = gen.xs('Actual Aggregated', axis=1, level=1)
    return gen.apply(pd.to_numeric, errors='coerce').resample('1h').mean()


def col(g, name):
    import pandas as pd
    return g[name] if name in g.columns else pd.Series(0.0, index=g.index)


def write(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def zone_rows(p_raw, gen):
    """e2_zones_2025: the hours with both series; generation gaps read 0; total = sum of positive types."""
    p, g = hourly_price(p_raw), utc(actual(gen))
    idx = p.index.intersection(g.index)
    p, g = p.reindex(idx), g.reindex(idx).fillna(0)
    solar, wind = col(g, 'Solar'), col(g, 'Wind Onshore') + col(g, 'Wind Offshore')
    total = g.clip(lower=0).sum(axis=1)
    return [(t.isoformat(), round(float(p[t]), P_ROUND), round(float(solar[t]), G_ROUND),
             round(float(wind[t]), G_ROUND), round(float(total[t]), G_ROUND)) for t in idx]


def history_rows(p_raw, gen):
    """e2_history: the price as published (no hourly mean) on the hours that have generation."""
    p, g = utc(first_col(p_raw).astype(float)), utc(actual(gen))
    if 'Solar' not in g.columns:
        return None
    idx = p.index.intersection(g.index)
    p, g = p.reindex(idx), g.reindex(idx)
    total = g.clip(lower=0).sum(axis=1)
    return [(t.isoformat(), round(float(p[t]), P_ROUND), round(float(g['Solar'][t]), G_ROUND),
             round(float(total[t]), G_ROUND)) for t in idx]


def daily_rows(p_raw, gen, tz):
    """e2_daily: every published price with its local date and hour; solar where generation has the same stamp,
    else blank."""
    import pandas as pd
    p, g = utc(first_col(p_raw).astype(float)), utc(actual(gen))
    loc = p.index.tz_convert(tz)
    solar = g['Solar'].reindex(p.index).clip(lower=0)
    return [(str(loc[i].date()), int(loc[i].hour), round(float(p.iloc[i]), P_ROUND),
             '' if pd.isna(solar.iloc[i]) else round(float(solar.iloc[i]), G_ROUND)) for i in range(len(p.index))]


# ------------------------------------------------------------------ the fetches
def client():
    from entsoe import EntsoePandasClient
    key = os.environ.get('ENTSOE_API_KEY')
    if not key:
        raise SystemExit('set ENTSOE_API_KEY to your own ENTSO-E token (free: transparency.entsoe.eu)')
    return EntsoePandasClient(api_key=key, retry_count=3, retry_delay=10, timeout=180)


class Year:
    """One zone-year from ENTSO-E, each series fetched once and kept for the next file that needs it."""

    def __init__(self, c):
        self.c, self.memo = c, {}

    def get(self, what, zone, year, tz):
        import pandas as pd
        k = (what, zone, year, tz)
        if k not in self.memo:
            s, e = pd.Timestamp(f'{year}-01-01', tz=tz), pd.Timestamp(f'{year + 1}-01-01', tz=tz)
            self.memo[k] = (self.c.query_day_ahead_prices(zone, start=s, end=e) if what == 'price' else
                            self.c.query_generation(zone, start=s, end=e, psr_type=None))
        return self.memo[k]


def build(name, Y):
    part, stem = name.split('/')
    stem = stem[:-len('.csv')]
    if part == 'e2_zones_2025':
        return ['ts_utc', 'price_eur_mwh', 'solar_mw', 'wind_mw', 'total_gen_mw'], zone_rows(
            Y.get('price', stem, 2025, WINDOW_TZ), Y.get('gen', stem, 2025, WINDOW_TZ))
    zone, year = stem.rsplit('_', 1)
    year = int(year)
    if part == 'e2_history':
        return ['ts_utc', 'price_eur_mwh', 'solar_mw', 'total_gen_mw'], history_rows(
            Y.get('price', zone, year, TZ[zone]), Y.get('gen', zone, year, TZ[zone]))
    return ['local_date', 'local_hour', 'price_eur_mwh', 'solar_mw'], daily_rows(
        Y.get('price', zone, year, TZ[zone]), Y.get('gen', zone, year, TZ[zone]), TZ[zone])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--only', choices=('zones', 'history', 'daily'))
    ap.add_argument('--verify', action='store_true', help='compare data/ with data/SHA256SUMS; no token, no fetch')
    a = ap.parse_args(argv)
    parts = {'zones': 'e2_zones_2025/', 'history': 'e2_history/', 'daily': 'e2_daily/'}
    want = [n for n in sums() if n.startswith(tuple(parts.values()))]
    if a.only:
        want = [n for n in want if n.startswith(parts[a.only])]
    if a.verify:
        return verify(want)
    S, Y = sums(), Year(client())
    for n in want:
        p = DATA / n
        if p.exists() and sha256(p) == S[n]:
            print(f'  kept     data/{n}', flush=True)
            continue
        header, rows = build(n, Y)
        if rows is None:
            print(f'  NO SOLAR data/{n}: ENTSO-E returned no Solar column', flush=True)
            continue
        write(p, header, rows)
        print(f"  {'ok' if sha256(p) == S[n] else 'DIFFERS':<8} data/{n}", flush=True)
    return verify(want)


if __name__ == '__main__':
    sys.exit(main())
