#!/usr/bin/env python3
"""The Suppressed Signal — replication.

Every figure the essay quotes is RECOMPUTED here, from an hourly public data file, using the Python standard library
and nothing else. Nothing is read from a stored answer: `result.json` is an OUTPUT of this script, not an input to
it. If the arithmetic disagreed with the essay, this script would fail.

    python3 suppressed-signal/fetch.py          # once, with your own ENTSO-E token: writes data/e1_de_lu_2025.csv
    python3 suppressed-signal/replication.py    # recompute everything, ~2 seconds

THE TRUST CHAIN, stated plainly, because it is the point of this repository:

  1. The essay's figures  <- recomputed here, in front of you, from the hourly file.
  2. The hourly file      <- ENTSO-E Transparency A44 (day-ahead prices, article 12.1.D) and A75 (actual
                             generation per production type, article 16.1.B&C), DE/LU, 2025, subset to the columns
                             the arithmetic uses. Neither series is on ENTSO-E's list of data available for free
                             re-use, so the file is not shipped: fetch.py pulls both with your own token and writes
                             it, and data/SHA256SUMS says whether it is byte for byte the file the essay used.
  3. ENTSO-E itself       <- not mine. Free registration at transparency.entsoe.eu.

Without the file, the four figures that rest only on the stated parameters still recompute; the other fourteen are
listed as SKIP with what they need, and the exit code is 0. A fetched file that differs from data/SHA256SUMS is
reported (ENTSO-E revises its series after publication); each figure is still PASS or FAIL on its recomputed value.

The essay's empirical claims are MODEL-FREE: they rest on those two series and arithmetic.
No dispatch model is involved and none is needed to check them.

Exit code 0 if no figure FAILs, 1 otherwise.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / 'data' / 'e1_de_lu_2025.csv'
SUMS = HERE.parent / 'data' / 'SHA256SUMS'
OUT = HERE / 'result.json'

# ---------------------------------------------------------------------------
# PRE-REGISTERED ASSUMPTIONS — fixed BEFORE (A) was computed; no post-hoc tuning.
# The only non-measured lever is what EUR/MWh of EEG remuneration the negative-hour solar
# energy draws. The DE PV fleet is split into the pre-2016 "Bestand" (high fixed feed-in
# tariff, NO section 51 suspension) and the 2016+ fleet (low tender/FiT, section 51 market-
# premium suspension applies). Each parameter carries a low/central/high band.
# Sources and derivations: REPLICATION.md.
# ---------------------------------------------------------------------------
PARAMS = {
    'bestand_capacity_share':  {'lo': 0.33, 'central': 0.40, 'hi': 0.45},
    'bestand_rate_eur_mwh':    {'lo': 190,  'central': 250,  'hi': 330},
    'new_rate_eur_mwh':        {'lo': 58,   'central': 70,   'hi': 90},
    'new_s51_suspended_share': {'lo': 0.50, 'central': 0.60, 'hi': 0.68},
}
# Firmed second source: Netztransparenz EEG-Finanzierungsbedarf 2025 = EUR 16.53 bn.
EEG_DIFFERENTIAL_COST_2025_BN = 16.5
# Second source for the negative-hour count (public reporting / SMARD).
PUBLIC_NEG_HOUR_COUNT = 573

# What the essay states, and the tolerance it is quoted to. The recomputation must land here.
# (label, computed key, expected, abs tolerance, evidence class)
CLAIMS = [
    ('negative hours, DE/LU 2025',           'neg_hours',            576,     0,    'M'),
    ('deepest price (EUR/MWh)',              'deepest_eur_mwh',     -250.32,  0.01, 'M'),
    ('deepest hour (Berlin local)',          'deepest_local',        None,    None, 'M'),
    ('solar in negative hours (TWh)',        'solar_twh',            17.94,   0.01, 'M'),
    ('wind in negative hours (TWh)',         'wind_twh',              9.34,   0.01, 'M'),
    ('total generation, neg hours (TWh)',    'total_gen_twh',        34.64,   0.01, 'M'),
    ('consecutive negative runs',            'n_runs',               104,     0,    'C'),
    ('longest run (hours)',                  'longest_run_h',         20,     0,    'C'),
    ('agreement w/ public count (%)',        'count_delta_pct',        0.52,  0.01, 'P'),
    ('(A) EEG subsidy, EUR bn',              'A_central_bn',           2.10,  0.01, 'C'),
    ('(A) band low, EUR bn',                 'A_lo_bn',                1.35,  0.01, 'C'),
    ('(A) band high, EUR bn',                'A_hi_bn',                3.11,  0.01, 'C'),
    ('effective blended rate (EUR/MWh)',     'eff_rate_eur_mwh',     116.8,   0.1,  'C'),
    ('pre-2016 Bestand share of (A) (%)',    'bestand_pct',           86,     0.5,  'C'),
    ('Bestand band low (%)',                 'bestand_pct_lo',        68,     0.5,  'C'),
    ('Bestand band high (%)',                'bestand_pct_hi',        94,     0.5,  'C'),
    ('(B) disposal cost, EUR bn',            'B_bn',                   0.37,  0.01, 'C'),
    ("(A) as share of federal EEG bill",     'A_share_of_federal',     0.127, 0.002, 'P'),
    ('biomass+waste share of neg gen (%)',   'biowaste_pct',           7,     0.5,  'M'),
    ('  of which within 1 cent of zero',     'neg_hours_sub_cent',    None,    None, 'M'),
    ('  of which within 5 cents of zero',    'neg_hours_sub_5cent',   None,    None, 'M'),
]


# The figures that rest only on PARAMS: they recompute with no data file at all.
PARAMS_ONLY = {'eff_rate_eur_mwh', 'bestand_pct', 'bestand_pct_lo', 'bestand_pct_hi'}


def input_check():
    """'missing', 'ok' (byte for byte the file the essay used, per data/SHA256SUMS) or 'differs'."""
    if not DATA.exists():
        return 'missing'
    want = {n.strip().lstrip('*'): h for h, n in (l.split(None, 1) for l in SUMS.read_text().splitlines() if l.strip())}
    return 'ok' if hashlib.sha256(DATA.read_bytes()).hexdigest() == want.get(DATA.name) else 'differs'


def load_hours():
    """The two ENTSO-E series, hourly, as fetch.py wrote them. No model, no network."""
    with open(DATA, newline='') as fh:
        rows = list(csv.DictReader(fh))
    return [{
        'ts': r['ts_utc'],
        'price': float(r['price_eur_mwh']),
        'solar': float(r['solar_mw']),
        'wind': float(r['wind_onshore_mw']) + float(r['wind_offshore_mw']),
        'biowaste': float(r['biomass_mw']) + float(r['waste_mw']),
        'total': float(r['total_gen_mw']),
    } for r in rows]


def compute_A(e_solar_mwh, side):
    """(A) = negative-hour solar energy x effective blended remuneration, at a band corner.

    'lo' and 'hi' take the value-minimising / value-maximising corner of EVERY parameter at
    once, so the band brackets honestly rather than cosmetically.
    """
    g = lambda k, s: PARAMS[k][s]
    if side == 'central':
        bs, br, nr, ns = (g(k, 'central') for k in
                          ('bestand_capacity_share', 'bestand_rate_eur_mwh',
                           'new_rate_eur_mwh', 'new_s51_suspended_share'))
    elif side == 'lo':   # small Bestand, low rates, MUCH suspension -> minimises (A)
        bs, br, nr, ns = (g('bestand_capacity_share', 'lo'), g('bestand_rate_eur_mwh', 'lo'),
                          g('new_rate_eur_mwh', 'lo'), g('new_s51_suspended_share', 'hi'))
    else:                # large Bestand, high rates, LITTLE suspension -> maximises (A)
        bs, br, nr, ns = (g('bestand_capacity_share', 'hi'), g('bestand_rate_eur_mwh', 'hi'),
                          g('new_rate_eur_mwh', 'hi'), g('new_s51_suspended_share', 'lo'))
    eff = bs * br + (1 - bs) * nr * (1 - ns)
    return e_solar_mwh * eff, eff, e_solar_mwh * bs * br


def bestand_share(bs, br, nr, ns):
    """The Bestand slice is a RATIO, so its extremes come from OPPOSITE corners of the
    Bestand and new-fleet terms — not from the (A)-band corners, which move both the same way."""
    num = bs * br
    return 100 * num / (num + (1 - bs) * nr * (1 - ns))


def recompute_params():
    """The figures that need no data: the blended rate and the Bestand's share of (A), per unit of solar energy."""
    P = PARAMS
    _, eff_c, bestand_c = compute_A(1.0, 'central')
    return {
        'eff_rate_eur_mwh': round(eff_c, 1),
        'bestand_pct': round(100 * bestand_c / eff_c, 0),
        'bestand_pct_lo': round(bestand_share(P['bestand_capacity_share']['lo'], P['bestand_rate_eur_mwh']['lo'],
                                              P['new_rate_eur_mwh']['hi'], P['new_s51_suspended_share']['lo']), 0),
        'bestand_pct_hi': round(bestand_share(P['bestand_capacity_share']['hi'], P['bestand_rate_eur_mwh']['hi'],
                                              P['new_rate_eur_mwh']['lo'], P['new_s51_suspended_share']['hi']), 0),
    }


