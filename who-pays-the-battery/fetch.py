"""who-pays-the-battery/fetch.py: fetch the ENTSO-E series this folder may not ship.

Most of the figures in *Who Pays the Battery* recompute from the day-ahead prices in this repository's
data/ folder, which broken-thermostat/fetch.py fetches (see REPLICATION.md). The rest need further series
that ENTSO-E does not list for free re-use either, so they are not shipped here. This script fetches them with YOUR OWN token into
who-pays-the-battery/fetched/, and replication.py then checks those figures too.

    pip install -r who-pays-the-battery/requirements.txt
    export ENTSOE_API_KEY=...            # free: transparency.entsoe.eu -> register -> API token
    python3 who-pays-the-battery/fetch.py prices    # A44 + A65 for DK, IT, NO, SE bidding zones (B7, B8)
    python3 who-pays-the-battery/fetch.py a75       # A75 generation per type, DE-LU (M12, M13, M15, N4)
    python3 who-pays-the-battery/fetch.py a73       # A73 per unit, four German control areas (N1-N3, N6, M16-M18)
    python3 who-pays-the-battery/fetch.py a73 --year 2024                                              # (N5)

A73 is one request per control area and day, 1,460 requests for 2025. Interrupted runs resume: each
finished day is kept under fetched/raw/. The token is read from the environment and never printed or
written.

Every series is written as hourly means in UTC hours (ENTSO-E publishes several at 15 minutes).
"""
from __future__ import annotations

import argparse
import gzip
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'fetched'
YEAR = 2025
MULTI = {'DK': ['DK_1', 'DK_2'], 'IT': ['IT_NORD', 'IT_CNOR', 'IT_CSUD', 'IT_SUD', 'IT_SICI', 'IT_SARD'],
         'NO': ['NO_1', 'NO_2', 'NO_3', 'NO_4', 'NO_5'], 'SE': ['SE_1', 'SE_2', 'SE_3', 'SE_4']}
A73_AREAS = ('DE_TENNET', 'DE_50HZ', 'DE_AMPRION', 'DE_TRANSNET')   # DE_LU returns nothing for A73


# ------------------------------------------------------------------ transforms (pandas in, rows out)
def _utc_hour(idx):
    import pandas as pd
    return pd.DatetimeIndex(idx).tz_convert('UTC').floor('h')


def hourly(series):
    """A tz-aware series at 15 or 60 minutes -> its hourly mean, indexed by the UTC hour."""
    s = series.astype(float).copy()
    s.index = _utc_hour(s.index)
    return s.groupby(level=0).mean().dropna()


def series_rows(series):
    return [(t.strftime('%Y-%m-%dT%H:%M:%SZ'), float(v)) for t, v in hourly(series).items()]


def a75_rows(gen, consumption=None):
    """query_generation's frame -> (ts_utc, series, mw). Columns are (type, 'Actual Aggregated' or
    'Actual Consumption') or, flat, the type alone (generation). Pumped-storage consumption becomes
    the series 'Hydro Pumped Storage consumption'."""
    import pandas as pd
    out = []
    cols = {}
    for c in gen.columns:
        if isinstance(c, tuple):
            typ, kind = c[0], c[1]
            name = typ if kind == 'Actual Aggregated' else (f'{typ} consumption' if kind == 'Actual Consumption'
                                                          else None)
        else:
            name = c
        if name is not None:
            cols[name] = gen[c]
    if consumption is not None:
        cols['Hydro Pumped Storage consumption'] = consumption
    for name in sorted(cols):
        s = pd.to_numeric(cols[name], errors='coerce')
        if name.endswith(' consumption'):
            s = s.fillna(0.0)
        for t, v in series_rows(s):
            out.append((t, name, v))
    return out


