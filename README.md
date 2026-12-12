# Perth Sore Spotter

Hack for Hearts 2026 (Perth AI, Curtin). A one-page view of Strep A testing, positivity and time to treatment for a health service manager. Built on the **synthetic** Hack for Hearts dataset (Interfuze, CC BY-NC 4.0). No real people, clinics or communities.

- `docs/index.html`: the dashboard (single file, works offline, open it in a browser).
- `scripts/build_silver.py`: Silver analyses (staggered point-of-care rollout comparison, quiet-period flags, PoCT-vs-lab agreement). Run it before `build_aggregates.py`; plain Python + DuckDB. Both read the cleaned data in `data_clean/`.
- `scripts/build_model.py`: SIRS validation and a what-if. Tests whether the data contain transmission dynamics (they do not: flat positivity, no seasonality, no persistence), shows the fitting method recovers a known SIRS, and illustrates with real treatment-delay data why faster treatment shortens infectious time. Run before `build_aggregates.py`; reads the cleaned data too.
- `scripts/build_aggregates.py`: reads `data_clean/*.csv`, writes suppressed aggregates (`docs/agg.json`) and rebuilds the page. Run: `pip install -r requirements.txt && python scripts/build_silver.py && python scripts/build_aggregates.py`, then `pytest -q` (11 checks on what we ship: small cells blank, no IDs in shipped files, page works offline, Silver pre-trend flat, two methods agree, guard blocks unsafe SQL).
- `scripts/clean_data.py`: writes a cleaned copy of `data/` to `data_clean/` (raw data untouched). What was removed or changed, and why, is in `data_clean/CLEANING.md`. The dashboard is built from `data_clean/`; rerun this script first if `data/` changes.
- `scripts/guard.py`: read-only, aggregate-only SQL guard for a possible question-answering layer. Not wired into the dashboard, which only embeds suppressed aggregates.

## How we used the data
- **Trusted:** test dates, methods, final results (repeat result if present, else first; lab culture as fallback for PoCT with no valid result), treatment dates.
- **Handled openly:** 4.7% of point-of-care first runs invalid/indeterminate/aborted; 5.6% of samples with protocol deviations; positives with no treatment record; a few visits whose point-of-care flag disagrees with the community start date. Reported, not silently dropped.
- **Cleaned first:** conflicting duplicate visits and duplicate analyser messages removed; contradicted values set to unknown. Raw data kept in `data/`; reasons in `data_clean/CLEANING.md`.
- **Hidden:** any group with fewer than 5 valid tests.
- **Silver method:** each positive visit is compared with positive visits in the same calendar quarter at communities that had not started point-of-care yet (or never did), averaged by time since the community's own start; intervals come from resampling whole communities. The pre-start points sit near zero. Limits: observational, start dates may not be random, treatment timing only.
- **SIRS:** not fitted to the data, because the data hold no dynamics (see the validation panel). The what-if is a labelled illustration with assumptions; we do not report a transmission rate or R0 for any community, and we did not build a figure to put in front of individuals about their own treatment decision.
- **Ask the model:** (1) a traceable calculation of how likely a positive point-of-care result is a true positive in a chosen community (or its region), and after a second test, from test accuracy against lab culture plus local positivity (not a diagnosis; second-test figure assumes independent errors). (2) A scenario model: you enter R0 and the untreated infectious period (left blank: no published value found) and compare a baseline against your own intervention scenarios (R0 changes only). Generic note only on what lowers a SIRS transmission number; no claims about any community. (3) Sources for every input: BPG protection default of 11 days from Broderick et al. 2011 and Neely et al. 2014; R0 reference range from Lydeamore et al. 2020 (not prefilled). Share given BPG and days to BPG come from this dataset.
- **Not claimed:** that point-of-care testing reduces ARF or RHD (too few linked cases, too early), that the treatment change is proven causal, anything about real communities, any ranking of communities, any advice on treating a person.

## Who says yes
A clinic or program manager reads it; a clinician decides anything about care; community data owners approve before real-data outputs leave the service.
