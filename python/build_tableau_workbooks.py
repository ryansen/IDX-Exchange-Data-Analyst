"""Row-level, locally packaged Weeks 8–10 Tableau workbooks.

Prepare the compact Hyper extract once, then construct native worksheet/dashboard
definitions. Open, refine and test the resulting files in Tableau Public. The
original summary prototypes and all input data are preserved.
"""
from copy import deepcopy
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as E

import pandas as pd
from tableauhyperapi import Connection, CreateMode, HyperProcess, SqlType, TableDefinition, TableName, Telemetry, escape_string_literal

from build_tableau_prototypes import sub, uid, SAMPLE
from weeks_7_outlier_detection import fingerprint

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tableau/deliverables"
INPUT = ROOT / "csv/tableau/residential_events_investigated.csv"
DATA = OUT / "Data/residential_events.hyper"
DS = "residential"
USER = "http://www.tableausoftware.com/xml/user"
E.register_namespace("user", USER)
FILTERS = ["Month", "County", "City", "ZIP", "Subtype"]
MAPPING = {
    "EventID": "EventID", "EventMonth": "Month", "CountyOrParish": "County", "City": "City",
    "PostalCode": "ZIP", "PropertySubType": "Subtype", "StateOrProvince": "State", "Country": "Country",
    "MarketClosePrice": "Price", "MarketDaysOnMarket": "DOM", "MarketCloseToOriginalListRatio": "Ratio",
    "MarketPricePerSqFt": "PPSF", "ClosedSalesUnits": "ClosedSales", "NewListingsForPublication": "NewListings",
    "ListAgentLabel": "Agent", "ListAgentID": "AgentID", "ConservativeAgentSalesUnits": "AgentUnits",
    "ConservativeAgentSalesVolume": "AgentVolume", "ListOfficeName": "Office", "ListOfficeID": "OfficeID",
    "OfficeSalesUnits": "OfficeUnits", "OfficeSalesVolume": "OfficeVolume", "ZipMapEligible": "ZipEligible"}
TEXT = {"EventID", "County", "City", "ZIP", "Subtype", "State", "Country", "Agent", "AgentID", "Office", "OfficeID"}
INTEGER = {"ClosedSales", "AgentUnits", "OfficeUnits"}
TYPES = {name: "string" if name in TEXT else "integer" if name in INTEGER else "date" if name == "Month" else "boolean" if name == "ZipEligible" else "real" for name in MAPPING.values()}
CAPTIONS = {"Month": "Month", "County": "County", "City": "City", "ZIP": "ZIP code", "Subtype": "Property subtype",
    "Price": "Close price (central market)", "DOM": "Days on market (central market)", "Ratio": "Close / original list",
    "PPSF": "Price per sq ft", "NewListings": "New listings", "ClosedSales": "Closed sales",
    "Agent": "Listing agent (surrogate)", "Office": "Listing office", "AgentVolume": "Agent sales volume",
    "AgentUnits": "Agent sale units", "OfficeVolume": "Office sales volume", "OfficeUnits": "Office sale units"}
FORMATS = {**{name: 'c"$"#,##0' for name in ["Price", "AgentVolume", "OfficeVolume"]}, "PPSF": 'c"$"#,##0.00',
    "DOM": "n0.0", "Ratio": "p0.0%", "NewListings": "n#,##0", **{name: "n#,##0" for name in INTEGER},
    "SupplyRatio": "n0.00", "AboveListShare": "p0.0%"}
CALCULATIONS = {
    "SupplyRatio": ("New listings per closed sale", "IF SUM([ClosedSales]) > 0 THEN SUM([NewListings]) / SUM([ClosedSales]) END"),
    "AboveListShare": ("Share sold above original list", "AVG(IF ISNULL([Ratio]) THEN NULL ELSEIF [Ratio]>1 THEN 1.0 ELSE 0.0 END)"),
    "CaliforniaMapEligible": ("California ZIP candidate", '[ZipEligible] AND [State]="CA" AND [ZIP]>="90000" AND [ZIP]<"96200"'),
    "DisplayRank": ("Rank within selection", "INDEX()")}


