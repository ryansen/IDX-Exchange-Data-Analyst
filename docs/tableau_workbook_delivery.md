# Weeks 8–10: completed local Tableau workbooks

Latest visual review: use `tableau/deliverables/second_editions/market_analysis_2nd.twbx`
and `competitive_analysis_2nd.twbx`. Reproduce with
`python/polish_tableau_second_editions.py` after building the simplified packages.
These copies use consistent navy headers, teal charts and chart-card backgrounds.
They also repair seven bare County filter references and the agent dashboard's
incorrect office-volume panel, replacing it with agent sale units. Extracts and
metric formulas are unchanged. The date-filter/ranking recalculation was checked
in Tableau Public desktop. Local completion does not imply online publication.
Unknown ZIP locations, provisional agent IDs and January listing coverage remain
source limitations. Packaged workbooks and validation evidence are intentionally
excluded from GitHub.

Latest simplified layout: use `tableau/deliverables/simplified/`.
Market now has seven dashboards: five required individual metrics, median PPSF,
and an overview containing all six. Competitive now has six dashboards: the four
required views, Office Positioning, and an overview containing all five (agent
and office views each retain separate volume/unit charts). Worksheet tabs are
hidden, all five controls remain shared, and data/formulas are unchanged.
Prior versions are preserved under `tableau/deliverables/reviewed/backups/`.
Rebuild this layout with `python/simplify_tableau_dashboards.py` after preparing
the repaired source packages. This supersedes the earlier six/five dashboard
counts below; the prior review remains a historical record.

November 29 review: native reopening exposed unqualified County filter references
in the original packages. Preserved, repaired copies are under
`tableau/deliverables/reviewed/`. Use those copies; see
`reports/weeks_8_12_review/review.md` for screenshots, limitations and rubric status.
The validator now rejects bare worksheet filter references.

Prepared and checked in Tableau Public 2026.3 on November 19, 2026.
Open the packaged files under `tableau/deliverables/`:

- `market_analysis.twbx`: six dashboards and eight worksheets.
- `competitive_analysis.twbx`: five dashboards and seven worksheets.

Each package includes its own identical Hyper extract. No CSV connection or
external data path is required to open it. Tableau's online background-map
service supplies the map tiles. The original prototypes remain in
`tableau/prototypes/`; use the deliverables for the completed work.

## Requirements covered

Every dashboard has Month, County, City, ZIP code and Property subtype controls.
Selections are shared across worksheets within each workbook. The two separate
workbooks have independent selections. The default reporting period is January
2024 through August 2026, the latest available source month.

| Workbook | Dashboard | Contents |
|---|---|---|
| Market | Monthly median close price | Monthly median of eligible sale prices |
| Market | Average days on market | Monthly arithmetic mean of eligible DOM |
| Market | Average close-to-original-list ratio | Monthly arithmetic mean, displayed as a percentage |
| Market | New listings | Monthly ListingContractDate event units; January 2026 unavailable |
| Market | Closed sales | Monthly CloseDate event units |
| Market | Market balance | New listings per closed sale, share sold above original list, and monthly median PPSF |
| Competitive | Listing-agent leaders | Separate Top 100 charts for volume and units |
| Competitive | Listing-office leaders | Separate Top 100 charts for volume and units |
| Competitive | ZIP heat map - median close price | Color at Tableau's geographic ZIP locations, using median eligible prices |
| Competitive | ZIP heat map - homes sold | Color at geographic ZIP locations, using sale-unit totals |
| Competitive | Office positioning | Average DOM versus average price ratio, sized by office units; minimum 20 selected sale units |

Use the dashboard tabs along the bottom. Scroll inside a ranking chart to see
the remaining ranks. Hover over marks for values and full entity labels.
To compare one month on a map, set both Month endpoints to that month's first
day. Choose `(All)` to reset a categorical control. Unknown dimensions remain
selectable as Null; no city, ZIP or subtype was guessed.

## Data and calculations

The source is `csv/tableau/residential_events_investigated.csv`. Its compact
extract contains 1,109,188 unique event records across 32 months. Sale and listing
events share one source, with a unique EventID, avoiding a many-to-many join.
Medians and averages recalculate from event records after filtering.

Unfiltered controls:

