"""Small, self-contained Tableau draft workbooks and meeting image previews.

Summary data only: these are layout prototypes, not final geographic-filtered
dashboards. Tableau-native rendering requires an activated Tableau installation.
"""
from copy import deepcopy
import json
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as E

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, PercentFormatter
import pandas as pd
from tableauhyperapi import HyperProcess, Telemetry, Connection, CreateMode, SqlType, TableDefinition, TableName, Inserter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tableau/prototypes"
REPORT = ROOT / "reports/weeks_8_10"
SAMPLE = Path("C:/Program Files/Tableau/Tableau 2024.3/help/Workbooks/en_US/Superstore.twbx")
BLUE, TEAL, GOLD = "#315d83", "#2d827b", "#b88739"


def sub(parent, tag, text=None, **attributes):
    child = E.SubElement(parent, tag, {key.replace("_", "-"): str(value) for key, value in attributes.items()})
    child.text = text
    return child


def uid(parent):
    sub(parent, "simple-id", uuid="{" + str(uuid4()).upper() + "}")


def source(name, filename, fields):
    hyper_path = OUT / "Data" / filename.replace(".csv", ".hyper")
    data = pd.read_csv(OUT / "Data" / filename)
    types = {"date": SqlType.date(), "real": SqlType.double(), "integer": SqlType.big_int(), "string": SqlType.text()}
    definition = TableDefinition(TableName("Extract", "Extract"), [TableDefinition.Column(field, types[datatype]) for field, datatype, _ in fields])
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(OUT)}) as hyper:
        with Connection(hyper.endpoint, hyper_path, CreateMode.CREATE_AND_REPLACE) as database:
            database.catalog.create_schema("Extract")
            database.catalog.create_table(definition)
            rows = []
            for row in data.itertuples(index=False, name=None):
                rows.append([None if pd.isna(value) else pd.Timestamp(value).date() if datatype == "date" else float(value) if datatype == "real" else int(value) if datatype == "integer" else str(value) for value, (_, datatype, _) in zip(row, fields)])
            with Inserter(database, definition) as inserter:
                inserter.add_rows(rows)
                inserter.execute()
            assert database.execute_scalar_query('SELECT COUNT(*) FROM "Extract"."Extract"') == len(data)
    ds = E.Element("datasource", {"caption": name.replace("_", " "), "inline": "true", "name": name, "version": "18.1"})
    connection = sub(ds, "connection", **{"class": "federated"})
    named = sub(sub(connection, "named-connections"), "named-connection", caption=name, name="hyper." + name)
    sub(named, "connection", **{"class": "hyper", "dbname": "Data/"+hyper_path.name, "authentication": "auth-none", "author-locale": "en_US", "default-settings": "yes", "port": "", "sslmode": "", "username": "tableau_internal_user"})
    object_id = filename + "_prototype"

    def relation(parent, tag):
        rel = sub(parent, tag, connection="hyper." + name, name="Extract", table="[Extract].[Extract]", type="table")
        return rel

    relation(connection, "_.fcp.ObjectModelEncapsulateLegacy.false...relation")
    relation(connection, "_.fcp.ObjectModelEncapsulateLegacy.true...relation")
    metadata = sub(connection, "metadata-records")
    for index, (field, datatype, _) in enumerate(fields):
        record = sub(metadata, "metadata-record", **{"class": "column"})
        for key, value in {"remote-name": field, "remote-type": {"date": 133, "real": 5, "integer": 20, "string": 129}[datatype],
            "local-name": "["+field+"]", "parent-name": "[Extract]", "remote-alias": field,
            "ordinal": index, "local-type": datatype, "aggregation": "Count" if datatype == "string" else "Year" if datatype == "date" else "Sum", "contains-null": "true"}.items():
            sub(record, key, str(value))
        sub(record, "_.fcp.ObjectModelEncapsulateLegacy.true...object-id", object_id)
    sub(ds, "aliases", enabled="yes")
    for field, datatype, fmt in fields:
        dimension = datatype in ["date", "string"] or field == "Rank"
        column = sub(ds, "column", name="["+field+"]", datatype=datatype,
            role="dimension" if dimension else "measure", type="ordinal" if datatype == "date" or field == "Rank" else "nominal" if dimension else "quantitative")
        if fmt:
            column.set("default-format", fmt)
    sub(ds, "_.fcp.ObjectModelTableType.true...column", caption=name, datatype="table", name="[__tableau_internal_object_id__].["+object_id+"]", role="measure", type="quantitative")
    props = sub(sub(sub(sub(ds, "_.fcp.ObjectModelEncapsulateLegacy.true...object-graph"), "objects"), "object", caption=name, id=object_id), "properties", context="")
    relation(props, "relation")
    return ds


