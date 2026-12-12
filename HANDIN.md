# Hand-in: Perth Sore Spotter

**Name and one line:** Perth Sore Spotter: a one-page view that shows a health service how Strep A testing, results and treatment are going, what changed when point-of-care testing arrived, and which data to double-check. Built on the synthetic Hack for Hearts dataset.

**Who it is for, and what they would do with it:** a clinic or program manager. They would use the page to see testing volume, positivity and time to treatment by region and community; to spot communities with a long gap in recorded tests and ask why; and to see whether the data can be trusted before reporting it upward.

**Where a person says yes:** the manager reads the page and decides what to follow up. A clinician decides anything about care. Nothing here diagnoses, triages or recommends treatment. Before real-data outputs leave a service, the communities' data owners approve them. Open question for the specialists: who at a service signs off a "quiet period" flag before it goes to a regional team?

**How we used the data**
- *Trusted:* test dates and methods; the final result (repeat result if present, else the first; lab culture as fallback when point-of-care never gave a valid result); treatment dates; the community start dates for point-of-care testing.
- *Handled openly, not silently dropped:* 4.7% of point-of-care first runs were invalid, indeterminate or aborted (repeat used); 5.6% of samples had protocol deviations (kept, reported); 505 of 4,893 positives have no treatment record (shown as a count, not as an error, because it may be missing data, a referral or a documented reason); 4 visits where the point-of-care flag disagrees with the community's start date (kept: they fit a device outage).
- *Hidden:* any group with fewer than 5 valid tests.
- *Threw out (before any counting, raw data kept, every change justified in `data_clean/CLEANING.md`):* 8 pairs of same-person, same-day visit records that contradicted each other (16 visits, with their tests and treatment), and 39 duplicate analyser messages. We also set to unknown 439 "no skin sores" answers that contradicted an impetigo diagnosis, and 151 Indigenous statuses assigned to people who answered "Prefer not to say". ARF episodes before age 3 were flagged, not removed. We did not rank operators, and we did not rank or colour communities as better or worse.
- *Modelling:* we tested whether a SIRS transmission model could be fitted. The data show no dynamics (flat positivity, no seasonality, no persistence), so we report that instead of a fitted rate. The what-if (faster treatment shortens infectious time) uses the real treatment delays and clearly labelled assumptions.
- *Would not claim:* that point-of-care testing reduces ARF or RHD (only 49 of 7,702 ARF episodes link to a Strep A visit, and ARF takes years to appear); that the faster treatment is proven to be caused by the test (observational, start dates may not be random); anything about real places or communities; a transmission rate or R0 for any community; or a message aimed at individuals about the effect of their own treatment decision; positivity as how common Strep A is.

**Main finding (synthetic data):** treatment within one day of the visit was flat before a community started point-of-care testing and about 47 percentage points higher afterwards (95% interval 43 to 53), compared with communities that had not started yet. Point-of-care and lab culture agreed on 98% of lab-positive and 96% of lab-negative samples.

**Repo:** see the team repo link on the Team tab. Demo: open `docs/index.html` (single file, works offline).

Data: Hack for Hearts synthetic dataset, Interfuze, CC BY-NC 4.0.
