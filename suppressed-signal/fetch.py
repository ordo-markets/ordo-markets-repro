"""suppressed-signal/fetch.py: fetch the hourly ENTSO-E series The Suppressed Signal is computed on.

The essay's figures rest on two ENTSO-E series for DE/LU in 2025: day-ahead prices (A44, Transparency Regulation
article 12.1.D) and actual generation per production type (A75, article 16.1.B&C). Neither is on ENTSO-E's list of
data available for free re-use, so this repository does not ship them. This script fetches both with YOUR OWN
token and writes ../data/e1_de_lu_2025.csv, the file the essay was computed on: one row per UTC hour with the
price (the mean of the hour's quarter-hours from October 2025), solar, onshore and offshore wind, biomass, waste,
and total generation (the sum of every production type's positive output).

    pip install -r requirements.txt
    export ENTSOE_API_KEY=...            # free: transparency.entsoe.eu -> register -> API token
    python3 suppressed-signal/fetch.py             # two yearly requests, a minute or two
    python3 suppressed-signal/fetch.py --verify    # no token: compare the file with data/SHA256SUMS

data/SHA256SUMS holds the sha256 of the file as the essay used it; `cd data && shasum -a 256 -c SHA256SUMS`
checks the same thing. The token is read from the environment and is never printed or written.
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
NAME = 'e1_de_lu_2025.csv'
P_ROUND, G_ROUND = 6, 1                # quarter-hour prices carry 4 dp; three negative hours sit at -0.0025


def expected():
    for line in (DATA / 'SHA256SUMS').read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            h, n = line.split(None, 1)
            if n.strip().lstrip('*') == NAME:
                return h
    raise SystemExit(f'{NAME} is not listed in data/SHA256SUMS')


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify():
    p = DATA / NAME
    st = 'missing' if not p.exists() else ('ok' if sha256(p) == expected() else 'DIFFERS')
    print(f'  {st:<8} data/{NAME}')
    return 0 if st == 'ok' else 1


def rows(p_raw, gen):
    """The hours with both series. Price: mean of each UTC hour. Generation: 'Actual Aggregated' per type, hourly
    mean; a gap stays a gap (nan). Total: the sum of the positive values of every type."""
    import pandas as pd
    p = p_raw.iloc[:, 0] if hasattr(p_raw, 'columns') else p_raw
    p = p.astype(float)
    p.index = pd.to_datetime(p.index, utc=True)
    p = p[~p.index.duplicated()]
    p = p.groupby(p.index.floor('h')).mean()
    if isinstance(gen.columns, pd.MultiIndex):
        gen = gen.xs('Actual Aggregated', axis=1, level=1)
    g = gen.apply(pd.to_numeric, errors='coerce').resample('1h').mean()
    g.index = pd.to_datetime(g.index, utc=True)
    g = g[~g.index.duplicated()]
    idx = p.index.intersection(g.index)
    p, g = p.reindex(idx), g.reindex(idx)
    total = g.clip(lower=0).sum(axis=1)

    def c(name):
        return g[name] if name in g.columns else pd.Series(0.0, index=g.index)

    return [(t.isoformat(), round(float(p[t]), P_ROUND), round(float(c('Solar')[t]), G_ROUND),
             round(float(c('Wind Onshore')[t]), G_ROUND), round(float(c('Wind Offshore')[t]), G_ROUND),
             round(float(c('Biomass')[t]), G_ROUND), round(float(c('Waste')[t]), G_ROUND),
             round(float(total[t]), G_ROUND)) for t in idx]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--verify', action='store_true', help='compare data/ with data/SHA256SUMS; no token, no fetch')
    a = ap.parse_args(argv)
    if a.verify:
        return verify()
    import pandas as pd
    from entsoe import EntsoePandasClient
    key = os.environ.get('ENTSOE_API_KEY')
    if not key:
        raise SystemExit('set ENTSOE_API_KEY to your own ENTSO-E token (free: transparency.entsoe.eu)')
    c = EntsoePandasClient(api_key=key, retry_count=3, retry_delay=10, timeout=180)
    s, e = pd.Timestamp('2025-01-01', tz='Europe/Berlin'), pd.Timestamp('2026-01-01', tz='Europe/Berlin')
    out = rows(c.query_day_ahead_prices('DE_LU', start=s, end=e),
               c.query_generation('DE_LU', start=s, end=e, psr_type=None))
    DATA.mkdir(exist_ok=True)
    with open(DATA / NAME, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['ts_utc', 'price_eur_mwh', 'solar_mw', 'wind_onshore_mw', 'wind_offshore_mw', 'biomass_mw',
                    'waste_mw', 'total_gen_mw'])
        w.writerows(out)
    return verify()


if __name__ == '__main__':
    sys.exit(main())
