# IDX Exchange Data Analyst

Python utilities for exporting, combining, and validating CRMLS listing and sold
datasets.

## Data handling

Raw MLS exports and generated analysis outputs are local-only. Do not commit
files in `csv/`, `reports/`, or any tabular data files such as `*.csv` to
GitHub. The repository is configured to ignore those files, and the included
pre-commit hook blocks CSVs and common secret file types if they are staged by
mistake.

To enable the hook in this clone:

```bash
git config core.hooksPath .githooks
```

## Local credentials

The export scripts read the IDX Exchange token key from an environment variable:

```bash
IDXEXCHANGE_TRESTLE_TOKEN_KEY=your-local-token-key
```

Use `.env.example` as a template for local setup. Keep real `.env` files and
token keys out of Git.

## Setup

```bash
pip install -r requirements.txt
```

## Weeks 4–5: data cleaning and preparation

Run the cleaning script after the Weeks 2–3 mortgage enrichment:

```bash
python python/weeks_4_5_data_cleaning.py
```

The default input is the combined Residential sold dataset for January 2024
through August 2026 with mortgage rates. This one command writes both `_Cleaned.csv`
and the authoritative `_Cleaned_Final.csv`, with quality reports in
`reports/weeks_4_5/` and final decisions in `reports/weeks_4_5/final/`. To use another file, edit
`INPUT_FILE`, `OUTPUT_FILE`, and `REPORT_DIR` near the top of the script.
The default encoding is UTF-8, matching the generated combined CSVs. For a raw
Windows export, use `run(encoding="cp1252")`.

For Jupyter, open `python/weeks_4_5_data_cleaning.ipynb` and choose **Run All**.
It expands the script's cleaning rules into 25 short code cells with data previews,
type confirmations and quality tables. Charts show numeric errors, date violations,
missingness before/after cleaning, geographic issues and numeric distributions.
A printed comparison summary reports counts, mean, median, standard deviation,
minimum and maximum for sale price, living area, days on market, bedrooms,
bathrooms and price per square foot. You can run it from the project folder or the `python/` folder.
The last cells export the cleaned data and reports without repeating the cleaning.
The variables `sold` and `reports` remain available for inspection. Notebooks and
their outputs remain local and ignored by Git because they can contain MLS data.

Every row is retained. Invalid numeric measurements and unusable coordinate
pairs become null with boolean flags; dates are checked without reordering them.
The initial cleaning leaves missing values null; final preparation then applies
the investigated policy below. The script documents each transformation and why.
The summary includes row counts, date flag counts and geographic screening
results. Field reports confirm types, null counts and conversion failures;
separate audits retain invalid tokens and coordinates with source record numbers.
The geographic envelope is approximate and does not establish exact state
membership. Use `schema.json` when loading the CSV to restore dates, nullable
numbers, booleans and string identifiers.

Run the focused cleaning checks with:

```bash
python -m unittest discover -s python -p "test_weeks_4_5_data_cleaning.py"
```

## Missing-data experiments and preparation

Notebook sections 26–37 explain MCAR, MAR and NMAR, show missingness by property
type, compare deletion and imputation, and document field-level decisions. The
default displays saved results after checking the input file hash, experimental
code and configuration. Set `RERUN_EXPERIMENTS = True` to repeat model fitting.
The existing common-statistics section still uses observed cleaned values.

To reproduce the experiments and create a separate analysis copy:

```bash
python python/weeks_4_5_missing_data_experiments.py
```

The experiments require scikit-learn (included in `requirements.txt`). They use
group-separated holdouts, train-only preprocessing, three split seeds, two
masking seeds and four mechanisms: MCAR, MAR, NMAR_high and NMAR_low. For each
of 11 fields, 20% of observed holdout values are hidden and four methods compared.
These simulations do not identify the true missingness mechanism.

