# Who Pays the Battery — replication appendix

```bash
python3 who-pays-the-battery/replication.py
```

This script **recomputes** the essay's [M] and [C] figures, and the register counts among its [P] figures. It
works from the three small files in `./data/`, from the hourly day-ahead prices in `../data/` and from the series in
`./fetched/`. It needs Python 3.9+ and the standard library only. For each figure it prints the value the essay
states, the value recomputed here, and a status. A figure is a **PASS** when the recomputed value, written to the
precision the essay prints, is the essay's own string. The exit code is 0 when nothing FAILs. `result.json` is an
output; delete it and it comes back.

**What is shipped, what is fetched, and why.** `./data/` ships the day sets, ENTSO-E 17.1 reserve volumes (CC BY
4.0) and a Marktstammdatenregister extract (dl-de/by-2-0), all open for re-use. The day-ahead prices (A44), load
(A65) and generation (A73, A75) are not on ENTSO-E's list of data available for free re-use, so they are fetched
with your own token: the prices in `../data/` by `broken-thermostat/fetch.py`, the rest by `fetch.py` here.

Figures whose input is not fetched are **SKIP**; from a fresh clone with no token, six figures recompute (R1 and
P5–P9). After the fetches, the same command checks them all:

```bash
pip install -r who-pays-the-battery/requirements.txt
export ENTSOE_API_KEY=...            # free: transparency.entsoe.eu -> register -> API token
python3 broken-thermostat/fetch.py --only zones      # the 2025 prices ../data/ holds for 21 zones (and 12 more)
python3 broken-thermostat/fetch.py --only history    # DE/LU 2022 and 2024 are read here
python3 who-pays-the-battery/fetch.py prices
python3 who-pays-the-battery/fetch.py a75
python3 who-pays-the-battery/fetch.py a73
python3 who-pays-the-battery/fetch.py a73 --year 2024
python3 who-pays-the-battery/replication.py
```

When this folder was checked (5 December 2026, Python 3.9.6), it gave these results:

- from a clean clone, nothing fetched: **6 PASS, 0 FAIL, 43 SKIP**;
- with the fetched series: **49 PASS, 0 FAIL, 0 SKIP**.

In both runs 8 figures are QUOTED and 2 are NOT IN KIT. `fetch.py` writes the series under `fetched/`, which is
not part of the repository.

## The battery the essay prices

1 MW of power, 2 MWh of storage, and 85 percent round-trip efficiency, applied once on discharge. It runs at most
one full cycle a day. Each local day is taken alone, and the battery starts and ends it empty.

- It is scheduled by an exact dynamic programme over the hours of the day.
- On a tie it stays idle.
- **Perfect foresight** schedules on the day's real prices.
- **Yesterday's prices** schedules on the price at the same local clock hour one day earlier, and is paid the
  real prices. **Last week's prices** does the same with seven days.

## The day sets (`data/days.json`)

The figures are defined on fixed sets of days, and the file lists them: dates and hours only, no values.

- **§I's 352 days** are the days of 2025 on which the study had all three schedules in all 25 zones. That excludes
  the first week, which has no "last week", and six days with too few usable hours. For each zone, the file also lists the
  few hours of those days that the study left out.
- **§III's 362 peak days** each carry the UTC hour the study took as that day's peak.
  - On 359 of them that hour is the day's highest price.
  - On 3 days (13 February, 18 July and 10 December) the highest-price hour was missing from the record the study
    was matched to. The study took the highest hour it had, and this script checks that too.
- The figures of §II run over every local day of the year with at least 20 hours (the spread). For the battery's
  revenue below zero, they use the 364 days that have a day before them.

## What it recomputes

