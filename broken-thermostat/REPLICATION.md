# The Broken Thermostat — replication appendix

```bash
python3 broken-thermostat/fetch.py          # once, with your own ENTSO-E token (ENTSOE_API_KEY); resumes
python3 broken-thermostat/replication.py    # standard library only
```

**What is shipped, what is fetched, and why.** The hourly ENTSO-E series (33 zones for 2025, plus DE/LU, ES and FR
back to 2016) do not ship here: day-ahead prices (A44, article 12.1.D) and generation per type (A75, article
16.1.B&C) are not on ENTSO-E's list of data available for free re-use, so this repository may not redistribute
them. `fetch.py` pulls them with your own free token into `../data/`, and `../data/SHA256SUMS` says whether each file
is byte for byte the one the essay used.

The California figures come from a saved CAISO OASIS x EIA-930 result in `data/thread3b_caiso.json`: eight numbers
and a count of hours per month, no hourly series (credit: California ISO; EIA data are in the public domain). It
carries its own coverage caveat (summer-gapped, so the solar value factor is biased **up** and the sub-LCOE
conclusion holds a fortiori). Without the fetched series, those four figures still recompute and the nineteen
European figures are listed as SKIP; the exit code is 0. `result.json` is written as an output; nothing is checked
against a stored answer.

## The one definition everything rests on

    value factor  =  capture price / mean price
    capture price =  Σ(price × generation) / Σ(generation)

A value factor below 1 means the technology earns less than the average megawatt-hour, because it
generates when its own output has already depressed the price.

## Figures

| class | figure | value | derivation |
|---|---|---:|---|
| [M] | DE solar VF / wind VF | 0.516 / 0.884 | A44 × A75, 2025 |
| [M] | ES solar VF / wind VF | 0.554 / 0.968 | A44 × A75, 2025 |
| [M] | FR solar VF / wind VF | 0.591 / 0.896 | A44 × A75, 2025 |
| [M] | CAISO SP15 solar VF | 0.525 → $17.0/MWh | OASIS `PRC_LMP` day-ahead × EIA-930 |
| [M] | CAISO SP15 wind VF | 0.965 → $31.2/MWh | as above |
| [P] | PV LCOE band | €41–69/MWh | Fraunhofer ISE, Jul-2024 |
| [C] | merchant LCOE band | €55–93/MWh | published band × merchant-WACC uplift ×1.35 |
| [S] | DE equilibrium curve | 6 points | **simulated — see below** |

## The CAISO caveat, stated in the essay and printed by the script

Coverage is **5,776 of 8,760 hours**, and the near-empty months are summer ones. Summer is when
Californian solar output is highest and midday prices lowest, so excluding it biases the solar
value factor **upward**. The reported $17.0/MWh capture is therefore an **optimistic bound** — the
true figure is lower, which strengthens rather than weakens the essay's argument.

## The [S] exhibit — what it is and what it is not

The equilibrium curve is the only figure in either essay that comes from a dispatch model.

- Its **slope** — how capture price falls as solar capacity is added — comes from the model.
- Its **level** is anchored to the measured 2025 meter, not taken from the model.
- It shows that **the mechanism reproduces**. It is **not a capacity forecast**, and no claim in
  the essay depends on the model being right about absolute levels.

The argument stands on the [M] value factors above, which need no model at all. If you distrust
the model entirely, delete the curve and the essay's conclusion is unchanged.

## Sources

ENTSO-E Transparency (A44, A75) · CAISO OASIS `PRC_LMP` · EIA-930 Hourly Electric Grid Monitor ·
Fraunhofer ISE Jul-2024 · Lazard Jun-2024.