Reports and the explanation are saved in `reports/weeks_4_5/missing_data/`.
The exploratory `_Cleaned_AnalysisReady.csv` preserves all rows and the original cleaned
file. Nine mostly/entirely empty fields are removed. Only supported missing
OriginalListPrice and BathroomsTotalInteger values are imputed after passing
the experimental screen; every estimate has an audit record and flag. Other
gaps remain explicit. A price-analysis eligibility flag excludes unknown prices
from price calculations without deleting those records from the master view.
Imputation is for exploratory predictors, not confidence intervals or tail estimates.

## Final missing-data decisions

The final deliverable is `_Cleaned_Final.csv`, produced by the main cleaning
script. The helper `python/weeks_4_5_missing_data_finalization.py` applies the
policy and records the follow-up investigations. Notebook sections 38–41 show
the authoritative final results; sections 26–37 retain the exploratory experiments.

- Retain all 480,486 records; remove the nine sparse fields from the final view.
- Impute only 58 supported bathroom counts; retain original reported counts in
  `BathroomsTotalInteger_observed`. Keep the 12 unknown BoatSlip counts null.
- Leave original list price missing. This revises the earlier exploratory choice:
  the model's high-price NMAR mean bias exceeded the final 5% tolerance and the
  actual missing-price cohort differs substantially from the observed cohort.
- Derive 77 missing acre values and 56 square-foot values from the other explicit
  unit using 43,560 sq ft per acre. Audit and flag conversions; do not assume the
  unit of `LotSizeArea`. Flag conflicting observed lot-size pairs without overwriting them.
- Leave all other unsupported gaps unknown. Never substitute zero for unknown HOA
  fees, false for missing booleans, or guessed dates/coordinates.

Missing-data explanations, counts, decision ledger, source coverage and audits are
in `reports/weeks_4_5/final/`. Reload final types with `final_schema.json`. Eligibility
flags support price, price/area, days-on-market, map and timeline analyses without
deleting rows from the master file. The missingness mechanism and HOA applicability
cannot be established from this export alone; those uncertainties have explicit
conservative handling in the final policy.

## Final handbook check and meeting summary

```bash
python python/weeks_4_5_final_check.py
```

This reloads the complete final CSV using its schema, verifies all four date
types and numeric fields, recalculates invalid-number/date/geographic flags,
and reconciles row counts and reports. It writes `requirements_checklist.csv`,
`data_types_confirmed.csv`, `requirements_check_result.json`, and a bullet-point
`meeting_summary.md` in `reports/weeks_4_5/final/`.

The notebook now has a reading guide and separate required-cleaning, exploratory
experiment and final-decision sections. Section 42 displays the final checklist
and meeting summary. It identifies the authoritative Cleaned_Final CSV clearly;
the earlier exploratory AnalysisReady file is retained only for comparison.

## Week 6: feature engineering and market metrics

Run the Week 6 script with the project environment (or another environment with
`requirements.txt` installed):

```powershell
# For a fresh setup:
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt

.venv/Scripts/python.exe python/weeks_6_feature_engineering.py
```

The entry point is `python/weeks_6_feature_engineering.py`; the spatial helper is
`python/weeks_6_school_districts.py`. The input is the final Weeks 4–5 sold CSV.
The script creates `csv/CRMLSSold_Residential_202401_202608_Week6_MarketMetrics.csv`
and reports in `reports/week_6/`, including the required sample output and county
summary. The Weeks 4–5 files are preserved.

- `PriceRatio` and `CloseToOriginalListRatio` are aliases for
  `ClosePrice / OriginalListPrice`, as defined in the handbook.
- `PricePerSqFt` uses `ClosePrice / LivingArea`. Unknown/nonpositive denominators
  stay null; original list prices are never replaced with current list prices.
- `DaysOnMarket` remains unchanged. `Year`, `Month`, `YrMo` (`YYYY-MM`) and
  `CloseMonth` come from `CloseDate`.
- Listing-to-contract and contract-to-close durations are calendar days. Known
  contradictory timelines remain null; missing date pairs stay unknown.
- Office names are restored from the raw export using one-to-one source record
  identity checks. Summaries cover property types/subtypes, counties/MLS areas,
  listing offices, buyer offices and months, with valid counts for each metric.