| essay | figures | input |
|---|---|---|
| §I, Figure 1 | the battery's revenue on perfect foresight, on yesterday's and on last week's prices (B1–B3); the highest of the 25 zones (B9); Germany's mean daily spread (Figure 1, M1) | A44 prices in `../data/e2_zones_2025/` |
| §I | the correlation across 25 zones (B7) and the lowest zone (B8) | the same, plus DK, IT, NO and SE by bidding zone, weighted by load: **fetched** (A44, A65) |
| §II, Figure 2 | the share of the spread below zero and its bootstrap band (M2); negative hours, the deepest price, the hours below the onshore ceiling bid, run lengths (M3–M8); the same for 2024 and 2022 (M10, M11) | A44 for DE-LU, `../data/e2_zones_2025/` and `../data/e2_history/` |
| §II | the battery's revenue in hours below zero (B10–B16) | A44 for DE-LU |
| §II | fossil output in the negative hours, by unit (N1–N3, N5, C3) and by type (N4); three units' running hours (M16–M18) | **fetched** (A73 per unit, A75 per type) |
| §III | the price in each day's peak hour (M14) | A44 for DE-LU and the 362 peak days |
| §III | positive reserve held in the peak hour's 4-hour block (R1) | `data/reserve_17_1_de_2025.csv.gz` |
| §III | pumped-storage plants and batteries in the register (P5–P9) | `data/storage_mastr_de_2025.csv.gz` |
| §III | pumped storage, the year and the peak hour (M12, M13, M15) | **fetched** (A75) |

The bootstrap band in M2 is checked to within 0.2 points rather than to the printed digit. It is 2,000 draws over
days with seed 42, but Python's generator is not the one the essay used, so the draws differ.

## Quoted, not recomputed

These are published figures and rules. The script prints each with its source and the status QUOTED:

- the minimum up time of old lignite blocks, and the parameters listed as "Not modelled" (ENTSO-E, ERAA 2024);
- the loss of the market premium in negative hours, by commissioning year (EEG §51 and its 2025 amendment);
- the 2025 ceiling bid for onshore wind (Bundesnetzagentur);
- German solar generation in 2025 and the part of it consumed where it was produced (AGEE-Stat);
- the timing of the German reserve auctions against the day-ahead gate, and the fact that reserve is not
  published by unit.

## Not in this folder

- **Lignite running against lignite available at the peak (§III, 78 percent).** It needs ENTSO-E's unavailability
  notices (A80, A77) matched to units, and that match is not shipped.
- **The registry join (§IV: 26 installations, 47 units, 53.8 percent of peak-hour unit output, 13 multi-fuel, 7
  combined heat and power).** It matches the EU Transaction Log to ENTSO-E's units by name, and the match is not
  shipped.
- **The [S] figures.** These are §IV's split of the spread by cost and §V's simulated day. They come from the
  author's dispatch model and its plant costs, which are not public, and the essay labels each one [S].

## Licences

- `../data/` (ENTSO-E A44 day-ahead prices) is not shipped: `broken-thermostat/fetch.py` fetches it with your own
  token, and `../data/SHA256SUMS` pins the bytes the essay used. This folder ships no ENTSO-E series of its own
  beyond 17.1.
- `data/reserve_17_1_de_2025.csv.gz`
  - Source: ENTSO-E Transparency Platform, 17.1 balancing, amount of balancing reserves under contract. ENTSO-E
    lists it for free re-use under **CC BY 4.0**.
  - Changes: for each 4-hour block, the first quarter-hour's volume in each German control area, summed over the
    four areas (the `areas` column says how many published). It covers FCR, upward aFRR and upward mFRR, on local
    days of 2025.
- `data/storage_mastr_de_2025.csv.gz`
  - Source: Bundesnetzagentur, Marktstammdatenregister, full export of 6 June 2026, under the **Datenlizenz
    Deutschland – Namensnennung – Version 2.0** (dl-de/by-2-0).
  - Changes: storage units summed to plants. Pumped storage is kept where it feeds the DE-LU zone, and batteries
    where they are filed in Germany. Each plant is counted for the fraction of 2025 it was in service, and
    excluded plants carry the reason.
- `data/days.json`: dates and hours, derived from the above. No values.
- **Not shipped:**
  - A44 day-ahead prices, A65 load and A73 and A75 generation are not on ENTSO-E's free re-use list. `fetch.py`
    (and, for the prices in `../data/`, `broken-thermostat/fetch.py`) fetches them with your own token, and they are
    not redistributed here.
  - Nothing from regelleistung.net is shipped or quoted as a value. Its terms forbid reproduction without the
    transmission operators' written permission.

## Sources

ENTSO-E Transparency Platform (A44, A65, A73, A75, 17.1) · Bundesnetzagentur, Marktstammdatenregister · ENTSO-E,
ERAA 2024 · EEG 2017, 2021 and 2023, §51 · Bundesnetzagentur, Höchstwerte 2025 · AGEE-Stat, time series on renewable
energy in Germany.
