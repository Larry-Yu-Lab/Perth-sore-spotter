# Perth Sore Spotter

Hack for Hearts 2026 (Perth AI, Curtin). A one-page offline dashboard for a clinic or health-service program manager showing Strep A testing, positivity, time to treatment, point-of-care rollout impact, and data trust.

> **Synthetic data only:** Built on the **synthetic** Hack for Hearts dataset (Interfuze, CC BY-NC 4.0). There are no real people, clinics, or communities in this repository, and it is not clinical trial data.

## How we used the data
- **Trusted:** test dates, methods, final results (repeat result if present, else first; lab culture as fallback for PoCT with no valid result), treatment dates.
- **Handled openly:** 4.7% of point-of-care first runs invalid/indeterminate/aborted; 5.6% of samples with protocol deviations; positives with no treatment record; a few visits whose point-of-care flag disagrees with the community start date. Reported, not silently dropped.
- **Cleaned first:** conflicting duplicate visits and duplicate analyser messages removed; contradicted values set to unknown. Raw data kept in `data/`; reasons in `data_clean/CLEANING.md`.
- **Hidden:** any group with fewer than 5 valid tests.
- **Silver method:** each positive visit is compared with positive visits in the same calendar quarter at communities that had not started point-of-care yet (or never did), averaged by time since the community's own start; intervals come from resampling whole communities. The pre-start points sit near zero. Limits: observational, start dates may not be random, treatment timing only.
- **SIRS:** not fitted to the data, because the data hold no dynamics (see the validation panel). The what-if is a labelled illustration with assumptions; we do not report a transmission rate or R0 for any community, and we did not build a figure to put in front of individuals about their own treatment decision.
- **Ask the model:** (1) a traceable calculation of how likely a positive point-of-care result is a true positive in a chosen community (or its region), and after a second test, from test accuracy against lab culture plus local positivity (not a diagnosis; second-test figure assumes independent errors). (2) A scenario model (S, untreated and BPG-treated infectious, protected): you enter R0 and the untreated infectious period (left blank: no published value found) and compare a baseline with Scenarios A and B, which take every input. It runs monthly over 36 months, with clinic visits taken from the dataset's yearly figures and interpolated to each month. Generic note only on what lowers a SIRS transmission number; no claims about any community. (3) Sources for every input: BPG protection default of 11 days from Broderick et al. 2011 and Neely et al. 2014; R0 reference range from Lydeamore et al. 2020 (not prefilled). Share given BPG and days to BPG come from this dataset.
- **Not claimed:** that point-of-care testing reduces ARF or RHD (too few linked cases, too early), that the treatment change is proven causal, anything about real communities, any ranking of communities, any advice on treating a person.

**To view the dashboard:** open [`docs/index.html`](docs/index.html) directly in any browser — it is a single self-contained file that works 100% offline with no external network requests.

## Key Findings (Synthetic Data)

- **Turnaround time:** Median **42 min** for point-of-care testing (`n = 5,920` tests) vs **84 h** for laboratory culture (`n = 5,574` tests).
- **Time to treatment (treated positives):** Median **0 days** for point-of-care vs **4 days** for lab culture.
- **Staggered rollout (Silver comparison):** Across 38 communities that started point-of-care testing at different times (and 5 trial communities that never started), treatment within 1 day was flat before start and **+47.4 percentage points** higher afterwards (95% CI `+42.7` to `+53.0`; `31.0%` → `79.2%`) compared with communities not yet started in the same quarter. A two-way fixed-effects cross-check agrees (**+47.5 pp**, 95% CI `+43.1` to `+51.9`), and treated-at-all rose **+6.4 pp** (`+3.3` to `+10.3`).
- **Test agreement & device screen:** On `1,802` paired samples with both results, point-of-care agreed with lab culture on **97.8%** of lab-positives and **96.1%** of lab-negatives. Screening across 36 analysers, 10 tube lots, and 3 software versions found **0** outliers.
- **Quiet periods:** **5 communities** flagged alphabetically with >60-day gaps in recorded tests as a data-completeness prompt (never a ranking).
- **SIRS validation & what-if:** Signal checks across 154 weeks show **no transmission dynamics** in the synthetic positivity series (week-to-week community autocorrelation `-0.015`, dispersion chi-square `156.1` on `153 df`, seasonality chi-square `6.9` on `11 df`), while a positive control confirms our fitting routine recovers a known SIRS (`R0 = 2.18` vs true `2.2`). No fitted transmission rate or `R0` is claimed. A clearly labelled illustrative what-if using the observed treatment delays (`3.23` vs `0.43` mean days; `86.6%` vs `92.2%` treated) shows **41%–58%** shorter expected infectious time per detected case.

## Pipeline & Quick Start

```text
data/  ──►  scripts/clean_data.py  ──►  data_clean/
                                            │
        ┌───────────────────────────────────┼───────────────────────────────────┐
        ▼                                   ▼                                   ▼
scripts/build_silver.py          scripts/build_model.py          scripts/build_aggregates.py
  (docs/silver.json)               (docs/model.json)               (docs/agg.json + HTML)
        └───────────────────────────────────┴───────────────────────────────────┘
                                            │
                                            ▼
                         scripts/template.html ──► docs/index.html ──► pytest -q
```

