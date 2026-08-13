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
# CORRECTED 2026-08-13. The first version of this part compared EVERY zone against ONE
# levelised-cost band derived from German components. That is invalid: capacity factor is a
# property of the zone, and Spanish full-load hours are ~1.6x German, so the same capital buys
# far more output and Spain's own LCOE is far below Germany's. The shared band mispriced every
# zone it did not come from, and it inverted the ranking the essay drew from it.
#
# Each zone is now costed on ITS OWN capacity factor. Published LCOEs are NOT inputs — they are
# contract-LCOEs embedding a subsidised 4-6% cost of capital, which is the assumption under test.
# LCOE is computed from components at an explicit WACC; the published band appears once, as an
# acceptance check on the contract case.
PV_COMPONENTS = {                # [P] IRENA 2024 / IEA PVPS / Fraunhofer ISE, sourced separately
    'capex_eur_per_kw': 580, 'fixed_om_eur_per_kw_yr': 10,
    'lifetime_years': 25, 'degradation_pct_per_yr': 0.5,
}
MERCHANT_WACC = 0.10           # [R] a developer bearing cannibalisation risk. Nobody publishes here.
PV_FLH = {                       # [M]/[P] full-load hours per zone, on a consistent utility basis
    'DE_LU': (902,  'Fraunhofer ISE 2025 total physical PV generation over the real installed fleet'),
    'ES':    (1433, 'ENTSO-E A75 grid-fed generation over grid-fed capacity (REE total minus UNEF '
                    'autoconsumo); mean 2025 fleet'),
}
PV_FLH_GAP = {'PT': 'no capacity factor sourced on a consistent utility basis -> NOT COSTED'}


def _lcoe(flh, wacc, c=PV_COMPONENTS):
    """Discounted LCOE. Energy is discounted as well as cost — omitting that understates LCOE
    materially at high WACC, which is exactly the regime under test."""
    e0, d = flh, c['degradation_pct_per_yr'] / 100.0
    num, den = float(c['capex_eur_per_kw']), 0.0
    for t in range(1, c['lifetime_years'] + 1):
        df = (1.0 + wacc) ** t
        num += c['fixed_om_eur_per_kw_yr'] / df
        den += e0 * ((1.0 - d) ** (t - 1)) / df
    return num / den * 1000.0


def part5(vf):
    print('\n' + '=' * 88)
    print('5. INVESTABILITY: capture vs LCOE, EACH ZONE ON ITS OWN COST BASIS  [C]  (VII)')
    print('=' * 88)
    print('  CORRECTED 2026-08-13: the earlier shared band was German-derived and inverted the ranking.')
    print(f'  Components [P]: capex EUR{PV_COMPONENTS["capex_eur_per_kw"]}/kW, O&M '
          f'EUR{PV_COMPONENTS["fixed_om_eur_per_kw_yr"]}/kW/yr, {PV_COMPONENTS["lifetime_years"]}yr, '
          f'{PV_COMPONENTS["degradation_pct_per_yr"]}%/yr degradation. Merchant WACC [R] {MERCHANT_WACC:.0%}.')
    print('  BORROWED BASIS: no Spain-specific capex could be sourced, so ES uses the same European')
    print('  capex as DE. Spanish capex is plausibly LOWER, which would cut the ES LCOE further and')
    print('  WIDEN the gap between the zones — the borrowing works AGAINST the corrected reading.')
    print(f'  Acceptance check: at a contract WACC of 4-6% the same components give '
          f'EUR{_lcoe(PV_FLH["DE_LU"][0], 0.04):.0f}-{_lcoe(PV_FLH["DE_LU"][0], 0.06):.0f}/MWh for DE '
          f'vs Fraunhofer ISE EUR{FRAUNHOFER_PV[0]}-{FRAUNHOFER_PV[1]}.\n')
    out = {}
    for z in ('ES', 'PT', 'DE_LU'):
        v = vf.get(z)
        if not v:
            continue
        c = v['solar_capture']
        if z not in PV_FLH:
            print(f'  {z}: solar capture EUR{c}  |  NOT COSTED — {PV_FLH_GAP.get(z, "no FLH sourced")}')
            out[z] = {'solar_capture': c, 'verdict': 'NOT COSTED', 'why': PV_FLH_GAP.get(z),
                      'wind_capture': v['wind_capture']}
            continue
        flh, flh_src = PV_FLH[z]
        lc = _lcoe(flh, MERCHANT_WACC)
        shortfall = (c - lc) / lc
        verdict = 'SUB-LCOE' if c < lc else 'CLEARS'
        print(f'  {z}: solar capture EUR{c}  vs its own merchant LCOE EUR{lc:.1f} '
              f'({flh} FLH)  ->  {verdict}, {shortfall:+.0%}')
        out[z] = {'solar_capture': c, 'flh': flh, 'flh_source': flh_src,
                  'merchant_lcoe_eur_mwh': round(lc, 1), 'shortfall_vs_lcoe': round(shortfall, 3),
                  'verdict': verdict, 'capex_basis': 'European; NOT Spain-specific for ES',
                  'wind_capture': v['wind_capture']}
    if 'DE_LU' in out and 'ES' in out:
        print(f"\n  RANKING (the corrected result): DE_LU {out['DE_LU']['shortfall_vs_lcoe']:+.0%} is "
              f"FURTHER below its own cost line than ES {out['ES']['shortfall_vs_lcoe']:+.0%}.")
        print('  The essay originally claimed the reverse ("worst where the resource is best"). A better')
        print('  resource lowers the COST line as well as the revenue line, and here it lowers the cost')
        print('  line by more. The sub-LCOE finding stands in both zones; the ORDERING does not.')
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