def worksheet(name, ds, dimension, metric, line=True, color=BLUE):
    sheet = E.Element("worksheet", {"name": name})
    formatted = sub(sub(sub(sheet, "layout-options"), "title"), "formatted-text")
    sub(formatted, "run", name, fontsize="12", fontcolor="#263e50")
    table = sub(sheet, "table")
    view = sub(table, "view")
    dsname = ds.get("name")
    sub(sub(view, "datasources"), "datasource", caption=ds.get("caption"), name=dsname)
    deps = sub(view, "datasource-dependencies", datasource=dsname)
    for column in ds.findall("column"):
        deps.append(deepcopy(column))
    dimension_name = "none:" + dimension + (":qk" if line else ":nk")
    derivation = "Avg" if line else "Sum"
    metric_name = derivation.lower()+":"+metric+":qk"
    sub(deps, "column-instance", column="["+dimension+"]", derivation="None", name="["+dimension_name+"]", pivot="key", type="quantitative" if line else "nominal")
    sub(deps, "column-instance", column="["+metric+"]", derivation=derivation, name="["+metric_name+"]", pivot="key", type="quantitative")
    ref = lambda field: "["+dsname+"].["+field+"]"
    if not line:
        sub(view, "computed-sort", column=ref(dimension_name), direction="DESC", using=ref(metric_name))
    sub(view, "aggregation", value="true")
    style = sub(table, "style")
    rule = sub(style, "style-rule", element="worksheet")
    sub(rule, "format", attr="display-field-labels", scope="rows", value="false")
    rule = sub(style, "style-rule", element="gridline")
    sub(rule, "format", attr="line-visibility", scope="cols", value="off")
    pane = sub(sub(table, "panes"), "pane", selection_relaxation_option="selection-relaxation-allow")
    sub(sub(pane, "view"), "breakdown", value="auto")
    sub(pane, "mark", **{"class": "Line" if line else "Bar"})
    sub(pane, "encodings")
    rule = sub(sub(pane, "style"), "style-rule", element="mark")
    sub(rule, "format", attr="color", value=color)
    sub(table, "rows", ref(metric_name) if line else ref(dimension_name))
    sub(table, "cols", ref(dimension_name) if line else ref(metric_name))
    uid(sheet)
    return sheet