The school helper downloads the official CDE 2024–25 district polygons once into
`csv/reference/` and performs the point-in-polygon join locally. No property
coordinates are sent to the boundary service. District types have separate name
and code fields; codes are text to preserve leading zeros. The separate
`school_district_membership.csv` bridge supports legitimate elementary/high
overlap without multiplying the main MLS dataset. Ambiguous, unmatched and
geographically excluded records are explicitly flagged. District boundaries use
a fixed 2024–25 reference vintage across the sales period; they are not school
attendance assignments or a transaction-date-specific boundary history.

The first run needs network access only if the public polygon cache is missing:

```powershell
.venv/Scripts/python.exe python/weeks_6_school_districts.py
.venv/Scripts/python.exe -m unittest discover -s python -p "test_weeks_6_feature_engineering.py"
```

`reports/week_6/schema.json` documents CSV reload types. Segment record shares use
the retained input records; they are not deduplicated transaction market shares.
Unknown office names remain an explicit missing group. All MLS outputs stay local.

The companion `python/weeks_6_feature_engineering.ipynb` has 16 short cells with
sample formula checks, segment previews, monthly charts and school-match coverage.
Select the project .venv kernel. Its default reads verified saved results; set
`REBUILD = True` to repeat the workflow. Display ratios as percentages in Tableau
if desired (1.0 = 100%). The full metric dictionary and sample formula inputs are
in `reports/week_6/`.

```bash
python -m unittest discover -s python -p "test_missing_data_experiments.py"
```

## Week 7: outlier detection and data quality

```powershell
.venv/Scripts/python.exe python/weeks_7_outlier_detection.py
.venv/Scripts/python.exe -m unittest discover -s python -p "test_weeks_7_outlier_detection.py"
```

The input is the final Week 6 Sold CSV. The script saves both
`csv/CRMLSSold_Residential_202401_202608_Week7_Flagged.csv` (all original rows)
and `csv/CRMLSSold_Residential_202401_202608_Week7_Filtered.csv` (analysis subset).
Original values and earlier flags remain intact; new flags use a `week7_` prefix.

- Fixed global 1.5 × IQR fences apply to ClosePrice, LivingArea and DaysOnMarket.
  Quartiles use valid observed values. Equality at a fence is retained.
- The filtered subset excludes missing or business-invalid required values and
  the union of required-field IQR outliers. Zero days on market remains valid.
  Zero/unavailable IQR disables statistical filtering for that field.
- PPSF and PriceRatio receive review-only flags. P1/P99 flags provide sensitivity
  context and do not independently exclude records. No values are imputed/capped.
- This is a central-market analysis subset. Legitimate luxury sales, large homes
  and long marketing periods remain available in the full flagged file.

`reports/week_7/` contains fixed thresholds, median/mean comparisons with valid
counts, county/subtype retention tables, a flagged sample, reload schema and
`week_7_comparison.md`, the written before/after comparison.

The readable companion `python/weeks_7_outlier_detection.ipynb` contains 13 short
cells with saved tables, distribution charts, filtering decisions and final file
locations. Select the project .venv kernel and run top to bottom. Its default
reviews saved exports; set `REBUILD = True` to recreate them using the same script
functions. After rebuilding, run `.venv/Scripts/python.exe reports/verify_week_7.py`
to refresh the independent saved-file check before the notebook's final cell.
MLS data, generated reports and executed notebooks remain local as before.

## Weeks 8–10: Tableau data preparation

```powershell
.venv/Scripts/python.exe python/weeks_8_10_tableau_preparation.py
.venv/Scripts/python.exe -m unittest discover -s python -p "test_weeks_8_10_tableau_preparation.py"
```

Use `csv/tableau/residential_events.csv` as the single row-level source for both
planned workbooks. It unions closed-sale events from the full Week 7 Sold file
with new-listing events from the separate Residential Listing source, using
CloseDate and ListingContractDate respectively. It restores listing-agent fields
through checked source identity matches and includes shared month, city, county,
ZIP and property-subtype dimensions. Source files and Week 7 outputs are unchanged.