def prepare_extract():
    OUT.mkdir(parents=True, exist_ok=True)
    DATA.parent.mkdir(exist_ok=True)
    sha = fingerprint(INPUT)
    manifest = OUT / "data_manifest.json"
    if DATA.exists() and manifest.exists() and json.loads(manifest.read_text())["input_sha256"] == sha:
        return
    path = DATA.with_suffix(".csv")
    rows = 0
    for index, chunk in enumerate(pd.read_csv(INPUT, usecols=list(MAPPING), dtype={c: "string" for c,n in MAPPING.items() if n in TEXT}, chunksize=60000)):
        chunk = chunk.rename(columns=MAPPING)[list(MAPPING.values())]
        # Text identifier values are never padded, guessed or converted to numbers.
        chunk.to_csv(path, index=False, mode="w" if index == 0 else "a", header=index == 0)
        rows += len(chunk)
    sql_types = {"string": SqlType.text(), "integer": SqlType.big_int(), "date": SqlType.date(), "boolean": SqlType.bool(), "real": SqlType.double()}
    table = TableDefinition(TableName("Extract", "Extract"), [TableDefinition.Column(name, sql_types[TYPES[name]]) for name in MAPPING.values()])
    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(OUT)}) as hyper:
        with Connection(hyper.endpoint, DATA, CreateMode.CREATE_AND_REPLACE) as db:
            db.catalog.create_schema("Extract")
            db.catalog.create_table(table)
            db.execute_command('COPY "Extract"."Extract" FROM '+escape_string_literal(str(path))+" WITH (FORMAT CSV, HEADER)")
            assert db.execute_scalar_query('SELECT COUNT(*) FROM "Extract"."Extract"') == rows
            assert db.execute_scalar_query('SELECT COUNT(DISTINCT "EventID") FROM "Extract"."Extract"') == rows
            bounds = db.execute_list_query('SELECT MIN("Month"), MAX("Month") FROM "Extract"."Extract"')[0]
            assert [str(value) for value in bounds] == ["2024-01-01", "2026-08-01"]
    manifest.write_text(json.dumps({"input_sha256": sha, "rows": rows, "months": 32, "hyper_sha256": fingerprint(DATA)}, indent=2)+"\n")


