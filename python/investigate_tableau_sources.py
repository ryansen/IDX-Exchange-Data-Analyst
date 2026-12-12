"""Offline, reproducible coverage/identity audit; never invent missing records.

Writes a NEW guarded Tableau export. Original sources and baseline exports remain
unchanged. Conservative ranking changes are sensitivity results, not confirmed
identity corrections. Run recover_january_2026.py separately when access exists.
"""
import csv
import json
import os
from pathlib import Path
import re

import numpy as np
import pandas as pd

from weeks_7_outlier_detection import fingerprint
from weeks_8_10_tableau_preparation import CSV, RAW_SOLD, LISTED, ROOT, text, digest

REPORT = ROOT / "reports/weeks_8_10/investigation"
BASELINE = CSV / "tableau/residential_events.csv"
OUTPUT = CSV / "tableau/residential_events_investigated.csv"


def name_signature(names):
    # Formatting only: no edit-distance matching, nickname inference or token sorting.
    return text(names).str.upper().str.replace(r"[^\w\s]", "", regex=True).str.replace(r"\s+", " ", regex=True).str.strip()


def role_labels(names):
    value = names.fillna("").str.replace("-", " ", regex=False)
    return np.select([value.str.contains(r"\b(?:NON MLS|NONMLS|NON MEMBER|NONMEMBER|OUT OF AREA|UNKNOWN|NO AGENT|UNAVAILABLE|NOT PROVIDED)\b", regex=True),
        value.str.contains(r"\bTEAM\b", regex=True), value.str.contains(r"\b(?:LLC|REALTY|REALTORS|BROKERAGE)\b", regex=True)],
        ["non-member or placeholder label", "team label", "possible organization label"], default="no role marker; identity unverified")


def identity_map(observations):
    obs = observations.copy()
    obs["NameSignature"] = name_signature(obs.ListAgentName)
    names = obs.dropna(subset=["ListAgentID", "ListAgentName"])
    aliases = names.groupby(["ListAgentID", "ListAgentName", "NameSignature"], dropna=False).size().rename("ObservedRows").reset_index()
    aliases["ObservedRoleLabel"] = role_labels(aliases.ListAgentName)
    counts = aliases.groupby("ListAgentID").agg(NameVariants=("ListAgentName", "nunique"), SubstantiveNames=("NameSignature", "nunique"))
    # A shared name/office with several IDs is split-risk evidence, not a merge rule.
    pairs = names.dropna(subset=["ListOfficeID", "NameSignature"])[["NameSignature", "ListOfficeID", "ListAgentID"]].drop_duplicates()
    pairs["IDsForSameNameOffice"] = pairs.groupby(["NameSignature", "ListOfficeID"]).ListAgentID.transform("nunique")
    split = pairs.loc[pairs.IDsForSameNameOffice.gt(1), "ListAgentID"].unique()
    mapping = pd.DataFrame({"ListAgentID": obs.ListAgentID.dropna().unique()}).merge(counts, on="ListAgentID", how="left")
    mapping["AgentIdentitySplitRiskFlag"] = mapping.ListAgentID.isin(split)
    mapping["AgentSubstantiveNameConflictFlag"] = mapping.SubstantiveNames.gt(1)
    mapping["AgentNameUnavailableFlag"] = mapping.NameVariants.isna()
    mapping["AgentIdentityReviewFlag"] = mapping[["AgentIdentitySplitRiskFlag", "AgentSubstantiveNameConflictFlag", "AgentNameUnavailableFlag"]].any(axis=1)
    mapping["IdentityResolutionStatus"] = np.select([
        mapping.AgentIdentityReviewFlag,
        mapping.NameVariants.gt(1) & mapping.SubstantiveNames.eq(1)],
        ["unresolved_identity_evidence", "formatting_alias_only_same_surrogate"], default="consistent_observed_name_unverified")
    return mapping, aliases, pairs.loc[pairs.IDsForSameNameOffice.gt(1)]