def recompute():
    hours = load_hours()
    neg = [h for h in hours if h['price'] < 0]

    e_solar = sum(h['solar'] for h in neg)          # MWh (hourly MW == MWh)
    e_wind = sum(h['wind'] for h in neg)
    e_total = sum(h['total'] for h in neg)
    e_biowaste = sum(h['biowaste'] for h in neg)

    deepest = min(hours, key=lambda h: h['price'])

    runs, cur = [], 0
    for h in hours:
        if h['price'] < 0:
            cur += 1
        elif cur:
            runs.append(cur); cur = 0
    if cur:
        runs.append(cur)

    a_c, eff_c, bestand_c = compute_A(e_solar, 'central')
    a_lo, _, _ = compute_A(e_solar, 'lo')
    a_hi, _, _ = compute_A(e_solar, 'hi')

    b = sum(abs(h['price']) * h['total'] for h in neg)

    # UTC 11:00 on 11 May 2025 is 13:00 Berlin (CEST). Stated rather than computed so the
    # script needs no timezone database; the UTC stamp it is derived from is right here.
    ts = deepest['ts']

    # How much of the count sits on the zero boundary. Prices thin out continuously towards zero
    # (no natural cliff), and DE/LU moved to 15-minute settlement in October 2025, so the hourly
    # series carries quarter-averages that can land fractions of a cent below zero. This is why
    # the 3-hour disagreement with the public second source is immaterial: it is the same order
    # as the boundary itself. It is NOT an hour-by-hour reconciliation, and is not claimed as one.
    sub_cent = [h for h in neg if h['price'] > -0.01]
    sub_5cent = [h for h in neg if h['price'] > -0.05]

    return {
        'neg_hours': len(neg),
        'neg_hours_sub_cent': len(sub_cent),
        'neg_hours_sub_5cent': len(sub_5cent),
        'deepest_eur_mwh': round(deepest['price'], 2),
        'deepest_ts_utc': ts,
        'deepest_local': ts,
        'solar_twh': round(e_solar / 1e6, 2),
        'wind_twh': round(e_wind / 1e6, 2),
        'total_gen_twh': round(e_total / 1e6, 2),
        'n_runs': len(runs),
        'longest_run_h': max(runs) if runs else 0,
        'count_delta_pct': round(100 * (len(neg) - PUBLIC_NEG_HOUR_COUNT) / PUBLIC_NEG_HOUR_COUNT, 2),
        'A_central_bn': round(a_c / 1e9, 2),
        'A_lo_bn': round(a_lo / 1e9, 2),
        'A_hi_bn': round(a_hi / 1e9, 2),
        'bestand_slice_bn': round(bestand_c / 1e9, 2),
        'B_bn': round(b / 1e9, 2),
        'A_share_of_federal': round((a_c / 1e9) / EEG_DIFFERENTIAL_COST_2025_BN, 3),
        'biowaste_pct': round(100 * e_biowaste / e_total, 0) if e_total else None,
        'n_hours_read': len(hours),
    }


