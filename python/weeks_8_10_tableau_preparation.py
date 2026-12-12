"""Prepare Residential event data for both Weeks 8–10 Tableau workbooks.

One canonical record per (EventType, ListingKey). Conflicting repeated-key
records remain reviewable but are excluded from default measures. Never join
Sold to Listings row by row: union their different event types instead.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from weeks_7_outlier_detection import fingerprint

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "csv"
OUT = CSV / "tableau"
REPORT = ROOT / "reports/weeks_8_10"
SOLD = CSV / "CRMLSSold_Residential_202401_202608_Week7_Flagged.csv"
RAW_SOLD = CSV / "CRMLSSold_Combined_Residential_202401_202608_With_MortgageRates.csv"
LISTED = CSV / "CRMLSListing_Combined_Residential_202401_202608_With_MortgageRates.csv"
PEOPLE = ["ListAgentEmail", "ListAgentFullName", "ListAgentFirstName", "ListAgentLastName"]
DIMENSIONS = ["City", "CountyOrParish", "PostalCode", "PropertySubType", "PropertyType", "StateOrProvince"]
KEYS = ["SourceRecordNumber", "ListingKey", "SourceFile", "SourceMonth"]


def text(values):
    values = values.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return values.mask(values.str.lower().isin(["", "null", "none", "n/a", "na", "nan", "<na>", "-"]))


def postal_codes(values):
    """Keep a supplied five-digit prefix; do not guess short/malformed codes."""
    return text(values).str.extract(r"^(\d{5})(?:-\d{1,4})?$", expand=False)


def digest(values, prefix):
    return values.map(lambda value: prefix + hashlib.sha256(value.encode()).hexdigest()[:24] if pd.notna(value) else pd.NA).astype("string")


def add_dimensions(data):
    result = data.copy()
    for field in DIMENSIONS + ["ListOfficeName"] + PEOPLE:
        result[field] = text(result[field])
    result["PostalCodeRaw"] = result.PostalCode
    result["PostalCode"] = postal_codes(result.PostalCode)
    result["PostalCodeInvalidFlag"] = result.PostalCodeRaw.notna() & result.PostalCode.isna()
    for field in ["City", "CountyOrParish", "PropertySubType", "ListOfficeName"]:
        result[field] = result[field].str.upper()
    result["StateOrProvince"] = result.StateOrProvince.str.upper().replace({"CALIFORNIA": "CA"})
    us_states = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR GU VI AS MP".split())
    result["Country"] = pd.Series("United States", index=result.index, dtype="string").where(result.StateOrProvince.isin(us_states))
    result["NonCaliforniaStateFlag"] = result.StateOrProvince.notna() & result.StateOrProvince.ne("CA")
    full_name = result.ListAgentFullName.fillna(text(result.ListAgentFirstName.fillna("") + " " + result.ListAgentLastName.fillna("")))
    result["ListAgentName"] = full_name.str.upper()
    email = result.ListAgentEmail.str.lower()
    email = email.where(email.str.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", na=False))
    fallback = result.ListAgentName + "|" + result.ListOfficeName
    result["AgentIdentityBasis"] = np.select([email.notna().to_numpy(), fallback.notna().to_numpy()],
        ["email surrogate", "name + office surrogate"], default="unavailable")
    result["ListAgentID"] = digest(("email:" + email).fillna("name-office:" + fallback), "agent_")
    result["ListOfficeID"] = digest(result.ListOfficeName, "office_")
    result["ZipMapEligible"] = result.PostalCode.notna() & result.Country.notna()
    result["MissingCityFlag"] = result.City.isna()
    result["MissingSubtypeFlag"] = result.PropertySubType.isna()
    # Email is only a local identity input, never a dashboard/contact field.
    return result.drop(columns=PEOPLE)


def canonical_events(data, event_type, date_field):
    data = data.copy()
    if data.ListingKey.isna().any():
        raise ValueError("Missing ListingKey: resolve identity before event export")
    data["EventDate"] = pd.to_datetime(data[date_field], format="mixed", errors="coerce", utc=True).dt.tz_localize(None).dt.normalize()
    data["EventType"] = event_type
    fields = ["EventDate", "City", "CountyOrParish", "PostalCode", "PropertySubType", "ListAgentID", "ListOfficeID"]
    measures = ["ClosePrice", "OriginalListPrice", "LivingArea", "DaysOnMarket"] if event_type == "Closed Sale" else ["ListPrice"]
    fields += [field for field in measures if field in data]
    groups = data.groupby("ListingKey", dropna=False)
    conflict = groups[fields].nunique(dropna=False).gt(1).any(axis=1)
    data["RepeatedKeyFlag"] = groups.ListingKey.transform("size").gt(1)
    data["IdentityConflictFlag"] = data.ListingKey.map(conflict).astype(bool)
    review = data.loc[data.RepeatedKeyFlag].copy()
    # Latest observed source version is retained for inspection, not assumed to
    # resolve conflicting versions. All conflicts get zero default event units.
    data = data.sort_values(["SourceMonth", "SourceRecordNumber"], kind="stable").drop_duplicates("ListingKey", keep="last")
    data["EventID"] = digest(data.ListingKey, "sale_" if event_type == "Closed Sale" else "listing_")
    data["EventMonth"] = data.EventDate.dt.to_period("M").dt.to_timestamp()
    data["YrMo"] = data.EventDate.dt.strftime("%Y-%m").astype("string")
    data["Year"] = data.EventDate.dt.year.astype("Int64")
    data["Month"] = data.EventDate.dt.month.astype("Int64")
    return data.reset_index(drop=True), review


def load_sold():
    schema = json.loads((ROOT / "reports/week_7/schema.json").read_text())
    extra = ["ClosePrice", "OriginalListPrice", "LivingArea", "DaysOnMarket", "PriceRatio", "PricePerSqFt", "CloseDate", "ListingContractDate", "ListingToContractDays", "ContractToCloseDays", "ListPrice", "ListOfficeName", "Latitude", "Longitude", "SchoolDistrictMatchStatus", "UnifiedSchoolDistrict", "ElementarySchoolDistrict", "HighSchoolDistrict"]
    flags = [f"week7_{field}_{kind}_flag" for field in ["ClosePrice", "LivingArea", "DaysOnMarket", "PricePerSqFt", "PriceRatio"] for kind in ["missing", "invalid", "iqr_outlier"]]
    columns = KEYS + DIMENSIONS + extra + flags
    data = pd.read_csv(SOLD, usecols=columns, dtype={key: value for key, value in schema["dtype"].items() if key in columns})
    people = pd.read_csv(RAW_SOLD, usecols=KEYS[1:] + PEOPLE, dtype="string", keep_default_na=False)
    people.insert(0, "SourceRecordNumber", pd.Series(range(1, len(people) + 1), dtype="Int64"))
    for field in KEYS[1:] + PEOPLE:
        people[field] = text(people[field])
    if len(people) != len(data):
        raise ValueError("Sold source population changed")
    data = data.merge(people, on=KEYS, how="left", validate="one_to_one", indicator=True)
    if not data._merge.eq("both").all():
        raise ValueError("Agent restoration failed source identity checks")
    data = data.drop(columns="_merge")
    data["MarketAnalysisEligible"] = ~data[flags].any(axis=1)
    return data


def load_listed():
    columns = KEYS[1:] + DIMENSIONS + PEOPLE + ["ListingContractDate", "ListPrice", "ListOfficeName", "Latitude", "Longitude"]
    data = pd.read_csv(LISTED, usecols=columns, dtype="string", keep_default_na=False)
    data.insert(0, "SourceRecordNumber", pd.Series(range(1, len(data) + 1), dtype="Int64"))
    for field in data:
        if field != "SourceRecordNumber":
            data[field] = text(data[field])
    for field in ["ListPrice", "Latitude", "Longitude"]:
        values = pd.to_numeric(data[field], errors="coerce").astype("Float64")
        data[field] = values.where(np.isfinite(values))
    data["ListPriceInvalidFlag"] = data.ListPrice.notna() & data.ListPrice.le(0)
    data["ListPrice"] = data.ListPrice.where(data.ListPrice.gt(0))
    data["MarketAnalysisEligible"] = False
    return data


def add_measures(data, start, end):
    data = data.copy()
    in_range = data.EventDate.ge(start) & data.EventDate.lt(end + pd.offsets.MonthBegin(1))
    data["EventCountEligible"] = in_range & ~data.IdentityConflictFlag
    sale = data.EventType.eq("Closed Sale") & data.EventCountEligible
    new = data.EventType.eq("New Listing") & data.EventCountEligible
    data["ClosedSalesUnits"] = sale.astype(int)
    data["NewListingsUnits"] = new.astype(int)
    price = pd.to_numeric(data.ClosePrice, errors="coerce")
    price_valid = price.gt(0) & np.isfinite(price)
    data["SalesVolume"] = price.where(sale & price_valid)
    data["MarketAnalysisEligible"] = data.MarketAnalysisEligible & sale
    for source, target in [("ClosePrice", "MarketClosePrice"), ("DaysOnMarket", "MarketDaysOnMarket"), ("PriceRatio", "MarketCloseToOriginalListRatio"), ("PricePerSqFt", "MarketPricePerSqFt")]:
        data[target] = data[source].where(data.MarketAnalysisEligible)
    data["AgentRankingEligible"] = sale & data.ListAgentID.notna()
    data["OfficeRankingEligible"] = sale & data.ListOfficeID.notna()
    data["Latitude"] = data.Latitude.where(data.Latitude.between(32.5, 42.1) & data.Longitude.between(-124.5, -114))
    data["Longitude"] = data.Longitude.where(data.Latitude.notna())
    data["AgentSalesUnits"] = data.AgentRankingEligible.astype(int)
    data["OfficeSalesUnits"] = data.OfficeRankingEligible.astype(int)
    data["AgentSalesVolume"] = data.SalesVolume.where(data.AgentRankingEligible)
    data["OfficeSalesVolume"] = data.SalesVolume.where(data.OfficeRankingEligible)
    return data


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    print("Loading Sold records and restoring listing-side identities...", flush=True)
    sold, listed = load_sold(), load_listed()
    if not sold.PropertyType.eq("Residential").all() or not listed.PropertyType.eq("Residential").all():
        raise ValueError("Non-Residential input")
    counts = {"sold_source_rows": len(sold), "listing_source_rows": len(listed)}
    print("Normalizing dimensions and checking repeated listing identities...", flush=True)
    sold, sold_review = canonical_events(add_dimensions(sold), "Closed Sale", "CloseDate")
    listed, listed_review = canonical_events(add_dimensions(listed), "New Listing", "ListingContractDate")
    pd.concat([sold_review, listed_review], ignore_index=True).to_csv(REPORT / "repeated_key_review.csv", index=False)
    start = pd.Timestamp("2024-01-01")
    end = min(sold.EventDate.max(), listed.EventDate.max()).to_period("M").to_timestamp()
    data = add_measures(pd.concat([sold, listed], ignore_index=True), start, end)
    names = data.dropna(subset=["ListAgentID", "ListAgentName"]).groupby(["ListAgentID", "ListAgentName"]).size().rename("Records").reset_index()
    aliases = names.groupby("ListAgentID").ListAgentName.nunique()
    names.loc[names.ListAgentID.isin(aliases[aliases.gt(1)].index)].to_csv(REPORT / "agent_alias_review.csv", index=False)
    names = names.sort_values(["Records", "ListAgentName"], ascending=[False, True]).drop_duplicates("ListAgentID")
    data["ListAgentName"] = data.ListAgentID.map(names.set_index("ListAgentID").ListAgentName)
    data["ListAgentLabel"] = data.ListAgentName.fillna("UNKNOWN AGENT") + " [" + data.ListAgentID.str[-8:].fillna("unknown") + "]"
    # No email columns or house-level addresses are included in dashboard data.
    assert data.EventID.is_unique and not data.columns.str.contains("Email").any()
    assert data.loc[data.EventType.eq("New Listing"), "ClosedSalesUnits"].eq(0).all()
    assert data.loc[data.EventType.eq("Closed Sale"), "NewListingsUnits"].eq(0).all()
    ratio_fences = pd.read_csv(ROOT / "reports/week_7/iqr_thresholds.csv").set_index("field").loc["PriceRatio"]
    assert data.MarketCloseToOriginalListRatio.dropna().between(ratio_fences.lower_fence, ratio_fences.upper_fence).all()
    # Monthly QA is a reference, not a substitute for row-level Tableau data.
    monthly = data.groupby("EventMonth").agg(ClosedSales=("ClosedSalesUnits", "sum"), NewListings=("NewListingsUnits", "sum"), MedianClosePrice=("MarketClosePrice", "median"), AverageDOM=("MarketDaysOnMarket", "mean"), AverageCloseToOriginalListRatio=("MarketCloseToOriginalListRatio", "mean"), MarketSampleSize=("MarketClosePrice", "count"))
    monthly = monthly.reindex(pd.date_range(start, end, freq="MS"))
    monthly.index.name = "MonthStart"
    monthly.to_csv(REPORT / "monthly_controls.csv")
    calendar = pd.DataFrame({"MonthStart": monthly.index})
    calendar["YrMo"] = calendar.MonthStart.dt.strftime("%Y-%m")
    calendar["CoverageReviewFlag"] = calendar.YrMo.eq("2026-01")
    calendar["CoverageNote"] = np.where(calendar.CoverageReviewFlag, "Listing source unusually small: upstream completeness unconfirmed", "Source file present; completeness not independently certified")
    calendar.to_csv(OUT / "calendar.csv", index=False, date_format="%Y-%m-%d")
    for who in ["Agent", "Office"]:
        name = "ListAgentLabel" if who == "Agent" else "ListOfficeName"
        rank = data.loc[data[f"{who}RankingEligible"]].groupby([f"List{who}ID", name], dropna=False).agg(Units=(f"{who}SalesUnits", "sum"), SalesVolume=(f"{who}SalesVolume", lambda v: v.sum(min_count=1)), ValidVolumeUnits=(f"{who}SalesVolume", "count")).reset_index()
        for measure in ["SalesVolume", "Units"]:
            rank.sort_values([measure, f"List{who}ID"], ascending=[False, True]).head(100).to_csv(REPORT / f"top100_{who.lower()}_{measure.lower()}.csv", index=False)
    summary = {**counts, "sold_canonical_rows": len(sold), "listing_canonical_rows": len(listed),
        "source_duplicates_collapsed": counts["sold_source_rows"] + counts["listing_source_rows"] - len(data),
        "conflicting_sold_keys": int(sold.IdentityConflictFlag.sum()), "conflicting_listing_keys": int(listed.IdentityConflictFlag.sum()),
        "closed_sales_units": int(data.ClosedSalesUnits.sum()), "new_listings_units": int(data.NewListingsUnits.sum()),
        "central_market_sales": int(data.MarketAnalysisEligible.sum()), "agent_units_unattributed": int((data.ClosedSalesUnits - data.AgentSalesUnits).sum()),
        "postal_missing_or_invalid_events": int(data.PostalCode.isna().sum()), "missing_city_events": int(data.City.isna().sum()),
        "missing_subtype_events": int(data.PropertySubType.isna().sum()), "agent_name_office_surrogates": int(data.AgentIdentityBasis.eq("name + office surrogate").sum()),
        "agent_ids_with_multiple_names": int(aliases.gt(1).sum()),
        "non_california_events": int(data.NonCaliforniaStateFlag.sum()),
        "start_month": str(start.date()), "latest_month": str(end.date()), "event_rows": len(data),
        "market_ratio_mean": float(data.MarketCloseToOriginalListRatio.mean()),
        "input_sha256": {p.name: fingerprint(p) for p in [SOLD, RAW_SOLD, LISTED]}}
    print("Saving Tableau event CSV...", flush=True)
    path = OUT / "residential_events.csv"
    data.to_csv(path, index=False, date_format="%Y-%m-%d")
    summary["events_sha256"] = fingerprint(path)
    (REPORT / "readiness_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    write_readiness_report(summary)
    dates = [c for c in data if pd.api.types.is_datetime64_any_dtype(data[c])]
    dtype = {c: str(data[c].dtype) for c in data if c not in dates}
    # Sparse union columns can be object dtype; declare semantic import types.
    for c in dtype:
        if dtype[c] == "object":
            dtype[c] = "string"
    (REPORT / "schema.json").write_text(json.dumps({"parse_dates": dates, "dtype": dtype}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return summary


def write_readiness_report(summary):
    lines = ["# Tableau data readiness", "",
        f"Reporting window: {summary['start_month'][:7]} through {summary['latest_month'][:7]} (32 source months).", "",
        "Prepared for dashboard construction, with publication limitations below. No Tableau workbooks have been built in this data-preparation step.", "",
        "| Control | Records |", "|---|---:|"]
    controls = {"Sold source": "sold_source_rows", "Listing source": "listing_source_rows",
        "Canonical event rows": "event_rows", "Unambiguous closed-sale units": "closed_sales_units",
        "Unambiguous new-listing units": "new_listings_units", "Central-market sale sample": "central_market_sales",
        "Conflicting Sold keys excluded from default measures": "conflicting_sold_keys",
        "Conflicting Listing keys excluded from default measures": "conflicting_listing_keys"}
    lines += [f"| {label} | {summary[key]:,} |" for label, key in controls.items()]
    lines += ["", f"Guarded average close-to-original-list ratio: {summary['market_ratio_mean']:.4%}.", "",
        "## Decisions", "",
        "- One event source supports shared date/geography/subtype filters. Sale events use CloseDate; new-listing events use ListingContractDate from the separate Listing feed.",
        "- All five IQR flags guard Market* averages. Units and ranking volume retain legitimate extreme-value sales. Conflicting repeated-key versions are quarantined from default measures, with all versions preserved in repeated_key_review.csv.",
        "- ZIP codes are text. Missing geography/subtypes remain null; map eligibility does not remove those records from overall totals.", "",
        "## Publication limitations", "",
        "- January 2026 Listing source has 1,721 rows. A cross-check found 14,181 January-listing Sold keys absent from the entire Listing source. The feed's completeness/scope needs source confirmation and likely a replacement monthly export. Do not publish an unqualified January 2026 new-listings trend.",
        f"- Official agent/office IDs are absent. Rankings use surrogates. {summary['agent_ids_with_multiple_names']:,} agent surrogates have multiple observed names; review agent_alias_review.csv for shared-email identities or spelling variants. They have not been silently resolved.",
        f"- {summary['agent_units_unattributed']:,} otherwise-countable sales lack an agent surrogate. {summary['postal_missing_or_invalid_events']:,} events lack a usable five-digit ZIP. {summary['missing_city_events']:,} lack a city and {summary['missing_subtype_events']:,} lack a subtype.",
        f"- {summary['non_california_events']:,} events have a non-CA state label. Apply a consistent CA filter if the workbook is intended to cover California only.",
        "- Source file presence and a latest month do not certify full MLS-market coverage. Current source history ends August 2026; there are no September–November observations to invent.", "",
        "Use docs/tableau_dashboard_data_guide.md for field definitions, all required dashboard mappings, context-filtered Top 100 rankings and final Tableau checks. Monthly and Top 100 CSVs are reference controls; use the full row-level event source for interactive filtering."]
    if (REPORT / "investigation/findings.md").exists():
        lines += ["", "Follow-up: [investigation findings](investigation/findings.md) documents the verified raw-file gap, identity evidence, guarded export and publication decisions. Neither source issue is cleared for unqualified publication."]
    (REPORT / "data_readiness.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run()