| Control | Value |
|---|---:|
| Closed sale units | 479,782 |
| New listing units excluding unavailable January 2026 | 627,184 |
| Central-market price observations | 368,448 |
| Top 100 agent volume, conservative identity subset | $44,290,785,600.39 |
| Top 100 office volume, normalized source labels | $310,598,532,095.00 |

Price, DOM, price ratio and PPSF use the existing central-market eligibility
rules from Week 7. Sale counts and valid listing-side sales volume retain
legitimate high-value sales. Thus counts and price-observation denominators
differ intentionally. The custom listing/sale flow ratio is not months of
inventory, and the above-list share uses only nonmissing eligible price ratios.

Ranking charts sort the selected population by the displayed SUM, then use
`INDEX() <= 100` as a table-calculation filter. Dimension/date selections precede
the cutoff. Volume and unit rankings can contain different people/offices;
the units chart does not merely reuse the volume leaders. Tied metric values
can exchange positions without implying a meaningful performance difference.

## Geographic scope and limits

Only the ZIP maps apply an additional plausibility rule: supplied State must be
CA and the five-digit ZIP must fall in the 900xx–961xx range. This follows the
range of California prefixes in the [USPS district prefix list](https://about.usps.com/what/performance/service-performance/zip-3-by-area-district.htm).
It is a screening rule, not proof that a ZIP is active, belongs to the supplied
county, or matches a property's address. Nothing is reassigned to a guessed ZIP.

The rule excludes 434 event rows, including 79 sale units and 56 central-market
price observations, from maps only. They remain in other dashboards. The map
candidate population contains 479,703 sale units and 368,392 price observations
before Tableau geocoding. Tableau additionally reported 58 unknown geographic
combinations on the price map and 96 on the homes-sold map at the default scope.
Those are unknown map marks, not counts of excluded source records. Consequently
map totals can be lower than overall sales totals.

These are ZIP-location color maps, not property-coordinate scatter plots,
ZIP boundary polygons, or a continuous density estimate. Color represents the
ZIP aggregate for the selected period. ZIPs without a positive sale/price
aggregate are omitted. Other dashboards retain the full prepared source scope,
including the small number of non-California source labels.

## Validation and publication decision

Both files opened successfully in Tableau Public and were saved locally from
Tableau. All required dashboard layouts were inspected. Native checks confirmed
the January listing gap, currency/percentage formatting, shared county and
subtype selections, synchronized dates across the three custom market panels,
100 ranking marks, changed ranking membership after filtering, and both maps.

Independent Hyper SQL matched the native Top 100 volume controls for the full
population, Los Angeles County, and January 2025 onward. For example, the latter
agent selection totaled $33,684,579,250.10 with 100 marks and a different leader.
The validation script checks package integrity, embedded-extract identity,
dashboard/filter presence, unique events, date coverage and missing January
listing values. It writes monthly and ranking controls for county, city, ZIP,
subtype and date selections under
`reports/weeks_8_10/workbook_validation/`.

The workbooks are complete for local review. Unqualified publication remains
blocked by the previously documented source limitations:

- January 2026 Listing coverage is incomplete. Its new-listing measure is null
  across all events, shown as a gap with an explicit caption. It is never zero
  filled, interpolated, or reconstructed from Sold records. Other months have
  not been independently certified as complete MLS coverage.
- Authoritative agent IDs are unavailable. Agent rankings use the conservative
  surrogate-identity subset and exclude unresolved identities. They remain
  provisional and incomplete; they are not a verified league table. Office
  groupings represent normalized source labels, not verified legal entities.
- Unknown and inconsistent ZIP data remain source-quality limitations.

No workbook was uploaded or published to Tableau Public. No Git changes were
pushed. Packaged data and validation outputs stay in the existing ignored local
data/report paths.

## Reproduce

Use the project virtual environment and installed Tableau sample workbook:

```powershell
.venv/Scripts/python.exe python/build_tableau_workbooks.py
.venv/Scripts/python.exe python/validate_tableau_workbooks.py
```

The builder caches the typed extract by input fingerprint. It rebuilds worksheet
definitions and packages, resetting the native-verification marker to false.
After a rebuild, open both packages in Tableau, repeat the interaction checks,
save locally through **File > Save**, and rerun validation. **Ctrl+S in Tableau
Public is the publish command**, so use the explicit local menu item.

Refresh the cleaning, engineering, Tableau preparation and source investigation
steps before rebuilding if source data change. The fixed reporting bounds and
snapshot control expectations must also be updated and reviewed for a new data
snapshot.