def datasource():
    ds = E.Element("datasource", {"caption": "Residential market events", "inline": "true", "name": DS, "version": "18.1"})
    conn = sub(ds, "connection", **{"class": "federated"})
    named = sub(sub(conn, "named-connections"), "named-connection", caption="Residential market events", name="hyper.events")
    sub(named, "connection", **{"class": "hyper", "dbname": "Data/residential_events.hyper", "authentication": "auth-none", "author-locale": "en_US", "default-settings": "yes", "port": "", "sslmode": "", "username": "tableau_internal_user"})
    object_id = "ResidentialEvents"
    rel_attrs = {"connection": "hyper.events", "name": "Extract", "table": "[Extract].[Extract]", "type": "table"}
    for tag in ["_.fcp.ObjectModelEncapsulateLegacy.false...relation", "_.fcp.ObjectModelEncapsulateLegacy.true...relation"]:
        E.SubElement(conn, tag, rel_attrs)
    metadata = sub(conn, "metadata-records")
    roles = {"ZIP": "[ZipCode].[Name]", "State": "[State].[Name]", "Country": "[Country].[Name]", "City": "[City].[Name]", "County": "[County].[Name]"}
    for index, (field, datatype) in enumerate(TYPES.items()):
        record = sub(metadata, "metadata-record", **{"class": "column"})
        for key,value in {"remote-name": field, "remote-type": {"date": 133, "real": 5, "integer": 20, "string": 129, "boolean": 11}[datatype],
            "local-name": "["+field+"]", "parent-name": "[Extract]", "remote-alias": field, "ordinal": index,
            "local-type": datatype, "aggregation": "Count" if datatype in ["string", "boolean"] else "Year" if datatype == "date" else "Sum", "contains-null": "true"}.items():
            sub(record, key, str(value))
        sub(record, "_.fcp.ObjectModelEncapsulateLegacy.true...object-id", "["+object_id+"]")
    sub(ds, "aliases", enabled="yes")
    for field, datatype in TYPES.items():
        dimension = datatype in ["date", "string", "boolean"]
        col = sub(ds, "column", name="["+field+"]", caption=CAPTIONS.get(field,field), datatype=datatype,
            role="dimension" if dimension else "measure", type="ordinal" if datatype == "date" else "nominal" if dimension else "quantitative")
        if field in FORMATS:
            col.set("default-format", FORMATS[field])
        if field in roles:
            col.set("semantic-role", roles[field])
        if field == "ZIP":
            col.set("default-format", "*00000")
    for name,(caption,formula) in CALCULATIONS.items():
        boolean = name == "CaliforniaMapEligible"
        col = sub(ds, "column", name="["+name+"]", caption=caption, datatype="boolean" if boolean else "integer" if name == "DisplayRank" else "real", role="dimension" if boolean else "measure", type="nominal" if boolean else "quantitative")
        if name in FORMATS:
            col.set("default-format", FORMATS[name])
        calc = sub(col, "calculation", **{"class": "tableau", "formula": formula})
        if name == "DisplayRank":
            sub(calc, "table-calc", ordering_type="Columns")
    sub(ds, "_.fcp.ObjectModelTableType.true...column", caption="Residential events", datatype="table", name="[__tableau_internal_object_id__].["+object_id+"]", role="measure", type="quantitative")
    props = sub(sub(sub(sub(ds, "_.fcp.ObjectModelEncapsulateLegacy.true...object-graph"), "objects"), "object", caption="Residential events", id=object_id), "properties", context="")
    E.SubElement(props, "relation", rel_attrs)
    semantic = sub(ds, "semantic-values")
    sub(semantic, "semantic-value", key="[Country].[Name]", value='"United States"')
    ds.remove(semantic)
    ds.insert(list(ds).index(ds.find("_.fcp.ObjectModelEncapsulateLegacy.true...object-graph")), semantic)
    return ds


def pill(field, derivation="None", quantitative=None):
    if quantitative is None:
        quantitative = TYPES.get(field) not in ["string", "boolean"]
    return "["+derivation.lower()+":"+field+(":qk]" if quantitative else ":nk]")


def ref(value):
    return "["+DS+"]."+value


def instance(deps, field, derivation="None", quantitative=None):
    name = pill(field, derivation, quantitative)
    if deps.find(f"column-instance[@name='{name}']") is None:
        element = sub(deps, "column-instance", column="["+field+"]", derivation=derivation, name=name, pivot="key", type="quantitative" if name.endswith(":qk]") else "nominal")
        if field == "DisplayRank":
            sub(element, "table-calc", ordering_type="Columns")
    return ref(name)


def all_filters(view, deps, kind):
    fields = FILTERS.copy()
    for index, field in enumerate(fields):
        instance(deps, field)
        if field == "Month":
            # Continuous date filters must live in a shared view. A filter-group
            # alone links categorical filters, but not this range in Tableau.
            continue
        else:
            filt = sub(view, "filter", **{"class": "categorical", "column": ref(pill(field)), "filter-group": str(index+1)})
            E.SubElement(filt, "groupfilter", {"function": "level-members", "level": pill(field), "{"+USER+"}ui-enumeration": "all", "{"+USER+"}ui-marker": "enumerate"})