def package(filename, title, note, sources, sheets, data_files, columns=2):
    with ZipFile(SAMPLE) as sample:
        template = E.fromstring(sample.read("Superstore.twb"))
    root = E.Element("workbook", {"source-build": template.get("source-build"), "source-platform": "win", "version": "18.1"})
    root.append(deepcopy(template.find("document-format-change-manifest")))
    sub(root, "preferences")
    sub(root, "style")
    datasources = sub(root, "datasources")
    for ds in sources:
        datasources.append(ds)
    worksheets = sub(root, "worksheets")
    for sheet in sheets:
        worksheets.append(sheet)
    dashboard = sub(sub(root, "dashboards"), "dashboard", name=title)
    sub(dashboard, "style")
    sub(dashboard, "size", minheight="900", maxheight="900", minwidth="1280", maxwidth="1280")
    outer = sub(sub(dashboard, "zones"), "zone", h="100000", w="100000", x="0", y="0", id="0", type_v2="layout-basic")
    zone = sub(outer, "zone", x="1800", y="1200", w="96400", h="6000", id="1", type_v2="text")
    sub(sub(zone, "formatted-text"), "run", title, fontsize="24", bold="true", fontcolor="#263e50")
    zone = sub(outer, "zone", x="1800", y="7600", w="96400", h="6500", id="2", type_v2="text")
    sub(sub(zone, "formatted-text"), "run", note, fontsize="10", fontcolor="#6a5c45")
    rows = (len(sheets)+columns-1)//columns
    for index, sheet in enumerate(sheets):
        width = 96400//columns
        height = 79000//rows
        zone = sub(outer, "zone", x=str(1800+(index % columns)*width), y=str(15000+(index//columns)*height), w=str(width-1000), h=str(height-1800), id=str(index+3), name=sheet.get("name"))
        sub(zone, "layout-cache", type_h="fixed", type_w="fixed")
        style = sub(zone, "zone-style")
        sub(style, "format", attr="margin", value="8")
    uid(dashboard)
    windows = sub(root, "windows", source_height="32")
    window = sub(windows, "window", **{"class": "dashboard", "name": title, "maximized": "true"})
    viewpoints = sub(window, "viewpoints")
    for sheet in sheets:
        sub(sub(viewpoints, "viewpoint", name=sheet.get("name")), "zoom", type="entire-view" if len(sheets)>2 else "fit-width")
    sub(window, "active", id="-1")
    sub(sub(window, "device-preview"), "device", name="Generic Phone", type="Phone", is_portrait="true")
    uid(window)
    for sheet in sheets:
        window = sub(windows, "window", **{"class": "worksheet", "name": sheet.get("name")})
        cards = sub(window, "cards")
        strip = sub(sub(cards, "edge", name="left"), "strip", size="160")
        for kind in ["pages", "filters", "marks"]:
            sub(strip, "card", type=kind)
        edge = sub(cards, "edge", name="top")
        for kind in ["columns", "rows", "title"]:
            sub(sub(edge, "strip", size="2147483647"), "card", type=kind)
        sub(sub(window, "viewpoint"), "zoom", type="entire-view" if len(sheets)>2 else "fit-width")
        uid(window)
    sub(root, "thumbnails")
    root.append(deepcopy(template.find("_.fcp.ExplainData_AuthorControls.true...explain-data")))
    E.indent(root)
    xml = E.tostring(root, encoding="utf-8", xml_declaration=True)
    twb = OUT / filename.replace(".twbx", ".twb")
    twb.write_bytes(xml)
    with ZipFile(OUT / filename, "w", ZIP_DEFLATED) as zipped:
        zipped.writestr(twb.name, xml)
        for path in data_files:
            zipped.write(path, "Data/"+path.name)
            zipped.write(path.with_suffix(".hyper"), "Data/"+path.with_suffix(".hyper").name)
    # Verify package integrity, all sheet references and all relative CSV paths.
    with ZipFile(OUT / filename) as zipped:
        assert zipped.testzip() is None
        parsed = E.fromstring(zipped.read(twb.name))
        assert {z.get("name") for z in parsed.findall(".//zone[@name]")} <= {s.get("name") for s in sheets}
        for connection in parsed.findall('.//connection[@class="hyper"]'):
            assert connection.get("dbname") in zipped.namelist()


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "Data").mkdir(exist_ok=True)
    monthly = pd.read_csv(REPORT / "monthly_controls.csv", parse_dates=["MonthStart"])
    guarded = pd.read_csv(REPORT / "investigation/guarded_monthly_controls.csv", parse_dates=["EventMonth"])
    monthly = monthly.merge(guarded[["EventMonth", "NewListingsForPublication"]], left_on="MonthStart", right_on="EventMonth", validate="one_to_one")
    monthly["ListingsToSales"] = monthly.NewListingsForPublication / monthly.ClosedSales.where(monthly.ClosedSales.gt(0))
    monthly = monthly.drop(columns="NewListings")
    monthly = monthly.rename(columns={"MonthStart": "Month", "AverageCloseToOriginalListRatio": "AveragePriceRatio", "NewListingsForPublication": "NewListings"})
    metrics = [("MedianClosePrice", "Monthly median close price", BLUE, 'c"$"#,##0'),
        ("AverageDOM", "Average days on market", TEAL, "n0.0"),
        ("AveragePriceRatio", "Average close-to-original-list ratio", GOLD, "p0.0%"),
        ("NewListings", "New listings - January 2026 unavailable", TEAL, "n#,##0"),
        ("ClosedSales", "Closed sales", BLUE, "n#,##0"),
        ("ListingsToSales", "New listings per closed sale", GOLD, "n0.00")]
    market = monthly[["Month"]+[m[0] for m in metrics]]
    market.to_csv(OUT / "Data/market_monthly.csv", index=False, date_format="%Y-%m-%d")
    fields = [("Month", "date", "")]+[(field, "real", fmt) for field, _, _, fmt in metrics]
    ds = source("market_monthly", "market_monthly.csv", fields)
    sheets = [worksheet(title, ds, "Month", field, color=color) for field, title, color, _ in metrics]
    note = "DRAFT | Jan 2024-Aug 2026 | Central-market price/DOM/ratio sample; units use all eligible events. January 2026 listings unavailable. Summary prototype; geography filters next."
    package("market_analysis.twbx", "Residential market - prototype", note, [ds], sheets, [OUT / "Data/market_monthly.csv"])
    sources, sheets, files, ranks = [], [], [], []
    for metric, label, color in [("Volume", "Top 100 agents by sales volume", BLUE), ("Units", "Top 100 agents by sale units", TEAL)]:
        rank = pd.read_csv(REPORT / f"investigation/conservative_top100_agent_{metric.lower()}.csv")
        rank = rank.sort_values(["After"+metric, "ListAgentID"], ascending=[False, True]).head(100)
        table = pd.DataFrame({"Rank": range(1, len(rank)+1), "Agent": rank.ListAgentLabel, "Value": rank["After"+metric]})
        path = OUT / f"Data/agents_{metric.lower()}.csv"
        table.to_csv(path, index=False)
        ds = source("agents_"+metric.lower(), path.name, [("Rank", "integer", "n0"), ("Agent", "string", ""), ("Value", "real", 'c"$"#,##0' if metric == "Volume" else "n#,##0")])
        sources.append(ds)
        sheets.append(worksheet(label, ds, "Agent", "Value", line=False, color=color))
        files.append(path)
        ranks.append(table)
    note = "DRAFT | Jan 2024-Aug 2026 | Conservative review-cleared surrogate identities only; not verified license-level rankings. Top 100 is precomputed for this period. Month/geography filters next."
    package("competitive_analysis.twbx", "Listing-agent competition - prototype", note, sources, sheets, files)
    previews(monthly, metrics, ranks)
    (OUT / "README.md").write_text("""# Tableau prototypes

Two lightweight, self-contained packaged workbook drafts for showing progress.

- market_analysis.twbx: six monthly sheets on one dashboard, January 2024-August 2026.
- competitive_analysis.twbx: separate Top 100 agent charts for volume and units. Scroll the native charts to see all 100 names.
- market_preview.png and competitive_preview.png: meeting previews generated from the exact embedded CSVs, not screenshots of Tableau rendering.

Data is summarized for this layout prototype. Market CSV has one row per month; agent CSVs contain the precomputed conservative Top 100 for the whole reporting window. Do not add geographic filters or re-average these summaries to claim row-level analysis. The full guarded event source is available under csv/tableau for the next iteration.

January 2026 new listings and the activity ratio remain blank. Other counts reflect reported coverage, not a certified complete MLS census. Rankings intentionally omit unresolved identities, so they are sensitivity examples, not corrected authoritative league tables. No original data was modified.

The packages include local .hyper extracts for compatibility with Tableau Public. Package XML, embedded data references, data controls and ZIP integrity were checked. Native screen verification is recorded separately in validation.json. The workbook structures follow the installed Tableau samples' connection, worksheet and dashboard conventions.

Next: open both .twbx files locally in Tableau Public, review layouts, replace summaries with the guarded event source, and add shared city/county/ZIP/subtype/month filters and dynamic Top 100 calculations. Resolve listing coverage and official agent IDs before publication. Do not publish these confidential MLS-derived prototypes to a public profile.
""", encoding="utf-8")
    result = {"market_months": len(market), "market_sheets": len(metrics), "competitive_sheets": 2,
        "agents_per_chart": [len(t) for t in ranks], "native_render_verified": False,
        "january_2026_listings_unavailable": bool(market.loc[market.Month.eq("2026-01-01"), "NewListings"].isna().all())}
    assert len(market) == 32 and all(len(t)==100 for t in ranks)
    assert result["january_2026_listings_unavailable"]
    (OUT / "validation.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2))


def previews(monthly, metrics, ranks):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(3, 2, figsize=(15, 10))
    fig.suptitle("Residential market | early Tableau prototype", x=.06, ha="left", fontsize=23, color="#263e50")
    for ax, (field, title, color, _) in zip(axes.flat, metrics):
        ax.plot(monthly.Month, monthly[field], color=color, linewidth=2)
        ax.set_title(title, loc="left", fontsize=12, pad=10)
        ax.grid(axis="y", alpha=.15)
        ax.tick_params(axis="x", labelrotation=20, labelsize=8)
        if field == "MedianClosePrice":
            ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"${x/1000:,.0f}k"))
        elif field == "AveragePriceRatio":
            ax.yaxis.set_major_formatter(PercentFormatter(1))
    fig.text(.06,.025,"Jan 2024-Aug 2026 | January 2026 listings unavailable. Price/DOM/ratio use the central-market sample.\nDRAFT: summary layout only; geographic filters are next.", fontsize=10, color="#6a5c45")
    fig.tight_layout(rect=[.04,.08,.99,.94])
    fig.savefig(OUT / "market_preview.png", dpi=130, facecolor="white")
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(16, 9))
    fig.suptitle("Listing-agent competition | early Tableau prototype", x=.04, ha="left", fontsize=22, color="#263e50")
    for ax, table, label, color in zip(axes, ranks, ["Sales volume", "Sale units"], [BLUE, TEAL]):
        top = table.head(12).iloc[::-1]
        labels = top.Agent.str.replace(r" \[[^\]]+\]$", "", regex=True)
        ax.barh(labels, top.Value, color=color)
        ax.set_title(label+" | first 12 of Top 100", loc="left", pad=14)
        ax.grid(axis="x", alpha=.15)
        if label == "Sales volume":
            ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"${x/1e9:.1f}b"))
    fig.text(.04,.035,"Jan 2024-Aug 2026 | Conservative subset excludes unresolved surrogate identities.\nDRAFT: not authoritative individual-agent rankings. Workbook contains 100 agents per chart; preview shows 12.", fontsize=10, color="#6a5c45")
    fig.tight_layout(rect=[.02,.09,.99,.92], w_pad=4)
    fig.savefig(OUT / "competitive_preview.png", dpi=130, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    run()
