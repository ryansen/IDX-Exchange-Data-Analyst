# Weeks 8–10 Tableau data guide

The completed local workbooks are in `tableau/deliverables/market_analysis.twbx`
and `tableau/deliverables/competitive_analysis.twbx`. See the
[workbook delivery guide](tableau_workbook_delivery.md) for the dashboard checklist,
native Tableau checks, map exclusions and publication limitations.

Run `python/weeks_8_10_tableau_preparation.py` with the project .venv to refresh
`csv/tableau/residential_events.csv` and `csv/tableau/calendar.csv`. Read the
current counts and coverage findings in `reports/weeks_8_10/readiness_summary.json`
and compare Tableau totals to `reports/weeks_8_10/monthly_controls.csv`.

## Connect and set the types

Use **residential_events.csv as the single row-level data source in both
workbooks**. It contains two event types: Closed Sale and New Listing. One row
represents the canonical version of one ListingKey within that event type.
The same ListingKey can legitimately have a listing event and a sale event.
EventID is unique across the entire export. Do not join Sold to Listings or to
the school membership bridge: that can multiply prices, volume and units.

- Set EventDate and EventMonth to Date. EventMonth is a real first-of-month date.
- Keep ListingKey, EventID, PostalCode, ListAgentID and ListOfficeID as strings.
- The sources include a small number of non-California state labels. For a
  California-only analysis, apply StateOrProvince=CA consistently to both
  workbooks and recalculate controls for that scope. Do not interpret OS, BC or
  a missing state as a confirmed US location.
- Set Country to Country/Region, StateOrProvince to State/Province, CountyOrParish
  to County, City to City and PostalCode to ZIP Code/Postcode. Include Country and
  StateOrProvince as geographic context. ZIP heat maps use Tableau's ZIP geography,
  not average property coordinates. Review unknown locations in Tableau.
- Filter dates using **EventMonth**, shared by both event types. Use City,
  CountyOrParish, PostalCode and PropertySubType from this same data source.
- Use January 2024 through the latest month in the readiness report. Do not use
  TODAY() or Listing-source CloseDate to extend the reporting period.
- Use the calendar as a month scaffold only when needed: relate its MonthStart
  (one) to EventMonth (many). Do not inner-join away zero/missing months. A missing
  source month is unknown, not proof of zero activity.