def sheet(ds, name, metric, derivation="Sum", kind="line", dimension="Month"):
    s = E.Element("worksheet", {"name": name})
    sub(sub(sub(sub(s,"layout-options"),"title"),"formatted-text"),"run",name,fontsize="15",fontcolor="#20394b")
    table = sub(s,"table")
    view = sub(table,"view")
    sub(sub(view,"datasources"),"datasource",name=DS,caption=ds.get("caption"))
    if kind == "map":
        sub(sub(view,"mapsources"),"mapsource",name="Tableau")
    deps = sub(view,"datasource-dependencies",datasource=DS)
    for col in ds.findall("column"):
        deps.append(deepcopy(col))
    value = instance(deps,metric,derivation)
    dim = instance(deps,dimension)
    all_filters(view,deps,kind)
    if kind == "bar":
        sub(view,"computed-sort",column=dim,direction="DESC",using=value)
        rank = instance(deps,"DisplayRank","User")
        filt = sub(view,"filter",**{"class":"quantitative","column":rank,"included-values":"in-range"})
        sub(filt,"min","1")
        sub(filt,"max","100")
        filt = sub(view,"filter",**{"class":"quantitative","column":value,"included-values":"in-range"})
        sub(filt,"min","0.001")
        sub(filt,"max","10000000000000")
    if kind == "map":
        eligible = instance(deps,"CaliforniaMapEligible",quantitative=False)
        filt = sub(view,"filter",**{"class":"categorical","column":eligible})
        sub(filt,"groupfilter",function="member",level=pill("CaliforniaMapEligible",quantitative=False),member="true")
        filt = sub(view,"filter",**{"class":"quantitative","column":value,"included-values":"in-range"})
        sub(filt,"min","0.001")
        sub(filt,"max","10000000000000")
    if kind == "scatter":
        count = instance(deps,"OfficeUnits","Sum")
        filt=sub(view,"filter",**{"class":"quantitative","column":count,"included-values":"in-range"})
        sub(filt,"min","20")
        sub(filt,"max","1000000000")
    slices = sub(view,"slices")
    sub(slices,"column",ref(pill("Month")))
    for f in view.findall("filter"):
        sub(slices,"column",f.get("column"))
    sub(view,"aggregation",value="true")
    style=sub(table,"style")
    if (kind == "line" and metric in ["Price", "PPSF", "Ratio"]) or kind == "scatter":
        rule=sub(style,"style-rule",element="axis")
        sub(rule,"encoding",**{"attr":"space","class":"0","domain-expand":"false","field":value,"field-type":"quantitative","scope":"rows","type":"space"})
    rule=sub(style,"style-rule",element="worksheet")
    sub(rule,"format",attr="display-field-labels",scope="rows",value="false")
    rule=sub(style,"style-rule",element="gridline")
    sub(rule,"format",attr="line-visibility",scope="cols",value="off")
    if kind=="bar":
        rule=sub(style,"style-rule",element="header")
        sub(rule,"format",attr="width",field=dim,value="230")
    pane=sub(sub(table,"panes"),"pane",selection_relaxation_option="selection-relaxation-allow")
    sub(sub(pane,"view"),"breakdown",value="auto")
    sub(pane,"mark",**{"class":{"line":"Line","bar":"Bar","map":"Square","scatter":"Circle"}[kind]})
    enc=sub(pane,"encodings")
    if kind=="map":
        sub(enc,"color",column=value)
        for f in ["ZIP","Country","State"]:
            sub(enc,"lod",column=instance(deps,f))
        rule=sub(style,"style-rule",element="mark")
        sub(rule,"encoding",attr="color",field=value,type="interpolated",palette="bluegreen_10_0")
        sub(table,"rows",ref("[Latitude (generated)]"))
        sub(table,"cols",ref("[Longitude (generated)]"))
    elif kind=="scatter":
        x=instance(deps,"DOM","Avg")
        sub(enc,"lod",column=dim)
        sub(enc,"size",column=instance(deps,"OfficeUnits","Sum"))
        sub(enc,"tooltip",column=instance(deps,"OfficeVolume","Sum"))
        sub(table,"rows",value)
        sub(table,"cols",x)
    else:
        sub(table,"rows",value if kind=="line" else dim)
        sub(table,"cols",dim if kind=="line" else value)
    uid(s)
    return s


