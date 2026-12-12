# PoCT instrument results (HL7) – format guide

Synthetic point-of-care Strep A test results, as a molecular PoCT analyser would send them to a clinic system. Two files hold the same runs:

| File | What it is |
|---|---|
| `gas_poct_runs.csv` | One row per analyser run, already parsed into columns |
| `gas_poct_hl7_messages.txt` | The same runs as raw HL7 v2.5 result messages, for teams who want to parse them |

**All data is synthetic.** No real patients, devices, staff or clinics, and not trial data. Device serials, MAC addresses, tube lots and staff logins are invented.

> The message layout is modelled on the Roche cobas® liat system. COBAS and LIAT are trademarks of Roche. This dataset is not produced, endorsed or validated by Roche, and contains no Roche software or documentation.

## How the runs fit the rest of the data

- **Only PoCT tests have runs.** Laboratory culture tests are in `gas_tests.csv` only.
- **One run per message.** A test that needed a repeat (invalid, indeterminate or aborted first time) has two runs: `run_sequence` 1 and 2.
- **Join keys:**
  - `gas_poct_runs.test_id` / `visit_id` → `gas_tests`, `gas_visits`
  - `gas_poct_runs.message_control_id` ↔ the message ID in the HL7 file (MSH-10)
  - `gas_poct_runs.sample_id` ↔ the sample ID in the HL7 file (PID-3). `S003940` is visit `V003940`
- **Repeats share a sample ID.** Both runs of a repeated test carry the same `sample_id`; tell them apart with `run_sequence` (CSV) or the run number and time (HL7).
- **Placing a result in a community.** Each clinic has exactly one analyser, so the device serial (NTE) or MAC address (OBX-18) tells you the clinic. `gas_poct_runs.csv` has both `device_serial` and `clinic_name`.
- **The analyser never knows the patient.** It only receives the sample ID; name is always `unknown` and sex `U`. The link to a person is through the clinic's records (here, the visit and participant tables).

## The HL7 file

- Plain text, UTF-8. A short `#` comment header, then one message per run.
- Messages are separated by a blank line; segments are one per line. (Real HL7 transmissions use carriage returns between segments and send one message at a time.)
- Fields are split by `|`, components within a field by `^`. Field numbers below count from the segment name (MSH is counted the HL7 way, where the first `|` is field 1).

### Message structure

Every message has the same nine segments, in this order:

| # | Segment | Purpose |
|---|---|---|
| 1 | `MSH` | Message header: sender, time sent, message type, message ID |
| 2 | `PID` | Sample identification |
| 3 | `ORC` | Order control (always `NW`) |
| 4 | `OBR` | Test requested, who ran it, who released it |
| 5 | `NTE` | Run details (run number, device, software, tube) |
| 6 | `OBX` (NM) | Run header: target, operator, device, analysis time |
| 7 | `NTE` | Regulatory note, plus abort reason if aborted |
| 8 | `OBX` (ST) | Result in words |
| 9 | `OBX` (NM) | Ct value |

### Fields that matter

| Segment / field | Meaning | Example | CSV column |
|---|---|---|---|
| MSH-7 | Time the message was sent (UTC) | `20230702033517+0000` | `message_datetime_utc` |
| MSH-9 | Message type (fixed) | `ORU^R30^ORU_R30` | – |
| MSH-10 | Unique message ID | `a8611f32-…` | `message_control_id` |
| MSH-12 | HL7 version (fixed) | `2.5` | – |
| MSH-18 | Character set (fixed) | `UNICODE UTF-8` | – |
| PID-3 | Sample ID | `S012034` | `sample_id` |
| PID-5 / PID-8 | Name / sex (always unknown) | `unknown` / `U` | – |
| OBR-4 | Assay requested | `Liat Strep A Assay` | `assay` |
| OBR-32 | Approver login if released by hand. `N/A` = released automatically; `System` = an aborted or invalid run released by the analyser. Both are blank in the CSV | `c050_rn1` | `approver` |
| OBR-34 | Operator login | `c050_rn2` | `operator` |
| NTE-3 (first NTE) | Run details, `key=value` pairs split by `;` | `Run=00046;Device=M1-E-49021;…` | `run_number`, `device_serial`, `software_version`, `tube_id`, `tube_expiry`, `tube_lot` |
| OBX-3 | Target and assay short name; `Unknown Target` if aborted | `Strep A (SASA)` | `observation_id` |
| OBX-16 | Operator login (same as OBR-34) | `c050_rn2` | `operator` |
| OBX-18 | Device MAC address | `f8:dc:7a:56:79:95` | `device_mac` |
| OBX-19 | Analysis time (UTC) | `20230702033503+0000` | `analysis_datetime_utc` |
| NTE-3 (second NTE) | Regulatory note, plus abort reason | `EUA/IVD; Aborted by System` | `regulatory_note`, `abort_reason` |
| OBX-5 (ST line) | Result | `Detected` | `interpretation` |
| OBX-5 (Ct line) | Ct value at full precision, or `""` if none (the CSV rounds to 2 decimals) | `36.206982816696154` | `ct_value` |