def a73_rows(day_frames):
    """query_generation_per_plant frames, columns 'name|production type|kind|EIC' -> (ts_utc, eic, psr, mw):
    the hourly mean of each unit's 'Actual Aggregated' values; a unit-hour published by two control
    areas keeps the larger value."""
    import pandas as pd
    parts = []
    for df in day_frames:
        keep = [c for c in df.columns if len(c.split('|')) >= 4 and c.split('|')[2] == 'Actual Aggregated']
        if not keep:
            continue
        d = df[keep].astype(float).copy()
        d.index = _utc_hour(d.index)
        d = d.groupby(level=0).mean()
        s = d.stack().rename('mw').reset_index()
        s.columns = ['ts_utc', 'col', 'mw']
        s['psr'] = s.col.str.split('|').str[1]
        s['eic'] = s.col.str.split('|').str[3]
        parts.append(s[['ts_utc', 'eic', 'psr', 'mw']])
    u = pd.concat(parts).groupby(['ts_utc', 'eic', 'psr'], as_index=False).mw.max()
    return [(t.strftime('%Y-%m-%dT%H:%M:%SZ'), e, p, float(m)) for t, e, p, m in u.itertuples(index=False)]


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, 'wt', newline='') as f:
        f.write(','.join(header) + '\n')
        for r in rows:
            f.write(','.join(repr(x) if isinstance(x, float) else str(x) for x in r) + '\n')


# ------------------------------------------------------------------ the fetches
def client():
    from entsoe import EntsoePandasClient
    key = os.environ.get('ENTSOE_API_KEY')
    if not key:
        raise SystemExit('set ENTSOE_API_KEY to your own ENTSO-E token')
    return EntsoePandasClient(api_key=key, retry_count=3, retry_delay=10, timeout=120)


def _year(year, tz='Europe/Berlin'):
    import pandas as pd
    return pd.Timestamp(f'{year}-01-01', tz=tz), pd.Timestamp(f'{year + 1}-01-01', tz=tz)


def fetch_prices(c, out):
    import pandas as pd
    s, e = _year(YEAR)
    for bzs in MULTI.values():
        for bz in bzs:
            write_csv(out / f'a44_{bz}_{YEAR}.csv.gz', ['ts_utc', 'price_eur_mwh'],
                      series_rows(c.query_day_ahead_prices(bz, start=s, end=e)))
            parts, a = [], s
            while a < e:                                   # actual total load, in two-week pieces
                b = min(a + pd.Timedelta(days=14), e)
                ld = c.query_load(bz, start=a, end=b)
                parts.append(ld.iloc[:, 0] if hasattr(ld, 'columns') else ld)
                a = b
            ld = pd.concat(parts).sort_index()
            write_csv(out / f'a65_{bz}_{YEAR}.csv.gz', ['ts_utc', 'load_mw'],
                      series_rows(ld[~ld.index.duplicated()]))
            print(bz, flush=True)


def fetch_a75(c, out):
    s, e = _year(YEAR)
    gen = c.query_generation('DE_LU', start=s, end=e, psr_type=None)
    write_csv(out / f'a75_DE_LU_{YEAR}.csv.gz', ['ts_utc', 'series', 'mw'], a75_rows(gen))


def fetch_a73(c, out, year):
    import pandas as pd
    from entsoe.exceptions import NoMatchingDataError
    raw = out / 'raw' / f'a73_{year}'
    for day in pd.date_range(f'{year}-01-01', f'{year}-12-31', freq='D'):
        for area in A73_AREAS:
            p = raw / area / f'{day:%Y-%m-%d}.pkl'
            if p.exists() or p.with_suffix('.empty').exists():
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            a = pd.Timestamp(day, tz='Europe/Brussels')
            try:
                df = c.query_generation_per_plant(area, start=a, end=a + pd.Timedelta(days=1), include_eic=True)
            except NoMatchingDataError:
                p.with_suffix('.empty').write_text('no data\n')
                continue
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = ['|'.join(str(x) for x in col) for col in df.columns]
            df.to_pickle(p)
            time.sleep(0.2)
        print(day.date(), flush=True)
    frames = [pd.read_pickle(p) for p in sorted(raw.glob('*/*.pkl'))]
    write_csv(out / f'a73_DE_{year}.csv.gz', ['ts_utc', 'eic', 'psr', 'mw'], a73_rows(frames))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('what', choices=('prices', 'a75', 'a73'))
    ap.add_argument('--year', type=int, default=YEAR, help='a73 only: 2025 (default) or 2024')
    a = ap.parse_args(argv)
    c = client()
    if a.what == 'prices':
        fetch_prices(c, OUT)
    elif a.what == 'a75':
        fetch_a75(c, OUT)
    else:
        fetch_a73(c, OUT, a.year)


if __name__ == '__main__':
    sys.exit(main())
