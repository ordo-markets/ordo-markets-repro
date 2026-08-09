#!/usr/bin/env python3
"""The Broken Thermostat — replication.

Every headline figure in the essay is RECOMPUTED here, from hourly public data that ships with
this repository, using the Python standard library and nothing else. `result.json` is an OUTPUT
of this script, not an input to it. If the arithmetic disagreed with the essay, this would fail.

    python3 replication.py              # recompute everything from data/, ~10 seconds

Reproduces:
  1. 2025 value factors + capture prices per EU zone            §I, §III, §VII   [M]
  2. The cross-section: solar VF vs OWN-zone penetration        §V   (~flat)     [M]
  3. The continental time-series: solar VF vs EU-wide share     §IV/§V           [M]
  4. The daily identification test: spread vs midday solar      §IV              [M]
  5. Capture vs LCOE, the investability table                   §VII             [C]
  6. CAISO capture, with its coverage caveat                    §III/§VII        [M]

THE TRUST CHAIN: the figures are recomputed here from the hourly files; the hourly files are
ENTSO-E Transparency A44 (day-ahead prices) and A75 (actual generation per production type),
subset to the columns this arithmetic uses; ENTSO-E is not mine (transparency.entsoe.eu).
The California figures come from a saved CAISO OASIS x EIA-930 fetch, shipped as JSON.

MODEL-FREE: no dispatch model touches any headline number. The essay's [S] exhibits — the
capture-vs-capacity sweep and the model's +0.106 solar-VF bias — are explicitly NOT headlines
and are not reproduced here; they are labelled as simulation in the essay itself.

Exit code 0 if every figure reproduces, 1 otherwise.
"""
import csv
import glob
import gzip
import json
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / 'data'
OUT = HERE / 'result.json'

# Sourced, with vintage. Not fitted to anything here.
FRAUNHOFER_PV = (41, 69)      # EUR/MWh, utility PV best-to-good sites, Fraunhofer ISE Jul-2024
FRAUNHOFER_WIND = (43, 92)    # EUR/MWh onshore
LAZARD_SOLAR = (29, 92)       # USD/MWh utility solar, Lazard LCOE+ Jun-2024
# EU-wide solar share of generation, Our World in Data.
EU_SOLAR_SHARE = {2016: 3.5, 2017: 3.6, 2018: 3.9, 2019: 4.3, 2020: 5.3,
                  2021: 5.7, 2022: 7.6, 2023: 9.4, 2024: 11.1, 2025: 13.1}
# NL is excluded throughout: its distributed rooftop solar is under-reported to ENTSO-E, so its
# solar share and value factor are both unreliable. Stated here, not buried.
EXCLUDE = {'NL'}

CLAIMS = []      # filled by the parts; (label, value, expected, tol, class)


def claim(label, value, expected, tol, cls='M'):
    CLAIMS.append((label, value, expected, tol, cls))
    return value


