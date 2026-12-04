# ordo-markets-repro

Replication code and public data for the essays at **[ordo-markets.com](https://ordo-markets.com)**.

Every figure quoted in an essay is **recomputed here, in front of you**, from hourly public data. The point is
that you should not have to take a number on trust — including not having to trust that the numbers in this
repository match the ones in the essays.

## What is shipped, what is fetched, and why

**Shipped:** the code (MIT), the day sets and two open data files of *Who Pays the Battery* (ENTSO-E 17.1 reserve
volumes under CC BY 4.0, the Marktstammdatenregister under dl-de/by-2-0), and a saved California result (eight
numbers derived from CAISO OASIS and EIA-930, no hourly series). **Fetched, by you, with your own free ENTSO-E
token:** the hourly day-ahead prices (A44, Transparency Regulation article 12.1.D) and generation per type (A75,
16.1.B&C), because neither is on ENTSO-E's [list of data available for free re-use](https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions),
so this repository may not redistribute them; `data/SHA256SUMS` lets you check that what you fetched is byte for
byte what the essays used.

## Recompute everything

```bash
git clone https://github.com/ordo-markets/ordo-markets-repro
cd ordo-markets-repro

pip install -r requirements.txt      # pandas + entsoe-py, for the fetch only
export ENTSOE_API_KEY=...            # free: transparency.entsoe.eu -> register -> API token
python3 suppressed-signal/fetch.py   # two yearly requests
python3 broken-thermostat/fetch.py   # about 120 yearly requests; an interrupted run resumes
                                     # (Who Pays the Battery reads these prices too; its own series: see its folder)

python3 suppressed-signal/replication.py
python3 broken-thermostat/replication.py
python3 who-pays-the-battery/replication.py
```

The `replication.py` scripts need **no dependencies** — Python 3.9+ and the standard library. Each reads the hourly
series in `data/`, redoes the arithmetic, and prints PASS/FAIL for every figure the essay states. Exit code is 0
only if no figure FAILs.

**Without a token**, every script still runs. It recomputes the figures that rest only on what ships here and lists
the rest as SKIP, saying what each needs; the exit code is 0. From a fresh clone that is:

- *The Suppressed Signal*: 4 of 18 (the blended rate and the Bestand's share of the bill, from the stated parameters);
- *The Broken Thermostat*: 4 of 23 (the California value factors and capture prices);
- *Who Pays the Battery*: 6 of 49 (reserve held at the peak, from 17.1; the storage register counts).

`fetch.py` writes exactly the files the essays were computed on, and each script checks them against
`data/SHA256SUMS`. ENTSO-E revises some series after publication; where a fetched file differs, the script says so
and still grades every figure on the value it recomputes.

`result.json` is an **output** of each script, not an input to it. Delete it and it comes back.
Nothing here grades itself against a stored answer.

## The trust chain, stated plainly

| step | what it rests on | how you check it |
|---|---|---|
| the essays' figures | the hourly files in `data/` | run the scripts — that *is* the check |
| the hourly files | ENTSO-E A44 prices + A75 generation | `fetch.py` pulls them; `data/SHA256SUMS` pins the bytes the essays used |
| ENTSO-E | not mine | [transparency.entsoe.eu](https://transparency.entsoe.eu) |

The files in `data/` are those two public series subset to the columns the arithmetic uses —
price, solar, wind, biomass/waste, and total generation, per hour. Each `fetch.py` states the extraction rule in
code, so the extraction is checked by running it, not taken on trust. ENTSO-E issues tokens by email, so the fetch
is not instant.

## Evidence classes

Every figure carries a class, in the scripts and in the essays:

| | meaning | needs a model? |
|---|---|---|
| **[M]** | **measured** — computed directly from a public data series | no |
| **[C]** | **computed** — arithmetic on measured quantities, under stated assumptions | no |
| **[P]** | **public accounts** — a published figure, quoted and cited, not derived here | no |
| **[S]** | **simulated** — output of a dispatch model | **yes** |

This distinction is load-bearing. **The arguments in all three essays rest on [M], [C] and [P].** The
[S] exhibit in *The Broken Thermostat* — the equilibrium curve — is included because it
shows the mechanism reproduces, not because the argument needs it. Its slope comes from a model;
its level is anchored to the measured meter. **It is not a capacity forecast**, and the script
says so where it prints it. *Who Pays the Battery* labels its [S] figures (a split of the spread by
cost, and one simulated day) where they appear, and none of them is reproduced here.

## What is in here

```
data/
  SHA256SUMS                    sha256 of every hourly file below, as the essays used it (the files are not shipped)
  e1_de_lu_2025.csv             fetched: DE/LU 2025 hourly: price, solar, wind, biomass, waste, total gen
  e2_zones_2025/<ZONE>.csv      fetched: 33 EU zones, 2025 hourly: price, solar, wind, total gen
  e2_history/<ZONE>_<YEAR>.csv  fetched: DE/LU, ES, FR — 27 zone-years, 2016-2025
  e2_daily/<ZONE>_2025.csv      fetched: DE/LU and FR with local clock hours, for the daily test
suppressed-signal/
  fetch.py            fetches A44 + A75 for DE/LU 2025 with your own token, into data/
  replication.py      recompute every figure
  REPLICATION.md      what each figure is, and where it comes from
  result.json         OUTPUT of replication.py
broken-thermostat/
  fetch.py            fetches A44 + A75 for the zones and years above, into data/
  replication.py
  REPLICATION.md
  result.json         OUTPUT of replication.py
  data/thread3b_caiso.json    saved CAISO OASIS x EIA-930 result (eight numbers and hours per month)
who-pays-the-battery/
  replication.py      every [M] and [C] figure of the essay (https://ordomarkets.substack.com/p/who-pays-the-battery), and its register counts
  fetch.py            fetches, with your own ENTSO-E token, the series this folder may not ship
  REPLICATION.md      what each figure is, the day sets, and the licence of each data file
  result.json         OUTPUT of replication.py
  data/days.json                    the day sets the figures are defined on (dates and hours, no values)
  data/reserve_17_1_de_2025.csv.gz  ENTSO-E 17.1, reserve held in Germany per 4-hour block (CC BY 4.0)
  data/storage_mastr_de_2025.csv.gz Marktstammdatenregister storage plants (dl-de/by-2-0)
```

The fetched hourly files come to about 27 MB, plain CSV, readable by anything.

## What is deliberately not in here

The dispatch model itself. These scripts reproduce the essays' **empirical** claims from public
data; they do not ship the engine, its calibration, or its plant database. The one exhibit that
depends on the model ships as a cached result with its provenance and its limits stated, and is
marked [S] wherever it appears.

## Sources

- **ENTSO-E Transparency Platform** — day-ahead prices (A44), actual generation per type (A75);
  for *Who Pays the Battery* also actual load (A65), generation per unit (A73) and balancing
  reserves under contract (17.1). Only 17.1 is on ENTSO-E's list of data available for free re-use
  (CC BY 4.0) and ships here; the others are fetched by each folder's `fetch.py` with your own free token.
- **Bundesnetzagentur, Marktstammdatenregister** — German storage plants, export of 6 June 2026.
- **California ISO, OASIS** — `PRC_LMP` day-ahead, SP15 trading hub; credit: California ISO. Only results
  derived from it are shipped.
- **EIA-930** Hourly Electric Grid Monitor — hourly generation by fuel. Public API.
- **Fraunhofer ISE** (Jul-2024) and **Lazard** (Jun-2024) — levelised cost bands, quoted.
- **Netztransparenz / DEHSt / AGEB** — German EEG and emissions accounts, quoted.
- **ENTSO-E ERAA 2024, EEG §51, Bundesnetzagentur Höchstwerte 2025, AGEE-Stat** — quoted in
  *Who Pays the Battery*.

## Corrections

Where a published figure has been revised, the revision is stated in the essay itself rather than
quietly applied. If you find an error here, please open an issue — that is what this repository
is for.

## Licence

MIT, for the code. The data files that ship remain under their providers' licences, stated where each is
described (`who-pays-the-battery/REPLICATION.md` for its `data/`). The ENTSO-E series you fetch remain under
ENTSO-E's Terms of Use; this repository does not redistribute them.