Tableau references: [geographic roles](https://help.tableau.com/current/pro/desktop/en-us/maps_data.htm)
and [context filters](https://help.tableau.com/current/pro/desktop/en-us/filtering_context.htm).

## market_analysis.twbx

All required charts use EventMonth on the monthly date axis. Apply the shared
City, CountyOrParish, PostalCode and PropertySubType filters to all worksheets.

| Required dashboard | Tableau measure | Interpretation |
|---|---|---|
| Monthly median close price | `MEDIAN([MarketClosePrice])` | Central-market eligible sales only |
| Average days on market | `AVG([MarketDaysOnMarket])` | Zero DOM is valid; null is not zero |
| Average close-to-original-list price ratio | `AVG([MarketCloseToOriginalListRatio])` | Format as a percentage; 1.0 = 100% |
| New listings | `SUM([NewListingsUnits])` | ListingContractDate events from the Listing source |
| Closed sales | `SUM([ClosedSalesUnits])` | CloseDate events from the Sold source |
| Own design: supply and sales activity | Both unit measures plus the calculation below | Compare flows, not inventory |

Optional supply-to-sales activity calculation:

```text
IF SUM([ClosedSalesUnits]) > 0 THEN
    SUM([NewListingsUnits]) / SUM([ClosedSalesUnits])
END
```

This is a ratio of monthly flows, not months of inventory or a cohort conversion
rate. No active-inventory history is available in the prepared inputs.
Show `COUNT([MarketClosePrice])` in tooltips as the sample size for price metrics.
Do not average county medians or use SUM(ClosePrice)/SUM(OriginalListPrice) as a
substitute for the requested average of record-level ratios.

## competitive_analysis.twbx

Keep the full row-level source so Top 100 changes when filters change. The four
saved top100 CSVs are QA references only; do not use a pre-truncated ranking as
the interactive data source.

| Required dashboard | Dimension and measure |
|---|---|
| Top 100 listing agents by volume | ListAgentID / ListAgentLabel; `SUM([AgentSalesVolume])` |
| Top 100 listing agents by units | ListAgentID / ListAgentLabel; `SUM([AgentSalesUnits])` |
| Top 100 listing offices by volume | ListOfficeID / ListOfficeName; `SUM([OfficeSalesVolume])` |
| Top 100 listing offices by units | ListOfficeID / ListOfficeName; `SUM([OfficeSalesUnits])` |
| ZIP heat map: median close price | PostalCode; `MEDIAN([MarketClosePrice])` |
| ZIP heat map: homes sold | PostalCode; `SUM([ClosedSalesUnits])` |
| Own design: office geographic footprint | Office volume/units by county and property subtype |

For each ranking, filter AgentRankingEligible or OfficeRankingEligible to True.
Apply month and geographic/property-subtype filters **as context filters before
the Top 100 filter**, so the ranking is recalculated within the user's selection.
Rank separately for volume and units, or use an explicit measure selector. Handle
ties visibly. Sales volume is listing-side reported ClosePrice, counted once per
eligible listing; it is not agent commission or both-side transaction credit.
Co-list/co-buyer agents are not given duplicate sales credit.

ZIP maps use ZipMapEligible=True and need month, city, county, ZIP and subtype
filters. Units and volume intentionally retain legitimate high-value sales;
central-market IQR eligibility applies to the Market* fields only.

## Data decisions and remaining limitations

- The full Week 7 file is the starting point. Five-field IQR eligibility now
  guards ClosePrice, LivingArea, DaysOnMarket, PPSF and PriceRatio for market
  averages. Extreme original-list-price ratios therefore stay out of the
  MarketCloseToOriginalListRatio average. Original values remain available.
- Repeated identical listing versions collapse to one record. Conflicting
  versions (dates, prices, filter dimensions or listing-side identities) remain
  flagged and have zero default units and null default volume/market measures.
  `repeated_key_review.csv` preserves all versions for source reconciliation.
  The latest source version is shown for inspection; it does not resolve the
  conflict. This avoids silently assigning conflicting sales to a month/agent.
- A future CloseDate in the Listing source is not evidence of a completed sale.
  Closed-sales counts and ranking volume use the Sold source exclusively.
- Missing city/subtype values stay unknown and can be selected as Null in filters.
  Invalid ZIP codes are not padded or guessed. A five-digit prefix of a supplied
  ZIP+suffix is retained; malformed suffixes do not establish ZIP deliverability.
  Unknown ZIP records remain in overall totals but cannot be placed on ZIP maps.
- Agent and office MLS/license IDs are absent. AgentID is a surrogate from a
  normalized supplied email, falling back to name + office. Emails are omitted
  from exports. Shared emails can merge identities, and missing/changing emails
  can split an agent. Office IDs group normalized source names, not verified
  franchise/legal entities. Rankings are provisional until authoritative IDs
  are supplied; do not describe them as a verified license-level league table.
- January 2026 has unusually low Listing-source coverage. The calendar flags
  this month. Do not fill the gap from Sold listings, interpolate a count or
  interpret a low source count as a confirmed market collapse. Source-owner
  confirmation or a replacement complete export is needed.
- Latest available data is determined from source event dates, not the current
  calendar date. File presence is not independent evidence of complete market
  coverage. Preserve source coverage notes in dashboard captions/tooltips.
- ClosePrice values must be positive and finite for volume. Unit counts can
  include a sale with unknown price; use ValidVolumeUnits in QA ranking tables
  to see the denominator difference.

## Final checks in Tableau

Follow-up investigation: `reports/weeks_8_10/investigation/findings.md` contains
the verified lineage, identity evidence and publication decisions. Neither issue
is cleared for unqualified publication. Use
`csv/tableau/residential_events_investigated.csv` for a guarded version of the
same event population; the baseline source is preserved.

- `NewListingsForPublication` is null for every event in January 2026, including
  sale events. Use `SUM([NewListingsForPublication])` and show the coverage note
  as unavailable. Never convert this null to zero with ZN/IFNULL. Reported source
  units remain in NewListingsUnits for audit.
- `AgentIdentityReviewFlag` exposes shared-name/contact and split-identity
  evidence. `ConservativeAgentRankingEligible`, `ConservativeAgentSalesUnits`
  and `ConservativeAgentSalesVolume` provide a review-exclusion sensitivity
  view. They intentionally omit unresolved people, so they are not a corrected,
  complete league table. Confirm official scoped IDs before publication.
- The baseline fields, closed-sale units, office-label rankings and market
  metrics are unchanged. Use guarded_monthly_controls.csv and the two
  conservative_top100_agent_*.csv reference tables for the new fields.
- After refreshing prepared sources, rerun
  `.venv/Scripts/python.exe python/investigate_tableau_sources.py` to refresh the
  guarded export and evidence. Recheck source scope and coverage notes before
  accepting a newly recovered January file.

Compare unfiltered monthly units and market metrics to monthly_controls.csv.
Spot-check a city + subtype + month selection against row-level exports. Confirm
Top 100 recalculates within those selections. Check ZIP unknown-location counts,
ratio percentage formatting, and nulls versus zero. Keep outlier and coverage
notes visible. Save the two packaged workbooks with their extracts/data included
as market_analysis.twbx and competitive_analysis.twbx after the workbook build.