### Result values

| Result | Meaning | Ct value |
|---|---|---|
| `Detected` | Strep A found | A decimal, e.g. `19.24`. Lower Ct = more bacteria |
| `Not Detected` | Strep A not found | `""` |
| `Indeterminate` | Unclear; repeat recommended | `""` |
| `Invalid` | Run failed its checks; repeat recommended | `""` |
| `Aborted` | Run stopped by the user, the system or the script; target shows as `Unknown Target (SASA)` | `""` |

Times use the format `YYYYMMDDhhmmss+zzzz`. In this dataset HL7 times are UTC (`+0000`). The CSVs `sample_collection_date`/`_time` and `visit_date` are clinic **local** time, so convert before comparing: WA UTC+8, NT UTC+9:30, QLD UTC+10, SA UTC+9:30 (+10:30 in daylight saving, Oct to Apr), NSW UTC+10 (+11 in daylight saving). Python: `zoneinfo.ZoneInfo('Australia/Darwin')` etc. A morning run in the NT is the previous evening's date in UTC, so group by local date.

### Example: Detected

```
MSH|^~\&|cobas Liat|Roche|Host|Healthcare Provider|20230702033517+0000||ORU^R30^ORU_R30|a8611f32-85af-4a36-b590-b6afafc60189|P|2.5||||||UNICODE UTF-8
PID|||S011878||unknown|||U
ORC|NW
OBR||||Liat Strep A Assay|||||||O||||||||||||||F|||||||N/A||c048_rn2
NTE|||Run=00043;Device=M1-E-26792;Version=3.4.0.1219;Tube=72477;TubeExp=2024-09-30;TubeLot=23121C
OBX||NM|Strep A (SASA)||0|0|||||F|||||c048_rn2||f8:dc:7a:15:3e:c9|20230702033503+0000
NTE|1||EUA/IVD
OBX||ST|Strep A (SASA)||Detected||||||F
OBX||NM|Strep A (SASA)^99_ROC^S_OTHER^Other Supplemental^IHE LPOCT||36.206982816696154||||||F
```

### Example: aborted run

```
MSH|^~\&|cobas Liat|Roche|Host|Healthcare Provider|20230831000655+0000||ORU^R30^ORU_R30|5c460b36-2be4-4b0a-ba0e-8e670da1a82d|P|2.5||||||UNICODE UTF-8
PID|||S000170||unknown|||U
ORC|NW
OBR||||Liat Strep A Assay|||||||O||||||||||||||F|||||||System||c001_rn1
NTE|||Run=00041;Device=M1-E-19459;Version=3.4.0.1219;Tube=96396;TubeExp=2024-09-30;TubeLot=23121C
OBX||NM|Unknown Target (SASA)||0|0|||||F|||||c001_rn1||f8:dc:7a:ec:69:ac|20230831000559+0000
NTE|1||EUA/IVD; Aborted by User
OBX||ST|Unknown Target (SASA)||Aborted||||||F
OBX||NM|Unknown Target (SASA)^99_ROC^S_OTHER^Other Supplemental^IHE LPOCT||""||||||F
```

## Parsing tips

- Split the file on blank lines to get messages; skip lines starting with `#`.
- Split each line on `|`; the first value is the segment name. There are two `NTE` and three `OBX` segments per message, so use their order (or the OBX value type, `NM` or `ST`, plus whether OBX-3 contains `99_ROC`) to tell them apart. On the Ct line, OBX-3 is `Strep A (SASA)^99_ROC^…` in this file, but a live analyser may send `Strep A^Strep A (SASA)^99_ROC^…`: find the component that contains `(` rather than always taking the first one.
- Compare result words without case (`Not Detected` / `Not detected`) so your parser keeps working on a live feed.
- Python's [`hl7`](https://pypi.org/project/hl7/) package can parse these messages if segments are joined with `\r`.

## Assumptions

- **Assay code and target:** OBR-4 `Liat Strep A Assay`, OBX-3 `Strep A (SASA)`, taken from example messages supplied for the hackathon.
- **Devices and staff:** one analyser per program community, with invented device serials, software versions, tube lots and staff logins.