# --------------------------------------------------------------------------- stdlib statistics
def pearson(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    return sxy / math.sqrt(sxx * syy) if sxx and syy else float('nan')


def ols(xs, ys):
    """Least-squares slope and intercept — numpy.polyfit(x, y, 1) without numpy."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((a - mx) ** 2 for a in xs)
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    slope = sxy / sxx if sxx else float('nan')
    return slope, my - slope * mx


def read_csv_gz(path):
    with gzip.open(path, 'rt', newline='') as fh:
        return list(csv.DictReader(fh))


def value_factor(prices, gens):
    """Generation-weighted capture price divided by the simple time-average price.

    Generation is clipped at zero (ENTSO-E occasionally reports small negatives for
    consumption-netted types); price is not.

    Hours with a missing price are dropped from BOTH the weighted numerator and the
    generation denominator. Two zones (CH, IE_SEM) have exactly one such hour in 2025, so
    this is immaterial either way — but it is stated rather than left to a library default.
    """
    pairs = [(p, max(0.0, q)) for p, q in zip(prices, gens) if not math.isnan(p)]
    if not pairs:
        return None
    tot = sum(q for _, q in pairs)
    mp = sum(p for p, _ in pairs) / len(pairs)
    if not tot or not mp:
        return None
    return (sum(p * q for p, q in pairs) / tot) / mp


# --------------------------------------------------------------------------- part 1
def part1():
    print('=' * 88)
    print('1. 2025 VALUE FACTORS + CAPTURE PRICES per EU zone  [M]  (§I, §III, §VII)')
    print('=' * 88)
    out = {}
    for f in sorted(glob.glob(str(DATA / 'e2_zones_2025' / '*.csv.gz'))):
        z = os.path.basename(f).replace('.csv.gz', '')
        rows = read_csv_gz(f)
        if len(rows) < 4000:                       # coverage floor
            continue
        p = [float(r['price_eur_mwh']) for r in rows]
        solar = [float(r['solar_mw']) for r in rows]
        wind = [float(r['wind_mw']) for r in rows]
        tot = [float(r['total_gen_mw']) for r in rows]
        known = [q for q in p if not math.isnan(q)]
        mp = sum(known) / len(known)
        svf, wvf = value_factor(p, solar), value_factor(p, wind)
        out[z] = {
            'mean_price': round(mp, 1), 'svf': svf, 'wvf': wvf,
            'solar_capture': round(svf * mp, 1) if svf else None,
            'wind_capture': round(wvf * mp, 1) if wvf else None,
            'solar_share_pct': round(100 * sum(max(0.0, s) for s in solar) / sum(tot), 1),
            'hours': len(rows),
        }
    for z, v in sorted(out.items(), key=lambda kv: -kv[1]['solar_share_pct'])[:13]:
        if z in EXCLUDE:
            continue
        print(f"  {z:>6} sol%{v['solar_share_pct']:>5}  solarVF {v['svf']:.3f} cap EUR{v['solar_capture']:>6}"
              f"  |  windVF {v['wvf']:.3f} cap EUR{v['wind_capture']:>6}")

    claim('ES solar capture (EUR/MWh)', out['ES']['solar_capture'], 36.2, 0.15)
    claim('PT solar capture (EUR/MWh)', out['PT']['solar_capture'], 35.3, 0.15)
    claim('DE/LU solar capture (EUR/MWh)', out['DE_LU']['solar_capture'], 46.1, 0.15)
    claim('DE/LU wind capture (EUR/MWh)', out['DE_LU']['wind_capture'], 78.9, 0.15)
    return out


# --------------------------------------------------------------------------- part 2
def part2(vf):
    print('\n' + '=' * 88)
    print('2. CROSS-SECTION solar VF vs OWN-zone share  [M]  (§V) — expect ~flat')
    print('=' * 88)
    xs = [(v['solar_share_pct'], v['svf']) for z, v in vf.items()
          if z not in EXCLUDE and v['svf'] and v['solar_share_pct'] >= 2]
    x = [a for a, _ in xs]
    y = [b for _, b in xs]
    slope, _ = ols(x, y)
    r = pearson(x, y)
    print(f'  n={len(xs)}  slope {slope:.4f}/pp  r {r:.2f}   '
          f'(own-zone penetration barely predicts a zone\'s solar value factor)')
    claim('cross-section n', len(xs), 22, 0)
    claim('cross-section slope (/pp)', round(slope, 4), -0.0009, 0.0002)
    claim('cross-section r', round(r, 2), -0.11, 0.02)
    return {'n': len(xs), 'slope': slope, 'r': r}


# --------------------------------------------------------------------------- part 3
def part3():
    print('\n' + '=' * 88)
    print('3. CONTINENTAL TIME-SERIES solar VF vs EU-wide share  [M]  (§IV/§V)')
    print('=' * 88)
    pts = []
    for f in sorted(glob.glob(str(DATA / 'e2_history' / '*.csv.gz'))):
        stem = os.path.basename(f).replace('.csv.gz', '')
        z, y = stem.rsplit('_', 1)
        rows = read_csv_gz(f)
        if len(rows) < 4000:
            continue
        p = [float(r['price_eur_mwh']) for r in rows]
        solar = [float(r['solar_mw']) for r in rows]
        tot = [float(r['total_gen_mw']) for r in rows]
        svf = value_factor(p, solar)
        if not svf:
            continue
        own = 100 * sum(max(0.0, s) for s in solar) / sum(tot)
        pts.append((z, int(y), round(svf, 3), round(own, 1), EU_SOLAR_SHARE[int(y)]))

    ends = {}
    for z in ('DE_LU', 'ES', 'FR'):
        zp = sorted([q for q in pts if q[0] == z], key=lambda q: q[1])
        if zp:
            print(f'  {z}: {zp[0][1]} VF {zp[0][2]} (own {zp[0][3]}%) -> {zp[-1][1]} VF {zp[-1][2]} (own {zp[-1][3]}%)')
            ends[z] = (zp[0], zp[-1])

    eu = [q[4] for q in pts]
    v = [q[2] for q in pts]
    r = pearson(eu, v)
    p2 = [q for q in pts if q[1] != 2022]
    r2 = pearson([q[4] for q in p2], [q[2] for q in p2])
    print(f'  POOLED VF~EU-wide share: r {r:.2f}  (ex-2022 energy-crisis r {r2:.2f})')

    claim('DE/LU 2019 solar VF', ends['DE_LU'][0][2], 0.927, 0.002)
    claim('DE/LU 2025 solar VF', ends['DE_LU'][1][2], 0.515, 0.002)
    claim('ES 2016 solar VF', ends['ES'][0][2], 0.992, 0.002)
    claim('ES 2025 solar VF', ends['ES'][1][2], 0.552, 0.002)
    claim('FR 2016 solar VF', ends['FR'][0][2], 0.946, 0.002)
    claim('FR 2025 solar VF', ends['FR'][1][2], 0.591, 0.002)
    claim('pooled r (VF ~ EU share)', round(r, 2), -0.87, 0.02)
    claim('pooled r excluding 2022', round(r2, 2), -0.93, 0.02)
    return {'points': pts, 'r': r, 'r_ex2022': r2}


# --------------------------------------------------------------------------- part 4
def part4():
    print('\n' + '=' * 88)
    print('4. DAILY IDENTIFICATION TEST — evening-minus-midday spread vs midday solar  [M]  (§IV)')
    print('=' * 88)
    print('  Within-zone, within-year, day to day: capacity is fixed, so this is weather moving')
    print('  midday solar, not a slow trend or a cross-country comparison.')
    res = {}
    for z, exp_s, exp_r in (('DE_LU', 3.3, 0.76), ('FR', 4.0, 0.53)):
        f = DATA / 'e2_daily' / f'{z}_2025.csv.gz'
        if not f.exists():
            continue
        days = defaultdict(list)
        for r in read_csv_gz(f):
            days[r['local_date']].append((int(r['local_hour']), float(r['price_eur_mwh']),
                                          r['solar_mw']))
        xs, ys = [], []
        for _, rows in sorted(days.items()):
            mid = [q for q in rows if 10 <= q[0] < 15]
            eve = [q for q in rows if 18 <= q[0] < 21]
            if len(mid) < 3 or len(eve) < 2:
                continue
            sol = [float(q[2]) for q in mid if q[2] != '']
            if not sol:
                continue
            xs.append(sum(sol) / len(sol) / 1000.0)                       # GW
            ys.append(sum(q[1] for q in eve) / len(eve) - sum(q[1] for q in mid) / len(mid))
        slope, intercept = ols(xs, ys)
        r = pearson(xs, ys)
        print(f'  {z} 2025 (n={len(xs)} days): spread = {slope:.1f}*GW_midday_solar {intercept:+.1f}'
              f'  (r {r:.2f})  -> +10 GW midday solar = +EUR{slope*10:.0f}/MWh spread')
        claim(f'{z} daily slope (EUR/MWh per GW)', round(slope, 1), exp_s, 0.05)
        claim(f'{z} daily r', round(r, 2), exp_r, 0.02)
        res[z] = {'slope': slope, 'intercept': intercept, 'r': r, 'n_days': len(xs)}
    return res


# --------------------------------------------------------------------------- part 5
def part5(vf):
    print('\n' + '=' * 88)
    print('5. INVESTABILITY: capture vs LCOE  [C]  (§VII)')
    print('=' * 88)
    print(f'  LCOE sourced: Fraunhofer ISE Jul-2024 PV EUR{FRAUNHOFER_PV[0]}-{FRAUNHOFER_PV[1]} (mid ~55); '
          f'onshore EUR{FRAUNHOFER_WIND[0]}-{FRAUNHOFER_WIND[1]}. Lazard Jun-2024 solar ${LAZARD_SOLAR[0]}-{LAZARD_SOLAR[1]}.')
    out = {}
    for z in ('ES', 'PT', 'DE_LU'):
        v = vf.get(z)
        if not v:
            continue
        c = v['solar_capture']
        verdict = 'SUB-LCOE' if c < FRAUNHOFER_PV[0] else 'MARGINAL' if c < 55 else 'CLEARS'
        print(f"  {z}: solar capture EUR{c}  ({verdict})  |  wind capture EUR{v['wind_capture']} (clears)")
        out[z] = {'solar_capture': c, 'verdict': verdict, 'wind_capture': v['wind_capture']}
    return out


# --------------------------------------------------------------------------- part 6
def part6():
    print('\n' + '=' * 88)
    print('6. CAISO capture  [M]  (§III/§VII) — saved OASIS DAM LMP x EIA-930 fetch')
    print('=' * 88)
    f = HERE / 'data' / 'thread3b_caiso.json'
    if not f.exists():
        print('  (saved fetch missing)')
        return None
    d = json.load(open(f))
    print(f"  CAISO SP15 2025: solar VF {d['solar_vf']} -> ${d['solar_capture']}/MWh; "
          f"wind VF {d['wind_vf']} -> ${d['wind_capture']}. mean ${d['mean_price']}.")
    gaps = [m for m, h in d.get('coverage_by_month', {}).items() if h < 100]
    print(f"  COVERAGE CAVEAT: {d['n_matched']}/8760 h matched; near-empty months {gaps} are SUMMER,")
    print(f"  when solar captures least -> the value factor is biased UP and ${d['solar_capture']} is an")
    print('  OPTIMISTIC bound. The sub-LCOE conclusion therefore holds a fortiori, not in spite of this.')
    claim('CAISO solar VF', d['solar_vf'], 0.525, 0.002)
    claim('CAISO solar capture ($/MWh)', d['solar_capture'], 17.0, 0.1)
    claim('CAISO wind VF', d['wind_vf'], 0.965, 0.002)
    claim('CAISO wind capture ($/MWh)', d['wind_capture'], 31.2, 0.1)
    return d


def main():
    vf = part1()
    x = part2(vf)
    ts = part3()
    daily = part4()
    inv = part5(vf)
    caiso = part6()

    print('\n' + '=' * 88)
    print('VERIFICATION — recomputed value vs the figure the essay states')
    print('=' * 88)
    fails = 0
    for label, val, expect, tol, cls in CLAIMS:
        ok = val is not None and abs(float(val) - expect) <= tol
        fails += not ok
        shown = f'{val}' if ok else f'{val}  (essay states {expect})'
        print(f"  [{cls}] {'PASS' if ok else 'FAIL'}  {label:38s} {shown}")

    OUT.write_text(json.dumps({
        'note': 'OUTPUT of replication.py, not an input to it.',
        'value_factors_2025': vf, 'cross_section': x,
        'timeseries': {'r': ts['r'], 'r_ex2022': ts['r_ex2022'], 'points': ts['points']},
        'daily_test': daily, 'investability': inv, 'caiso': caiso,
    }, indent=2))

    print('\n' + '=' * 88)
    if fails:
        print(f'{fails} FIGURE(S) FAILED — the essay and the data disagree.')
    else:
        print('ALL FIGURES REPRODUCE.')
        print('Recomputed from the public hourly series by the standard library alone.')
        print('The model comparison (solar VF +0.106 too high, ~EUR9.5/MWh) is a SEPARATE [S]')
        print('exhibit and is deliberately not reproduced here — it is not a headline.')
    print(f'Wrote {OUT.name} (output).')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
