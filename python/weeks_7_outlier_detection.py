"""Week 7: preserve all Sold records, flag extremes, export an IQR analysis subset.

Run with the project .venv. Global 1.5 x IQR fences are fitted once on valid
observed values from Week 6, not recalculated after each field is filtered.
Missing required measurements are excluded only from the filtered subset.
PPSF and price ratio receive review flags but do not independently remove rows.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / "csv/CRMLSSold_Residential_202401_202608_Week6_MarketMetrics.csv"
REPORT_DIR = ROOT / "reports/week_7"
FULL = ROOT / "csv/CRMLSSold_Residential_202401_202608_Week7_Flagged.csv"
FILTERED = ROOT / "csv/CRMLSSold_Residential_202401_202608_Week7_Filtered.csv"
REQUIRED = ["ClosePrice", "LivingArea", "DaysOnMarket"]
REVIEW = ["PricePerSqFt", "PriceRatio"]
FIELDS = REQUIRED + REVIEW


def fingerprint(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def business_invalid(values, field):
    """Unknown is distinct from invalid; zero DOM is a valid same-day sale."""
    nonfinite = values.notna() & ~np.isfinite(values)
    nonpositive = values.lt(0) if field == "DaysOnMarket" else values.le(0)
    return (nonfinite | nonpositive).fillna(False)


def make_flags(data):
    """Return a separate flag table and fixed thresholds without altering inputs."""
    flags = pd.DataFrame(index=data.index)
    thresholds = []
    for field in FIELDS:
        values = data[field]
        invalid = business_invalid(values, field)
        observed = values[values.notna() & ~invalid]
        q = observed.quantile([0.01, 0.25, 0.5, 0.75, 0.99])
        p01, q1, median, q3, p99 = q.tolist()
        iqr = q3 - q1
        active = bool(len(observed) and np.isfinite(iqr) and iqr > 0)
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        # A zero-IQR field has no usable scale: flag no statistical outliers.
        low = values.lt(lower) & ~invalid if active else pd.Series(False, index=data.index)
        high = values.gt(upper) & ~invalid if active else pd.Series(False, index=data.index)
        flags[f"week7_{field}_missing_flag"] = values.isna()
        flags[f"week7_{field}_invalid_flag"] = invalid
        flags[f"week7_{field}_iqr_low_flag"] = low.fillna(False)
        flags[f"week7_{field}_iqr_high_flag"] = high.fillna(False)
        flags[f"week7_{field}_iqr_outlier_flag"] = (low | high).fillna(False)
        flags[f"week7_{field}_percentile_extreme_flag"] = ((values.lt(p01) | values.gt(p99)) & ~invalid).fillna(False)
        thresholds.append({"field": field, "used_for_filter": field in REQUIRED,
            "valid_count": len(observed), "p01": p01, "q1": q1, "median": median,
            "q3": q3, "p99": p99, "iqr": iqr, "lower_fence": lower,
            "upper_fence": upper, "iqr_active": active,
            "missing_count": int(values.isna().sum()), "invalid_count": int(invalid.sum()),
            "iqr_low_count": int(flags[f"week7_{field}_iqr_low_flag"].sum()),
            "iqr_high_count": int(flags[f"week7_{field}_iqr_high_flag"].sum()),
            "percentile_extreme_count": int(flags[f"week7_{field}_percentile_extreme_flag"].sum())})
    for kind in ["missing", "invalid", "iqr_outlier"]:
        flags[f"week7_any_{kind}_flag"] = flags[[f"week7_{f}_{kind}_flag" for f in REQUIRED]].any(axis=1)
    missing = flags.week7_any_missing_flag
    invalid = flags.week7_any_invalid_flag
    outlier = flags.week7_any_iqr_outlier_flag
    # Mutually exclusive reasons reconcile exactly; field flags retain overlaps.
    flags["week7_filter_reason"] = np.select([v.to_numpy(dtype=bool) for v in [invalid, missing, outlier]],
        ["invalid_required_value", "missing_required_value", "iqr_outlier"], default="retained")
    flags["week7_analysis_eligible_flag"] = ~(missing | invalid | outlier)
    return flags, pd.DataFrame(thresholds)


def compare_metrics(data, keep):
    rows = []
    for field in FIELDS + ["ListingToContractDays", "ContractToCloseDays"]:
        before, after = data[field], data.loc[keep, field]
        valid_before = before[before.notna() & ~business_invalid(before, "DaysOnMarket" if field.endswith("Days") else field)]
        # Durations, like DOM, allow zero. Existing Week 6 invalid dates stay null.
        valid_after = after[after.notna() & ~business_invalid(after, "DaysOnMarket" if field.endswith("Days") else field)]
        median_before, median_after = valid_before.median(), valid_after.median()
        rows.append({"field": field, "valid_before": len(valid_before), "valid_after": len(valid_after),
            "median_before": median_before, "median_after": median_after,
            "median_change": median_after - median_before,
            "mean_before": valid_before.mean(), "mean_after": valid_after.mean()})
    return pd.DataFrame(rows)


def write_report(summary, comparison, thresholds):
    lines = ["# Week 7 — Outlier detection and data quality", "",
        f"Input: {summary['rows_before']:,} Sold records from the final Week 6 dataset.",
        f"Full flagged output: {summary['rows_full']:,} records; filtered analysis output: {summary['rows_filtered']:,} records.",
        f"Excluded from the subset: {summary['rows_excluded']:,} ({summary['excluded_pct']:.2f}%). No input rows were deleted from the full output.", "",
        "## Decisions", "",
        "- Business rules: ClosePrice and LivingArea must be finite and > 0; DaysOnMarket must be finite and >= 0. Same-day sales remain valid.",
        "- Fit global Q1/Q3 on each field's business-valid, nonmissing values using pandas linear quantiles. Flag strictly outside Q1 - 1.5*IQR and Q3 + 1.5*IQR; fence equality is retained.",
        "- Use fixed fences once for ClosePrice, LivingArea and DaysOnMarket. The filtered subset requires all three values and excludes the union of their invalid/outlier flags. It is a complete-case subset for these three fields, not for every column.",
        "- Missing values are not statistical outliers and are never imputed here. Earlier invalid measurements masked during cleaning remain null; their original cleaning flags are preserved.",
        "- P1/P99 flags provide sensitivity context and do not independently exclude records. When IQR is zero or unavailable, statistical filtering for that field is inactive.",
        "- A negative lower IQR fence can leave unusually low positive prices or areas inside the statistical range. Use the lower-percentile review flags to investigate those records; a low price alone does not prove an error.",
        "- PricePerSqFt and PriceRatio receive review-only IQR/percentile flags. CloseToOriginalListRatio has the same formula as PriceRatio, so it is not independently flagged a second time.",
        "- Luxury estates, large homes and long marketing periods can be legitimate. The filtered file describes a central market subset; use the full file for luxury/tail studies. Global fences do not account for county or property-subtype differences.",
        "- Medians are generally more resistant to extremes than means. Compare both; a changed median does not establish that the filtered estimate is more accurate.", "",
        "## Mutually exclusive exclusion reasons", ""]
    lines += [f"- {key}: {value:,}" for key, value in summary["filter_reasons"].items()]
    lines += ["", "## Median comparison", "", "| Field | Valid before | Valid after | Median before | Median after |", "|---|---:|---:|---:|---:|"]
    for row in comparison.itertuples():
        lines.append(f"| {row.field} | {row.valid_before:,} | {row.valid_after:,} | {row.median_before:,.4f} | {row.median_after:,.4f} |")
    lines += ["", "Medians and means exclude missing/nonfinite/business-invalid values in that metric. Before values use all input rows; after values use only retained rows. See median_comparison.csv for full precision and means.",
        "", "## Fixed IQR fences and percentiles", "", "| Field | P1 | Lower fence | Upper fence | P99 | Filter role |", "|---|---:|---:|---:|---:|---|"]
    for row in thresholds.itertuples():
        lines.append(f"| {row.field} | {row.p01:,.4f} | {row.lower_fence:,.4f} | {row.upper_fence:,.4f} | {row.p99:,.4f} | {'filter' if row.used_for_filter else 'review only'} |")
    lines += ["", "county_retention.csv and subtype_retention.csv show changes in segment representation. Threshold counts overlap and must not be added to estimate excluded rows.",
        "", "The geographic/school flags and every Week 6 value remain unchanged. This Week 7 subset is not a guarantee that all remaining geographic/date issues have been resolved."]
    (REPORT_DIR / "week_7_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run():
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    schema = json.loads((ROOT / "reports/week_6/schema.json").read_text())
    data = pd.read_csv(INPUT, dtype=schema["dtype"], parse_dates=schema["parse_dates"])
    flags, thresholds = make_flags(data)
    assert not set(flags.columns).intersection(data.columns)
    result = pd.concat([data, flags], axis=1)
    keep = flags.week7_analysis_eligible_flag
    comparison = compare_metrics(data, keep)
    summary = {"rows_before": len(data), "rows_full": len(result), "rows_filtered": int(keep.sum()),
        "rows_excluded": int((~keep).sum()), "excluded_pct": float((~keep).mean() * 100),
        "filter_reasons": flags.week7_filter_reason.value_counts().to_dict(),
        "input_sha256": fingerprint(INPUT), "iqr_multiplier": 1.5, "filter_fields": REQUIRED,
        "review_only_fields": REVIEW, "percentile_review": [1, 99]}
    for field in ["CountyOrParish", "PropertySubType"]:
        retention = data[[field]].assign(Retained=keep).groupby(field, dropna=False).Retained.agg(["size", "sum"])
        retention.columns = ["RowsBefore", "RowsAfter"]
        retention["RetentionPct"] = 100 * retention.RowsAfter / retention.RowsBefore
        name = "county" if field == "CountyOrParish" else "subtype"
        retention.sort_values("RowsBefore", ascending=False).to_csv(REPORT_DIR / f"{name}_retention.csv")
    thresholds.to_csv(REPORT_DIR / "iqr_thresholds.csv", index=False)
    comparison.to_csv(REPORT_DIR / "median_comparison.csv", index=False)
    result.loc[~keep, ["SourceRecordNumber"] + FIELDS + ["week7_filter_reason"]].head(20).to_csv(REPORT_DIR / "flagged_sample.csv", index=False)
    for field in flags.columns:
        schema["dtype"][field] = "string" if field == "week7_filter_reason" else "boolean"
    (REPORT_DIR / "schema.json").write_text(json.dumps(schema, indent=2) + "\n")
    print("Saving full flagged CSV...", flush=True)
    result.to_csv(FULL, index=False)
    print("Saving filtered CSV...", flush=True)
    result.loc[keep].to_csv(FILTERED, index=False)
    summary["full_sha256"] = fingerprint(FULL)
    summary["filtered_sha256"] = fingerprint(FILTERED)
    (REPORT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    write_report(summary, comparison, thresholds)
    print(f"Before/full: {len(data):,}; filtered: {keep.sum():,}; excluded: {(~keep).sum():,}")
    print(comparison[["field", "median_before", "median_after"]].to_string(index=False))
    return summary


if __name__ == "__main__":
    run()