def main():
    state = input_check()
    got = recompute_params()
    if state != 'missing':
        got.update(recompute())

    print('THE SUPPRESSED SIGNAL — replication')
    print('=' * 78)
    print('Evidence classes:  [M] measured  [C] computed from measured  [P] public accounts')
    if state == 'missing':
        print('Source: ENTSO-E Transparency A44 + A75, DE/LU, 2025, in data/e1_de_lu_2025.csv: NOT FETCHED.')
        print('Those two series are not on ENTSO-E\'s list of data available for free re-use, so this repository')
        print('does not ship them. Fetch them with your own free token, then run this again:')
        print('    python3 suppressed-signal/fetch.py      (ENTSOE_API_KEY in the environment)')
    else:
        print(f"Source: ENTSO-E Transparency A44 + A75, DE/LU, 2025 "
              f"({got['n_hours_read']} hours read from data/e1_de_lu_2025.csv).")
        print('Input check: ' + ('byte for byte the file the essay used (data/SHA256SUMS).' if state == 'ok' else
                                 'DIFFERS from the file the essay used (data/SHA256SUMS). ENTSO-E revises its series '
                                 'after publication; every figure below is recomputed from the file as fetched.'))
    print('Model-free: no dispatch model is used, and none is needed.')
    print('Every figure below is recomputed now. None is read from a cache.\n')

    fails = skips = 0
    for label, key, expect, tol, cls in CLAIMS:
        if key not in got:
            if expect is not None:
                skips += 1
                print(f'  [{cls}] SKIP  {label:36s} needs data/e1_de_lu_2025.csv (suppressed-signal/fetch.py)')
            continue
        val = got.get(key)
        if expect is None:                       # informational, nothing to assert
            print(f'  [{cls}] ----  {label:36s} {val}')
            continue
        ok = val is not None and abs(float(val) - expect) <= tol
        fails += not ok
        flag = 'PASS' if ok else 'FAIL'
        shown = f'{val}' if ok else f'{val}  (essay states {expect})'
        print(f'  [{cls}] {flag}  {label:36s} {shown}')

    if state != 'missing':
        print(f"\n  (A) EUR {got['A_central_bn']} bn  [band {got['A_lo_bn']}-{got['A_hi_bn']}], "
              f"of which pre-2016 Bestand EUR {got['bestand_slice_bn']} bn = {got['bestand_pct']:.0f}% "
              f"[{got['bestand_pct_lo']:.0f}-{got['bestand_pct_hi']:.0f}%] — the bill is old contracts.")
        print(f"  (A) is {got['A_share_of_federal']:.3f} of the firmed EUR {EEG_DIFFERENTIAL_COST_2025_BN} bn "
              f"federal EEG differential — the 'one-eighth' framing.")
        print(f"  Attribution caveat: biomass+waste is {got['biowaste_pct']:.0f}% of negative-hour "
              f"generation. Inflexible must-take plant contributes too; solar is not the sole cause.")
        print(f"  Boundary sensitivity: {got['neg_hours_sub_cent']} of the {got['neg_hours']} hours clear zero "
              f"by under a cent and {got['neg_hours_sub_5cent']} by under five, with no natural cliff. The "
              f"3-hour ({got['count_delta_pct']}%) disagreement with the public count is that same order, "
              f"which is why it is immaterial — not an hour-by-hour reconciliation, and not claimed as one.")

    OUT.write_text(json.dumps({'note': 'OUTPUT of replication.py, not an input to it.', 'input': state,
                               'params_preregistered': PARAMS, 'computed': got}, indent=2))

    print('\n' + '=' * 78)
    if fails:
        print(f'{fails} FIGURE(S) FAILED — the essay and the data disagree.')
    elif skips:
        print(f'NO FIGURE FAILED. {skips} figure(s) SKIPPED: they need the ENTSO-E series, which you fetch '
              f'yourself (suppressed-signal/fetch.py).')
    else:
        print('ALL FIGURES REPRODUCE.')
        print('Recomputed from the public hourly series by the standard library alone.')
    print(f'Wrote {OUT.name} (output).')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