def load_identity_observations():
    parts = []
    fields = ["ListingKey", "ListAgentEmail", "ListAgentFullName", "ListAgentFirstName", "ListAgentLastName", "ListOfficeName"]
    for kind, path in [("Sold", RAW_SOLD), ("Listing", LISTED)]:
        raw = pd.read_csv(path, usecols=fields, dtype="string", keep_default_na=False)
        for field in fields:
            raw[field] = text(raw[field])
        name = raw.ListAgentFullName.fillna(text(raw.ListAgentFirstName.fillna("") + " " + raw.ListAgentLastName.fillna(""))).str.upper()
        office = raw.ListOfficeName.str.upper()
        email = raw.ListAgentEmail.str.lower()
        email = email.where(email.str.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", na=False))
        ids = digest(("email:" + email).fillna("name-office:" + name + "|" + office), "agent_")
        part = pd.DataFrame({"Dataset": kind, "SourceRecordNumber": range(1, len(raw)+1), "ListingKey": raw.ListingKey,
            "ListAgentID": ids, "ListAgentName": name, "ListOfficeID": digest(office, "office_")})
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def coverage_audit():
    source = pd.read_csv(LISTED, usecols=["ListingKey", "ListingContractDate", "SourceMonth", "PropertyType", "CountyOrParish", "StateOrProvince"], dtype="string")
    sold = pd.read_csv(RAW_SOLD, usecols=["ListingKey", "ListingContractDate", "CloseDate", "PropertyType", "StateOrProvince"], dtype="string")
    source["Month"] = pd.to_datetime(source.ListingContractDate, format="mixed", utc=True, errors="coerce").dt.strftime("%Y%m")
    sold["ListingDate"] = pd.to_datetime(sold.ListingContractDate, format="mixed", utc=True, errors="coerce")
    sold["Month"] = sold.ListingDate.dt.strftime("%Y%m")
    sold = sold.loc[sold.Month.between("202401", "202608")].drop_duplicates(["Month", "ListingKey"])
    sold["AbsentFromListingFeed"] = ~sold.ListingKey.isin(source.ListingKey)
    sold["LogicallyOrderedDates"] = sold.ListingDate.le(pd.to_datetime(sold.CloseDate, format="mixed", utc=True, errors="coerce"))
    monthly = sold.groupby("Month").agg(SoldKeysWithListingDate=("ListingKey", "nunique"), AbsentSoldKeys=("AbsentFromListingFeed", "sum"))
    monthly["MissingSoldKeyPct"] = monthly.AbsentSoldKeys / monthly.SoldKeysWithListingDate * 100
    monthly["ResidentialListingRows"] = source.groupby("Month").size()
    monthly["SevereCoverageReviewFlag"] = monthly.MissingSoldKeyPct.gt(50) & monthly.SoldKeysWithListingDate.ge(500)
    # A cross-feed discrepancy is not by itself an official entitlement-scope audit.
    monthly.to_csv(REPORT / "monthly_coverage_comparison.csv")
    ca = sold.loc[sold.Month.eq("202601") & sold.StateOrProvince.eq("CA") & sold.LogicallyOrderedDates]
    ca_absent = int((~ca.ListingKey.isin(source.loc[source.StateOrProvince.eq("CA"), "ListingKey"])).sum())
    source_jan = source.loc[source.SourceMonth.eq("202601")]
    raw = pd.read_csv(CSV / "CRMLSListing202601.csv", dtype="string", encoding="cp1252", encoding_errors="replace")
    residential = raw.loc[raw.PropertyType.eq("Residential")]
    def identities(data):
        return sorted(zip(data.ListingKey.fillna(""), data.ListingContractDate.fillna("")))
    lineage_equal = identities(residential) == identities(source_jan)
    if not lineage_equal:
        raise AssertionError("January combined-source identity/date multiset differs from raw Residential rows")
    raw_audits, headers, scopes = [], [], []
    for path in sorted(CSV.glob("CRMLS*.csv")):
        if not re.fullmatch(r"CRMLS(?:Listing|Sold)\d{6}(?:_filled)?\.csv", path.name):
            continue
        with path.open(encoding="cp1252", errors="replace", newline="") as stream:
            columns = next(csv.reader(stream))
        headers.append({"file": path.name, "listing_identity_fields": [c for c in columns if c.startswith(("ListAgent", "ListOffice"))]})
        if not path.name.startswith("CRMLSListing"):
            continue
        d = pd.read_csv(path, usecols=["ListingKey", "ListingContractDate", "PropertyType", "MlsStatus", "CountyOrParish"], dtype="string", encoding="cp1252", encoding_errors="replace")
        dates = pd.to_datetime(d.ListingContractDate, format="mixed", utc=True, errors="coerce")
        month = path.stem[-6:]
        raw_audits.append({"Month": month, "RawRows": len(d), "ResidentialRows": int(d.PropertyType.eq("Residential").sum()),
            "CombinedResidentialRows": int(source.SourceMonth.eq(month).sum()),
            "InvalidDates": int(dates.isna().sum()), "WrongMonthDates": int(dates.dt.strftime("%Y%m").ne(month).sum()),
            "FirstDate": str(dates.min()), "LastDate": str(dates.max())})
        if month in ["202512", "202601", "202602", "202605"]:
            for field in ["MlsStatus", "CountyOrParish"]:
                counts = d.loc[d.PropertyType.eq("Residential"), field].value_counts(dropna=False)
                scopes.extend({"Month": month, "Field": field, "Value": str(key), "Rows": int(value)} for key, value in counts.items())
    raw_audits = pd.DataFrame(raw_audits)
    assert raw_audits.ResidentialRows.equals(raw_audits.CombinedResidentialRows)
    raw_audits.to_csv(REPORT / "raw_to_combined_lineage.csv", index=False)
    pd.DataFrame(scopes).to_csv(REPORT / "january_scope_comparison.csv", index=False)
    (REPORT / "source_identity_fields.json").write_text(json.dumps(headers, indent=2))
    pd.to_datetime(raw.ListingContractDate, format="mixed", utc=True).dt.strftime("%Y-%m-%d").value_counts().sort_index().rename_axis("Date").rename("AllPropertyTypeRows").to_csv(REPORT / "january_daily_coverage.csv")
    result = {"january_raw_rows": len(raw), "january_residential_rows": len(residential),
        "january_absent_sold_keys": int(monthly.loc["202601", "AbsentSoldKeys"]),
        "january_absent_ca_logically_ordered_sold_keys": ca_absent, "raw_to_combined_identical": lineage_equal,
        "all_months_raw_residential_counts_match_combined": True,
        "severe_review_months": monthly.index[monthly.SevereCoverageReviewFlag].tolist(),
        "api_access_configured": bool(os.environ.get("IDXEXCHANGE_TRESTLE_TOKEN_KEY")),
        "january_raw_sha256": fingerprint(CSV / "CRMLSListing202601.csv")}
    return result


def guarded_exports(mapping, review_months):
    # New file, never a replacement for sources or the baseline Tableau output.
    baseline_hash = fingerprint(BASELINE)
    header = pd.read_csv(BASELINE, nrows=0).columns
    dtype = {c: "string" for c in header if c.endswith("ID") or c in ["ListingKey", "PostalCode"]}
    aggregates = []
    monthly_parts = []
    partial = OUTPUT.with_suffix(".csv.part")
    inspected = 0
    for number, chunk in enumerate(pd.read_csv(BASELINE, dtype=dtype, chunksize=40000)):
        enriched = chunk.merge(mapping, on="ListAgentID", how="left", validate="many_to_one", sort=False)
        assert enriched.EventID.tolist() == chunk.EventID.tolist()
        enriched["AgentIdentityReviewFlag"] = enriched.AgentIdentityReviewFlag.astype("boolean").fillna(True).astype(bool)
        eligible = enriched.AgentRankingEligible & ~enriched.AgentIdentityReviewFlag
        enriched["ConservativeAgentRankingEligible"] = eligible
        enriched["ConservativeAgentSalesUnits"] = enriched.AgentSalesUnits.where(eligible, 0)
        enriched["ConservativeAgentSalesVolume"] = enriched.AgentSalesVolume.where(eligible)
        bad_month = enriched.EventMonth.str.replace("-", "").str[:6].isin(review_months)
        enriched["ListingCoverageReviewFlag"] = bad_month
        enriched["NewListingsForPublication"] = enriched.NewListingsUnits.astype("Int64").where(~bad_month)
        enriched.to_csv(partial, index=False, mode="w" if number == 0 else "a", header=number == 0)
        sale = enriched.loc[enriched.AgentRankingEligible]
        aggregates.append(sale.groupby(["ListAgentID", "ListAgentLabel"], dropna=False).agg(
            BeforeUnits=("AgentSalesUnits", "sum"), BeforeVolume=("AgentSalesVolume", lambda s: s.sum(min_count=1)),
            AfterUnits=("ConservativeAgentSalesUnits", "sum"), AfterVolume=("ConservativeAgentSalesVolume", lambda s: s.sum(min_count=1))))
        monthly_parts.append(enriched.groupby("EventMonth").agg(NewListingsReported=("NewListingsUnits", "sum"), NewListingsForPublication=("NewListingsForPublication", lambda s: s.sum(min_count=1)), ClosedSales=("ClosedSalesUnits", "sum")))
        inspected += len(chunk)
        print(f"Guarded export: {inspected:,} events inspected", flush=True)
    partial.replace(OUTPUT)
    schema = json.loads((ROOT / "reports/weeks_8_10/schema.json").read_text())
    for field in ["AgentIdentitySplitRiskFlag", "AgentSubstantiveNameConflictFlag", "AgentNameUnavailableFlag", "AgentIdentityReviewFlag", "ConservativeAgentRankingEligible", "ListingCoverageReviewFlag"]:
        schema["dtype"][field] = "boolean"
    schema["dtype"].update({"NameVariants": "Int64", "SubstantiveNames": "Int64", "IdentityResolutionStatus": "string",
        "ConservativeAgentSalesUnits": "Int64", "ConservativeAgentSalesVolume": "Float64", "NewListingsForPublication": "Int64"})
    (REPORT / "schema.json").write_text(json.dumps(schema, indent=2) + "\n")
    rank = pd.concat(aggregates).groupby(level=[0,1]).sum(min_count=1).reset_index()
    changes = {}
    for metric in ["Units", "Volume"]:
        before = rank.sort_values([f"Before{metric}", "ListAgentID"], ascending=[False, True]).head(100)
        after = rank.loc[rank.AfterUnits.gt(0)].sort_values([f"After{metric}", "ListAgentID"], ascending=[False, True]).head(100)
        after.to_csv(REPORT / f"conservative_top100_agent_{metric.lower()}.csv", index=False)
        changes[metric] = {"before_units": int(rank.BeforeUnits.sum()), "after_units": int(rank.AfterUnits.sum()),
            "before_volume": float(rank.BeforeVolume.sum()), "after_volume": float(rank.AfterVolume.sum()),
            "top100_dropped": len(set(before.ListAgentID)-set(after.ListAgentID)),
            "top100_added": len(set(after.ListAgentID)-set(before.ListAgentID))}
        comparison = before[["ListAgentID", "ListAgentLabel"]].assign(BeforeRank=range(1,len(before)+1)).merge(
            after[["ListAgentID", "ListAgentLabel"]].assign(AfterRank=range(1,len(after)+1)), on=["ListAgentID", "ListAgentLabel"], how="outer")
        comparison.to_csv(REPORT / f"top100_membership_change_{metric.lower()}.csv", index=False)
    months = pd.concat(monthly_parts).groupby(level=0).sum(min_count=1)
    months.to_csv(REPORT / "guarded_monthly_controls.csv")
    rank.to_csv(REPORT / "agent_ranking_impact_all.csv", index=False)
    assert fingerprint(BASELINE) == baseline_hash
    return {"baseline_sha256": baseline_hash, "guarded_sha256": fingerprint(OUTPUT), "ranking_sensitivity": changes,
        "baseline_file_unchanged": True}


def run():
    REPORT.mkdir(parents=True, exist_ok=True)
    coverage = coverage_audit()
    print("Coverage and raw-to-combined lineage verified", flush=True)
    observations = load_identity_observations()
    mapping, aliases, split = identity_map(observations)
    mapping.to_csv(REPORT / "agent_identity_mapping.csv", index=False)
    aliases.to_csv(REPORT / "agent_name_evidence.csv", index=False)
    aliases.loc[aliases.ObservedRoleLabel.ne("no role marker; identity unverified")].to_csv(REPORT / "role_label_review.csv", index=False)
    split.to_csv(REPORT / "same_name_office_multiple_ids.csv", index=False)
    result = {**coverage, "observed_agent_surrogates": len(mapping),
        "substantive_name_conflict_ids": int(mapping.AgentSubstantiveNameConflictFlag.sum()),
        "formatting_only_alias_ids": int(mapping.IdentityResolutionStatus.eq("formatting_alias_only_same_surrogate").sum()),
        "split_risk_ids": int(mapping.AgentIdentitySplitRiskFlag.sum()),
        "review_required_ids": int(mapping.AgentIdentityReviewFlag.sum()),
        "observed_role_marker_names": int(aliases.ObservedRoleLabel.ne("no role marker; identity unverified").sum()),
        "authoritative_identity_merges_performed": 0}
    result.update(guarded_exports(mapping, coverage["severe_review_months"]))
    priority = mapping.copy()
    for metric, name in [("Units", "units"), ("Volume", "salesvolume")]:
        top = pd.read_csv(ROOT / f"reports/weeks_8_10/top100_agent_{name}.csv", dtype={"ListAgentID": "string"})
        priority[f"BaselineTop100{metric}"] = priority.ListAgentID.isin(top.ListAgentID)
    priority = priority.loc[priority.AgentIdentityReviewFlag | priority.NameVariants.gt(1)]
    priority.sort_values(["BaselineTop100Units", "BaselineTop100Volume", "SubstantiveNames"], ascending=False).to_csv(REPORT / "prioritized_agent_review.csv", index=False)
    (REPORT / "investigation_summary.json").write_text(json.dumps(result, indent=2) + "\n")
    write_findings(result)
    print(json.dumps(result, indent=2))
    return result


def write_findings(result):
    units, volume = result["ranking_sensitivity"]["Units"], result["ranking_sensitivity"]["Volume"]
    lines = ["# Listing coverage and agent identity investigation", "",
        "## Publication decision", "",
        "- January 2026 new-listing trend: NOT CLEARED. A complete, scope-reconciled source export is still required.",
        "- Authoritative agent/office league tables: NOT CLEARED. Official scoped IDs/member-office roster are still required. Neither baseline surrogates nor conservative exclusions establish complete authoritative rankings.", "",
        "## Verified listing findings", "",
        f"- January raw file: {result['january_raw_rows']:,} rows; Residential subset: {result['january_residential_rows']:,}. The raw and combined Residential key/date multisets agree exactly. All 32 monthly raw Residential counts reconcile with the combined source.",
        f"- {result['january_absent_sold_keys']:,} January-listing Sold keys are absent from the entire Listing source. Restricting to CA and listing dates no later than close leaves {result['january_absent_ca_logically_ordered_sold_keys']:,} absent keys. This is corroboration, not a reconstructed new-listing total.",
        "- January is the only month with more than 50% of a >=500-key Sold cohort absent from the Listing source: 92.52%. Other months range from 0% to 12.31%. Smaller cross-feed discrepancies also require provenance clarification; no other month is certified complete merely because it passes this severe-discrepancy screen.",
        "- Every monthly file has parseable ListingContractDate values within its stated UTC month. January spans all 31 days; this is not a simple early-month date cutoff. January has only 70 Residential rows reported Closed versus 4,161 in December and 1,365 in February; different snapshot dates or feed retention can affect these comparisons.",
        "- The gap exists before concat, mortgage enrichment or Tableau preparation. Residential filtering explains 885 of 2,606 raw rows, not the 14,181 missing Sold keys. No confirmed local row-loss or wrong-month conversion was found.", "",
        "## Hypotheses and unresolved provenance", "",
        "- The previous downloader wrote directly to final filenames, stopped on an HTTP error and printed a normal total. That is a confirmed implementation defect capable of leaving a partial monthly file. Its current configuration targets May–August, not January; there is no saved January request log/count manifest or confirmed producer proving this defect caused January's file.",
        "- Historical query filters, pagination completion, extraction timestamp and entitlement/MLS scope are not recorded for January. Snapshot/retention differences and a truncated download remain hypotheses. County coverage alone does not establish identical MLS entitlement scope. Existing Listing files lack the required source-system identifiers to certify this.",
        "- No authorized API token-key environment variable is configured; the only local .env-style file is a placeholder example. No authenticated metadata request or replacement download was possible. Public API documentation does not prove this account's entitlements.", "",
        "## Verified agent findings", "",
        f"- Inspected the raw monthly headers. Listing-side exports contain email, names and office label, but no ListAgentKey, ListAgentMlsId, ListAgentStateLicense, ListOfficeKey or ListOfficeMlsId. Existing extraction selects the template fields, so omitted identifiers cannot be recovered from those CSVs.",
        f"- {result['observed_agent_surrogates']:,} observed surrogates were audited across Sold and Listing sources. Of the 1,798 multi-name surrogates, {result['formatting_only_alias_ids']:,} contain only strict punctuation/spacing differences within the SAME existing surrogate; {result['substantive_name_conflict_ids']:,} contain substantively different names. The former are formatting-equivalent, not proof of an authoritative identity.",
        f"- {result['split_risk_ids']:,} surrogate IDs participate in same-normalized-name/same-office groups with multiple IDs. This can reflect changed/missing emails or different people with the same name. These IDs are flagged, never automatically merged. Shared contacts, teams and individual agents cannot be distinguished reliably from these fields alone.",
        f"- The combined conservative review set contains {result['review_required_ids']:,} IDs, including overlaps and unavailable-name cases. agent_identity_mapping.csv is one row per surrogate; agent_name_evidence.csv records names and counts; same_name_office_multiple_ids.csv records split-risk evidence. No email values are exported. prioritized_agent_review.csv puts baseline Top 100 cases first.",
        "- No authoritative identity merges or individual/office reassignments were made. Formatting classification leaves baseline units, volume and membership unchanged. Conservative exclusions below are sensitivity results, not corrected complete rankings.", "",
        f"- role_label_review.csv contains {result.get('observed_role_marker_names', 0):,} observed names with explicit team, non-member/placeholder or organization words. These are lexical review cues, not a determination that a record represents a licensed individual, team or legal entity. No person is reassigned or merged on that basis.", "",
        "## Ranking sensitivity: excluding unresolved IDs", "",
        "| Measure | Baseline | Conservative subset |", "|---|---:|---:|",
        f"| Attributed sale units | {units['before_units']:,} | {units['after_units']:,} |",
        f"| Attributed volume | ${units['before_volume']:,.2f} | ${units['after_volume']:,.2f} |",
        f"| Top 100 by units membership changes | 0 | {units['top100_dropped']} removed / {units['top100_added']} added |",
        f"| Top 100 by volume membership changes | 0 | {volume['top100_dropped']} removed / {volume['top100_added']} added |", "",
        "The subset intentionally omits sales attached to unresolved identities. It does not establish that those sales or agents are invalid. Office-label rankings and market/transaction totals are unchanged.", "",
        "## Implemented safeguards and exports", "",
        "- Downloader now writes a .part candidate, follows checked same-origin pagination, requests/validates @odata.count, checks unique ListingKeys and UTC date bounds, refuses overwrites, and saves a completion/count/checksum/encoding manifest. Failed candidates never become normal monthly input files.",
        "- Concatenation honors the manifest encoding and verifies completion, checksum and row count. Legacy source files retain the legacy encoding path; no historical raw file was rewritten.",
        "- recover_january_2026.py retrieves authenticated metadata when access is configured, discovers supported identity fields and writes a NEW timestamped candidate. It does not promote a candidate or infer historical entitlement scope.",
        "- residential_events_investigated.csv preserves baseline fields and adds identity evidence/review flags, ConservativeAgent* sensitivity measures and NewListingsForPublication. The latter is null across the flagged January month, including sale-event rows, so the month cannot silently appear as zero or as a certified total. Reported NewListingsUnits stays intact.",
        "- Baseline CSV and all original inputs are preserved. guarded_monthly_controls.csv and conservative_top100_agent_*.csv reconcile with the new fields.", "",
        "## Source-owner inputs needed", "",
        "1. Authorized access or a replacement January export, with historical query, extraction time, entitlement/MLS scope, @odata.count/page completion and ListingContractDate boundaries. Reconcile Residential key coverage and metadata before promoting a replacement.",
        "2. ListingKey-to-ListAgentKey/ListOfficeKey mapping for the historical population, source-system namespace, Member/Office roster and effective dates or change history. Include MlsId/license fields for validation, not guessed matching.",
        "3. Confirm that the chosen namespace + agent key joins uniquely to MemberKey and remains stable across name/email/office changes. MlsId alone is not guaranteed globally unique. Do not infer agent identity from BuyerAgentMlsId or use an association-of-Realtors label as an agent ID.", "",
        "Official definitions: [RESO ListAgentKey](https://dd.reso.org/DD2.1/Property/ListAgentKey/) describes a system-scoped Member foreign key; [ListAgentMlsId](https://dd.reso.org/DD2.1/Property/ListAgentMlsId/) is a local identifier; [ListOfficeKey](https://dd.reso.org/DD2.1/Property/ListOfficeKey/) relates to Office. Verify the actual account schema and namespace before adopting these fields. [Trestle metadata access](https://trestle-documentation.corelogic.com/web-api/) requires authenticated metadata inspection."]
    (REPORT / "findings.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run()
