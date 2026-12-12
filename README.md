# Perth Sore Spotter

Hack for Hearts 2026 (Perth AI, Curtin). A one-page view of Strep A testing, positivity and time to treatment for a health service manager. Built on the **synthetic** Hack for Hearts dataset (Interfuze, CC BY-NC 4.0). No real people, clinics or communities.

- `docs/index.html`: the dashboard (single file, works offline, open it in a browser).
- `scripts/build_aggregates.py`: reads `data/*.csv`, writes suppressed aggregates (`docs/agg.json`) and rebuilds the page. Run: `pip install duckdb && python scripts/build_aggregates.py`.
- `scripts/guard.py`: read-only, aggregate-only SQL guard for any future question-answering layer.

## How we used the data
- **Trusted:** test dates, methods, final results (repeat result if present, else first; lab culture as fallback for PoCT with no valid result), treatment dates.
- **Handled openly:** 4.7% of point-of-care first runs invalid/indeterminate/aborted; 5.6% of samples with protocol deviations; positives with no treatment record; duplicate visit rows; a few visits whose point-of-care flag disagrees with the community start date. Reported, not silently dropped.
- **Hidden:** any group with fewer than 5 valid tests.
- **Not claimed:** that point-of-care testing caused faster treatment (different places and times), anything about real communities, any ranking of communities, any advice on treating a person.

## Who says yes
A clinic or program manager reads it; a clinician decides anything about care; community data owners approve before real-data outputs leave the service.
