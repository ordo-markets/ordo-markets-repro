# The Suppressed Signal — replication appendix

**Model-free.** Every claim below comes from two public ENTSO-E series and arithmetic on them.
No dispatch model is used, and none is needed to check any of it.

```bash
python3 suppressed-signal/fetch.py          # once, with your own ENTSO-E token (ENTSOE_API_KEY)
python3 suppressed-signal/replication.py    # standard library only
```

**What is shipped, what is fetched, and why.** Nothing of the two ENTSO-E series ships here: day-ahead prices
(A44, article 12.1.D) and generation per type (A75, article 16.1.B&C) are not on ENTSO-E's list of data available
for free re-use, so this repository may not redistribute them. `fetch.py` pulls both with your own free token and
writes `../data/e1_de_lu_2025.csv`, the file the essay was computed on; `../data/SHA256SUMS` says whether it is byte
for byte that file, and the script reports it.

`replication.py` **recomputes** every figure below from that file. Without it, the four figures that rest only on
the stated parameters (the effective blended rate and the Bestand's share of (A), with its band) still recompute;
the other fourteen are listed as SKIP with what they need, and the exit code is 0. `result.json` is written as an
output; nothing is checked against a stored answer.

## Inputs

| series | ENTSO-E code | what it is |
|---|---|---|
| Day-ahead price, DE/LU 2025 | A44 | hourly clearing price, the negative-hour identification |
| Actual generation per type, DE/LU 2025 | A75 | hourly generation by fuel, the energy in those hours |

## Figures and where each comes from

| class | figure | value | derivation |
|---|---|---:|---|
| [M] | negative hours | 576 | count of hours with A44 price < 0 |
| [P] | public second source | 573 | independently published count |
| [C] | agreement | +0.52% | 576 vs 573 |
| [M] | deepest price | −250.32 €/MWh | min of A44; matches the public record for 11 May 2025 |
| [M] | solar generation in negative hours | 17.94 TWh | Σ A75 Solar over the negative mask |
| [M] | wind generation in negative hours | 9.34 TWh | Σ A75 Wind Onshore + Offshore |
| [M] | total generation in negative hours | 34.64 TWh | Σ all A75 production types |
| [C] | consecutive negative runs | 104 | run-length encoding of the negative mask |
| [C] | longest run | 20 h | max run length — the §51 threshold context |
| [C] | **(A) EEG paid to solar in negative hours** | **€2.10 bn** | band €1.35–3.11 bn |
| [C] | of which pre-2016 *Bestand* | 86% | band 68–94% at the pre-registered corners |
| [C] | **(B) disposal cost** | **€0.37 bn** | Σ abs(price) × volume over negative hours |
| [P] | federal EEG differential 2025 | €16.5 bn | Netztransparenz *Finanzierungsbedarf* |
| [C] | (A) as a share of it | 0.127 | the "one-eighth" framing |

## Bands, not point estimates

(A) depends on four quantities that are not directly observable — the *Bestand* capacity share,
its remuneration rate, the post-2016 rate, and the share of new plant suspended under §51. **All
four were registered with lo/central/hi corners before the calculation was run**, and the band
reported is the calculation at those corners. The central figure is not a best fit; it is the
central corner.

Two known biases push the central estimate **down**, and are stated rather than corrected for:
panel degradation used as an energy proxy, and direct-marketing shares by vintage.

## What this appendix does not establish

The essay's simulation exhibit (F-2x, negative prices derived from the remuneration rules alone)
is a **separate** corroborating exercise and is **not** reproduced here. It ran with a gate
enabled that the shipped model does not enable, and the essay says so. The headline numbers above
do not depend on it in any way.