To rebuild all outputs from the cleaned data and run the full verification suite:

```bash
pip install -r requirements.txt
python scripts/clean_data.py        # optional: rebuild data_clean/ from raw data/
python scripts/build_silver.py      # -> docs/silver.json
python scripts/build_model.py       # -> docs/model.json
python scripts/build_aggregates.py  # -> docs/agg.json + docs/index.html (reads raw data/ for the Bronze raw-vs-cleaned checks, and data_clean/)
pytest -q                           # automated checks on shipped outputs and guardrails
```

## Repository Structure

| Path | Purpose |
|---|---|
| `docs/index.html` | Self-contained offline dashboard (open directly in a browser) |
| `docs/agg.json`, `docs/silver.json`, `docs/model.json` | Suppressed aggregate, Silver rollout, and SIRS validation/what-if outputs embedded into `docs/index.html` |
| `data/` | Raw synthetic CSVs and HL7 analyser messages (kept untouched) |
| `data_clean/` | Cleaned dataset used by all build scripts, with `CLEANING.md`, `removed/`, `changes.csv`, and `flags/` |
| `scripts/clean_data.py` | Reproducibly cleans `data/` into `data_clean/` with full audit logs |
| `scripts/build_silver.py` | Silver analyses: staggered rollout comparison, fixed-effects cross-check, quiet-period flags, PoCT-vs-lab agreement, and device screen |
| `scripts/build_model.py` | SIRS validation on real vs simulated positive-control series and labelled treatment-delay what-if |
| `scripts/build_aggregates.py` | Builds suppressed Bronze aggregates (`K = 5`) and injects all JSON outputs into `scripts/template.html` |
| `scripts/template.html` | HTML/CSS/SVG template for the single-file dashboard |
| `scripts/guard.py` | Standalone read-only, aggregate-only SQL validator, scope gate, and small-cell suppression helper for a future Q&A layer |
| `tests/test_product.py` | 14 automated checks on shipped outputs, privacy rules, SIRS honesty, and SQL/scope guardrails |
| `HANDIN.md` | Hackathon hand-in summary |
| `DEMO_SCRIPT.md` | Two-minute live demo script |

## How We Used the Data

- **Trusted:** Test dates, methods, final results (`result_2_if_repeat` if present, else `result_1`; `lab_culture_result` as fallback when PoCT never gave a valid result), treatment dates, and community PoCT start dates.
- **Handled openly (not silently dropped):** 4.7% of PoCT first runs were invalid, indeterminate, or aborted (`278 / 5,920`, repeat used); 5.6% of samples had protocol deviations (`649 / 11,494`); `505` of `4,893` positives have no treatment record; and 4 visits have a PoCT availability flag that disagrees with the community start date (consistent with a device outage).
- **Cleaned first (raw data untouched; full log in `data_clean/CLEANING.md`):** Removed 39 exact duplicate HL7 message resends and 8 conflicting same-day visit pairs (16 visits and their linked rows); blanked 439 contradictory `"no skin sores"` answers on impetigo visits and 151 assigned Indigenous statuses for `"Prefer not to say"` patients (recomputing `monthly_counts.csv` across 124 region-months); flagged 77 ARF episodes before age 3 without removing them.
- **Hidden:** Any group with fewer than 5 valid tests (`K = 5` small-cell suppression); zero person or visit IDs leave the build scripts.
- **Silver method:** Each positive visit is compared with positive visits in the same calendar quarter at communities that had not started PoCT yet (or never did), averaged by 3-month periods since the community's own start; 95% intervals come from resampling whole communities and are cross-checked against two-way fixed effects. Limits: observational, start dates may not be random, and treatment timing only.
- **SIRS:** Not fitted to claim community transmission rates or `R0`, because the data hold no dynamics (shown in the validation panel). The what-if is an explicitly labelled population mechanism illustration with stated assumptions — not a forecast and not built to put in front of individuals about their own treatment decision.
- **Not claimed:** That point-of-care testing reduces ARF or RHD (only 49 of 7,702 ARF episodes link to a Strep A visit, and ARF takes years to emerge), that treatment changes are proven causal, anything about real places or communities, any ranking of communities or operators, or clinical advice on treating a person.

## Governance & Guardrails ("Who says yes")

- **Decision boundaries:** A clinic or program manager reads the dashboard; a clinician decides anything about care; community data owners approve before any real-data outputs leave the service.
- **Safety verification:** `scripts/guard.py` implements a 3-gate guardrail (scope check, `sqlglot` read-only aggregate SQL validation, and small-cell suppression) for any future natural-language Q&A layer (not wired into the static dashboard). `tests/test_product.py` verifies across 14 checks that small cells are blanked, no IDs appear in shipped JSONs, the HTML works offline, communities are sorted alphabetically rather than ranked, Silver pre-trends and two-method agreement hold, required limit disclaimers are present, unsafe SQL/prompts are refused, and SIRS validation stays honest.

## Attribution & Licence

Built on the **Hack for Hearts synthetic dataset** (Interfuze), licensed under [CC BY-NC 4.0](data/LICENSE).
