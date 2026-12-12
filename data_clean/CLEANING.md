# Cleaning log

`data_clean/` is a cleaned copy of `data/`, made by `scripts/clean_data.py`. **The raw files in `data/` are unchanged**, so every decision here can be checked or undone. Rerun with:

```
python scripts/clean_data.py
```

Same file names and columns as `data/`. Any table not listed below is byte-for-byte identical to the raw file.

| File | What it holds |
|---|---|
| `removed/<table>.csv` | Every removed row, with a `removal_reason` column |
| `changes.csv` | Every changed value: table, key, column, old value, new value, reason |
| `flags/arf_onset_under_3.csv` | Records kept but worth treating with care |

The dataset is synthetic (Hack for Hearts, Interfuze, CC BY-NC 4.0). The licence asks that changes are indicated: this file is that notice.

## Summary

| Rule | Problem | Action | Rows affected |
|---|---|---|---|
| R1 | HL7 messages sent twice | Removed the second copy | 39 messages |
| R2 | Same person, same day, two conflicting visit records | Removed both records and everything that hangs off them | 8 pairs: 16 visits, 15 tests, 2 analyser runs + 2 HL7 messages, 15 treatment, 15 outcome rows |
| V1 | Impetigo diagnosed but "skin sores = No" | Blanked `skin_sores_present` (kept the visit) | 439 visits |
| V2 | "Prefer not to say" assigned an Indigenous status | Blanked `indigenous_status` (kept the patient), recomputed monthly Indigenous counts and rates | 151 patients, 124 region-months |
| F1 | ARF onset before age 3 | **Kept**, flagged | 77 episodes |
| – | Other things that looked dirty | **Kept**: see "Checked and not changed" | – |

## Removals and why

### R1. Duplicate HL7 messages: 39 removed
`gas_poct_hl7_messages.txt` had 6,239 messages for 6,200 analyser runs. The 39 extras each reuse a message ID (MSH-10) and are **byte-identical** to the message just before them, the pattern of a resend after a lost acknowledgement. A message ID is meant to be unique, and anyone counting results from the HL7 file would count those 39 runs twice. Keeping the first copy loses no information. The script checks the copies are identical before dropping one, and stops if a repeated ID has different content.

### R2. Conflicting same-day duplicate visits: 8 pairs removed
Eight participants have two visit records on the same date. All 8 pairs **contradict each other** on clinical fields, for example:
- pharyngitis in one record and impetigo in the other;
- skin sores Yes vs No;
- different lesion counts, symptoms or recruitment source;
- in one pair, eligible for a test in one record and not in the other.

**Why remove both, not keep one:** nothing in the data says which record is right. Keeping either one means guessing, and keeping both double-counts the person-day in visit, positivity and treatment figures.

**Why remove the linked rows too:** tests, runs, HL7 messages, treatment and outcome rows all belong to a removed visit. Leaving them would create orphans that point to nothing.

**Impact:** 16 of 12,567 visits (0.13%). None are linked to an ARF episode (the script checks this). The participants are kept: they consented and may have other visits. As a result, 1 participant now has no visits, and 4 have a consent date earlier than their first remaining visit.

## Values blanked and why
In both cases the **row is good apart from one field**, so only that field is blanked. Removing the rows would throw away valid test, treatment and register data.

### V1. Impetigo with "no skin sores": 439 values blanked
Impetigo *is* a skin-sore infection, so "GAS impetigo" with `skin_sores_present = No` is a contradiction. The evidence points both ways:
- the diagnosis, and the skin swab site recorded for the 388 tested visits, suggest sores were present;
- the lesion count is blank, which fits "No".

The true value can't be told, so it is set to blank (unknown) rather than guessed. The diagnosis, test and treatment are kept. Analyses using `skin_sores_present` should treat blank as unknown. Stephane's dashboard does not use this column.

### V2. "Prefer not to say" given an Indigenous status: 151 values blanked
In `patients`, the detailed answer was "Prefer not to say" for 151 people. The summary `indigenous_status` still classed 137 of them as Indigenous and 14 as Non-Indigenous. Assigning a status someone declined to give is misclassification. It also feeds straight into Indigenous ARF rates. Their `indigenous_status` is now blank (not stated), and the detailed answer is kept as it was.

Because `monthly_counts.arf_cases_indigenous` is derived from this field, the script:
1. first checks it can reproduce the raw counts exactly from the episodes;
2. recomputes them with the cleaned status;
3. rescales `rate_per_100k_indigenous` by the same ratio. The population denominator is unchanged.

124 region-months changed. `gas_participants` already stores the detailed answer and was left alone.

## Kept on purpose

### F1. ARF onset before age 3: 77 episodes flagged, not removed
ARF is very rare under 3, so these are suspicious. They are kept for three reasons:
- the onset date, date of birth and `age_at_onset` agree exactly, so this is not a typing error;
- 71 of these patients have no other ARF episode, so removing the episode would leave register records (44 at priority 4, "ARF history without RHD"; 27 with RHD) with no ARF history, and 7 later "Recurrent" episodes with no first episode;
- fixing that would mean deleting whole patients, with their injections, echoes and surgery: far more data than the problem justifies.

They are listed in `flags/arf_onset_under_3.csv`, so an analysis can exclude them in one step and report that it did.

### Checked and not changed
- **4 Bluebush Ridge visits (Mar–Apr 2025) marked "point-of-care not available"** although the community started in Sept 2023. Three of them were then tested by lab culture, which fits a real device outage rather than an error. Kept.
- **Sore-throat visits with skin sores but no skin swab site (473):** the swab site follows the diagnosis (throat swab for pharyngitis). Not an error.
- **Positives with no treatment (about 500) and negatives treated (962):** clinicians can treat on suspicion, refer, or have a recorded reason. These are reported, not cleaned.
- **30 point-of-care tests still invalid after the repeat run:** all have a lab culture result to fall back on, as the dataset README describes.
- **Analyser tube IDs reused (186 IDs, 28 within one lot):** tube IDs are not documented as unique. Don't use them as a key.

## Check after cleaning
- The quality checks were re-run on `data_clean/`. Every key, allowed value and date format still passes. HL7 messages and analyser runs now match one-to-one (6,198 each), with no duplicate IDs.
- Stephane's pipeline (`build_silver.py`, `build_aggregates.py`) runs on the cleaned data, and all 11 tests pass. The main results barely move:
  - treatment within one day after point-of-care starts: +47.4 → +47.35 percentage points;
  - point-of-care vs lab agreement on positives: 97.8% → 97.8%.