`Market*` fields apply all five Week 7 IQR fences to protect averages, including
price ratios. ClosedSalesUnits/NewListingsUnits and listing-side volume preserve
legitimate high-value events. Repeated identical versions collapse; conflicting
ListingKey versions are flagged and excluded from default measures for review.
Authoritative agent/office IDs and January 2026 Listing-source completeness still
need source-owner confirmation. Surrogate-identity rankings are provisional.

See [the Tableau data guide](docs/tableau_dashboard_data_guide.md) for every
required dashboard's measures, dynamic Top 100/filter setup, ZIP roles, additional
dashboard ideas and remaining quality limits. `reports/weeks_8_10/` includes
monthly control totals, four Top 100 reference tables, repeated-key review and
readiness/schema JSON files. The optional `csv/tableau/calendar.csv` supplies all
32 monthly labels and flags the January 2026 coverage concern. Do not replace
row-level data with a Top 100 or monthly summary for interactive dashboards.
After a refresh, `.venv/Scripts/python.exe reports/verify_tableau_preparation.py`
checks saved metrics, event identities, monthly totals and all ranking controls.
This step prepares data; the Tableau `.twbx` workbooks are built separately.

Latest styled local packages are available in `tableau/deliverables/second_editions/` as
`market_analysis_2nd.twbx` (seven dashboards) and `competitive_analysis_2nd.twbx` (six
dashboards). Both were checked in Tableau Public desktop with row-level
extracts, shared filters and dynamic rankings. See the
[delivery and validation guide](docs/tableau_workbook_delivery.md) for the full
checklist, reproduction commands and remaining source-quality limitations.

### Coverage and identity follow-up

```powershell
.venv/Scripts/python.exe python/investigate_tableau_sources.py
.venv/Scripts/python.exe -m unittest discover -s python -p "test_crmls_listing_export.py"
.venv/Scripts/python.exe -m unittest discover -s python -p "test_tableau_source_investigation.py"
```

The investigation writes evidence and `findings.md` under
`reports/weeks_8_10/investigation/` and creates a new
`csv/tableau/residential_events_investigated.csv`. Original sources and the
baseline event export are preserved. January 2026 publication counts remain null
while coverage is unresolved. Conservative agent ranking measures are sensitivity
results excluding unresolved identities, not authoritative corrected rankings.

If the authorized `IDXEXCHANGE_TRESTLE_TOKEN_KEY` environment variable is
configured, `.venv/Scripts/python.exe python/recover_january_2026.py` downloads
authenticated metadata and a new timestamped candidate under `csv/recovery/`.
It never replaces source inputs automatically. Reconcile historical MLS scope
before adopting the candidate. Agent and office keys are system-scoped; inspect
the actual metadata and Member/Office joins rather than assuming a bare MLS ID
is globally unique. Never put credentials in source files or chat.

Listing export now refuses overwrites, validates pagination/count/key/date
completion and saves a checksum/encoding manifest. Concatenation validates those
manifests and supports their UTF-8 encoding while preserving legacy sources.
After a guarded export refresh, run
`.venv/Scripts/python.exe reports/verify_tableau_investigation.py` to verify all
baseline columns, new guards, monthly totals and ranking reference tables.

### Keep private inputs out of GitHub

Only code, synthetic tests and documentation belong in this repository. MLS CSVs,
generated reports, notebooks with outputs, packaged Tableau workbooks, extracts,
and presentation exports remain local and are ignored. `.env.example` contains
only a placeholder; configure real credentials locally through the environment.

Enable the repository hooks in each clone with `git config core.hooksPath .githooks`.
The pre-commit hook blocks private artifact types. The pre-push hook scans the
outgoing revision's reachable history for private files and likely credentials,
reporting paths and rule names without printing matched secrets. These checks
supplement manual review; they cannot detect every possible sensitive value.
Run the history scan manually with:

```powershell
.venv/Scripts/python.exe python/check_git_safety.py
```

Recheck January listing lineage without an API call using
`.venv/Scripts/python.exe python/audit_january_listing_gap.py`.
The audit preserves original inputs and writes its evidence under ignored `reports/`.