def dashboard(name, note, sheets, map_legend=None):
    dash=E.Element("dashboard",{"name":name+" dashboard"})
    sub(dash,"style")
    sub(dash,"size",minheight="850",maxheight="850",minwidth="1320",maxwidth="1320")
    root=sub(sub(dash,"zones"),"zone",x="0",y="0",w="100000",h="100000",id="0",type_v2="layout-basic")
    title=sub(root,"zone",x="1800",y="1000",w="96000",h="6000",id="1",type_v2="text")
    sub(sub(title,"formatted-text"),"run",name,fontsize="25",bold="true",fontcolor="#20394b")
    subtitle=sub(root,"zone",x="1800",y="7800",w="96000",h="6700",id="2",type_v2="text")
    sub(sub(subtitle,"formatted-text"),"run",note,fontsize="10",fontcolor="#6b5b40")
    first=sheets[0].get("name")
    for index,field in enumerate(FILTERS):
        attrs={"x":str(1800+index*19300),"y":"15100","w":"18500","h":"7000","id":str(index+3),"type-v2":"filter","name":first,"param":ref(pill(field)),"mode":"range" if field=="Month" else "checkdropdown"}
        zone=E.SubElement(root,"zone",attrs)
        style=sub(zone,"zone-style")
        sub(style,"format",attr="background-color",value="#f1f5f7")
        sub(style,"format",attr="margin",value="6")
    columns=2 if len(sheets)>1 else 1
    rows=(len(sheets)+columns-1)//columns
    for index,s in enumerate(sheets):
        width=96400//columns
        height=71500//rows
        if len(sheets)==3 and index==2:
            width=96400
        z=sub(root,"zone",x=str(1800+(index%columns)*width),y=str(23500+(index//columns)*height),w=str(width-700),h=str(height-1000),id=str(index+8),name=s.get("name"))
        sub(z,"layout-cache",type_h="fixed",type_w="fixed")
        sub(sub(z,"zone-style"),"format",attr="margin",value="8")
    if map_legend:
        sub(root,"zone",x="79000",y="84500",w="18500",h="9000",id="30",type_v2="color",name=first,param=map_legend)
    uid(dash)
    return dash


def package(name, ds, sheets, dashboards):
    with ZipFile(SAMPLE) as z:
        template=E.fromstring(z.read("Superstore.twb"))
    root=E.Element("workbook",{"source-build":template.get("source-build"),"source-platform":"win","version":"18.1"})
    root.append(deepcopy(template.find("document-format-change-manifest")))
    sub(root,"preferences")
    sub(root,"style")
    sub(root,"datasources").append(deepcopy(ds))
    sub(sub(root,"mapsources"),"mapsource",name="Tableau")
    shared = sub(sub(root,"shared-views"),"shared-view",name=DS)
    sub(sub(shared,"datasources"),"datasource",name=DS,caption=ds.get("caption"))
    deps = sub(shared,"datasource-dependencies",datasource=DS)
    deps.append(deepcopy(ds.find("column[@name='[Month]']")))
    instance(deps,"Month")
    filt = sub(shared,"filter",**{"class":"quantitative","column":ref(pill("Month")),"included-values":"in-range"})
    sub(filt,"min","#2024-01-01#")
    sub(filt,"max","#2026-08-01#")
    worksheets=sub(root,"worksheets")
    for s in sheets:worksheets.append(s)
    dashes=sub(root,"dashboards")
    for d in dashboards:dashes.append(d)
    windows=sub(root,"windows",source_height="32")
    for index,d in enumerate(dashboards):
        w=sub(windows,"window",**{"class":"dashboard","name":d.get("name"),**({"maximized":"true"} if index==0 else {})})
        v=sub(w,"viewpoints")
        for z in d.findall(".//zone[@name]"):
            if z.get("type-v2"):continue
            sub(sub(v,"viewpoint",name=z.get("name")),"zoom",type="fit-width" if "Top 100" in z.get("name") else "entire-view")
        sub(w,"active",id="-1")
        sub(sub(w,"device-preview"),"device",name="Generic Phone",type="Phone",is_portrait="true")
        uid(w)
    for s in sheets:
        w=sub(windows,"window",**{"class":"worksheet","name":s.get("name")})
        cards=sub(w,"cards")
        strip=sub(sub(cards,"edge",name="left"),"strip",size="220")
        for c in ["pages","filters","marks"]:sub(strip,"card",type=c)
        edge=sub(cards,"edge",name="top")
        for c in ["columns","rows","title"]:sub(sub(edge,"strip",size="2147483647"),"card",type=c)
        sub(sub(w,"viewpoint"),"zoom",type="fit-width" if "Top 100" in s.get("name") else "entire-view")
        uid(w)
    sub(root,"thumbnails")
    root.append(deepcopy(template.find("_.fcp.ExplainData_AuthorControls.true...explain-data")))
    E.indent(root)
    xml=E.tostring(root,encoding="utf-8",xml_declaration=True)
    (OUT/(name+".twb")).write_bytes(xml)
    with ZipFile(OUT/(name+".twbx"),"w",ZIP_DEFLATED) as z:
        z.writestr(name+".twb",xml)
        z.write(DATA,"Data/residential_events.hyper")
    with ZipFile(OUT/(name+".twbx")) as z:assert z.testzip() is None


def build():
    prepare_extract()
    ds=datasource()
    market=[]
    dashboards=[]
    common="Residential | Jan 2024-Aug 2026 | Filters recalculate from event records. Price/DOM/ratio use the central-market sample."
    for name,metric,agg in [("Monthly median close price","Price","Median"),("Average days on market","DOM","Avg"),("Average close-to-original-list ratio","Ratio","Avg"),("New listings","NewListings","Sum"),("Closed sales","ClosedSales","Sum")]:
        s=sheet(ds,name,metric,agg)
        market.append(s)
        dashboards.append(dashboard(name,common+(" January 2026 listings are unavailable; null is not zero." if name=="New listings" else ""),[s]))
    custom=[sheet(ds,"New listings per closed sale","SupplyRatio","User"),sheet(ds,"Share sold above original list","AboveListShare","User"),sheet(ds,"Monthly median price per square foot","PPSF","Median")]
    market+=custom
    dashboards.append(dashboard("Market balance",common+" Flow ratio is not months of inventory. January 2026 listing flow is unavailable.",custom))
    package("market_analysis",ds,market,dashboards)
    competition=[]
    dashboards=[]
    for who,dim,prefix in [("agent","Agent","Agent"),("office","Office","Office")]:
        children=[sheet(ds,f"Top 100 {who}s by sales volume",prefix+"Volume","Sum","bar",dim),sheet(ds,f"Top 100 {who}s by sale units",prefix+"Units","Sum","bar",dim)]
        competition+=children
        note="Residential | Jan 2024-Aug 2026 | Top 100 recalculates within the selected dimensions; scroll to see all ranks. "
        note+="Agent identifiers are surrogates; unresolved identities excluded. Rankings remain provisional." if who=="agent" else "Offices are normalized source labels, not verified legal entities. Volume counts listing-side sales once."
        dashboards.append(dashboard("Listing-agent leaders" if who=="agent" else "Listing-office leaders",note,children))
    for name,metric,agg in [("ZIP heat map - median close price","Price","Median"),("ZIP heat map - homes sold","ClosedSales","Sum")]:
        s=sheet(ds,name,metric,agg,"map","ZIP")
        competition.append(s)
        note="Residential | Jan 2024-Aug 2026 | California ZIP candidates only (900xx-961xx). Color shows each ZIP's selected-period aggregate; unknown locations omitted."
        if metric == "Price":
            note += " Prices use the central-market sample."
        dashboards.append(dashboard(name,note,[s],ref(pill(metric,agg))))
    s=sheet(ds,"Office negotiation and selling speed","Ratio","Avg","scatter","Office")
    competition.append(s)
    dashboards.append(dashboard("Office positioning","Offices with at least 20 selected sale units | X: average DOM; Y: average close/original-list ratio; size: units. Means use central-market observations. Source office labels are provisional.",[s]))
    package("competitive_analysis",ds,competition,dashboards)
    (OUT/"build_manifest.json").write_text(json.dumps({"input_sha256":fingerprint(INPUT),"market_dashboards":6,"competitive_dashboards":5,"row_level":True,"native_verification_complete":False},indent=2)+"\n")
    print("Created row-level workbooks: 6 market dashboards, 5 competitive dashboards.")


if __name__=="__main__":
    build()
