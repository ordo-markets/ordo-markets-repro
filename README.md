# ordo-markets-repro

Replication code and public data for the essays at **[ordo-markets.com](https://ordo-markets.com)**.

Every figure quoted in an essay is **recomputed here, in front of you**, from hourly public data
that ships in this repository. The point is that you should not have to take a number on trust —
including not having to trust that the numbers in this repository match the ones in the essays.

## Recompute everything, offline, in about ten seconds

```bash
git clone https://github.com/ordo-markets/ordo-markets-repro
cd ordo-markets-repro

python3 suppressed-signal/replication.py
python3 broken-thermostat/replication.py
```

No API key, no registration, no downloads, **no dependencies** — Python 3.9+ and the standard
library. Each script reads the hourly series in `data/`, redoes the arithmetic, and prints
PASS/FAIL for every figure the essay states. Exit code is 0 only if every figure reproduces.

`result.json` is an **output** of each script, not an input to it. Delete it and it comes back.
Nothing here grades itself against a stored answer.

## The trust chain, stated plainly

| step | what it rests on | how you check it |
|---|---|---|
| the essays' figures | the hourly files in `data/` | run the scripts — that *is* the check |
| the hourly files | ENTSO-E A44 prices + A75 generation | `--refetch` re-pulls and diffs them |
| ENTSO-E | not mine | [transparency.entsoe.eu](https://transparency.entsoe.eu) |

The files in `data/` are those two public series subset to the columns the arithmetic uses —
price, solar, wind, biomass/waste, and total generation, per hour. To confirm the extraction
itself rather than take it on trust:

```bash
pip install -r requirements.txt
export ENTSOE_API_KEY=...            # free: transparency.entsoe.eu -> register -> API token
python3 suppressed-signal/replication.py --refetch
```

That re-pulls both series from ENTSO-E and diffs them against the shipped file. ENTSO-E issues
tokens by email, so this step is not instant — which is exactly why the default mode does not
depend on it.

## Evidence classes

Every figure carries a class, in the scripts and in the essays:

| | meaning | needs a model? |
|---|---|---|
| **[M]** | **measured** — computed directly from a public data series | no |
| **[C]** | **computed** — arithmetic on measured quantities, under stated assumptions | no |
| **[P]** | **public accounts** — a published figure, quoted and cited, not derived here | no |
| **[S]** | **simulated** — output of a dispatch model | **yes** |

This distinction is load-bearing. **The arguments in both essays rest on [M], [C] and [P].** The
single [S] exhibit — the equilibrium curve in *The Broken Thermostat* — is included because it
shows the mechanism reproduces, not because the argument needs it. Its slope comes from a model;
its level is anchored to the measured meter. **It is not a capacity forecast**, and the script
says so where it prints it.

## What is in here

```
data/
  e1_de_lu_2025.csv.gz          DE/LU 2025 hourly: price, solar, wind, biomass, waste, total gen
  e2_zones_2025/<ZONE>.csv.gz   33 EU zones, 2025 hourly: price, solar, wind, total gen
  e2_history/<ZONE>_<YEAR>.csv.gz   DE/LU, ES, FR — 27 zone-years, 2016-2025
  e2_daily/<ZONE>_2025.csv.gz   DE/LU and FR with local clock hours, for the daily test
suppressed-signal/
  replication.py      recompute (default) or --refetch to re-derive data/ from ENTSO-E
  REPLICATION.md      what each figure is, and where it comes from
  result.json         OUTPUT of replication.py
broken-thermostat/
  replication.py
  REPLICATION.md
  result.json         OUTPUT of replication.py
  data/thread3b_caiso.json    saved CAISO OASIS x EIA-930 fetch
```

Total about 9 MB. The hourly files are gzipped CSV, readable by anything.

## What is deliberately not in here

The dispatch model itself. These scripts reproduce the essays' **empirical** claims from public
data; they do not ship the engine, its calibration, or its plant database. The one exhibit that
depends on the model ships as a cached result with its provenance and its limits stated, and is
marked [S] wherever it appears.

## Sources

- **ENTSO-E Transparency Platform** — day-ahead prices (A44), actual generation per type (A75).
  Public; a free API token is needed only to re-fetch.
- **CAISO OASIS** — `PRC_LMP` day-ahead, SP15 trading hub. Public, no key.
- **EIA-930** Hourly Electric Grid Monitor — hourly generation by fuel. Public API.
- **Fraunhofer ISE** (Jul-2024) and **Lazard** (Jun-2024) — levelised cost bands, quoted.
- **Netztransparenz / DEHSt / AGEB** — German EEG and emissions accounts, quoted.

## Corrections

Where a published figure has been revised, the revision is stated in the essay itself rather than
quietly applied. If you find an error here, please open an issue — that is what this repository
is for.

## Licence

MIT. Cached data files remain subject to the terms of their original providers.
