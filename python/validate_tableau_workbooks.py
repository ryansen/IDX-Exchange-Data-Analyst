"""Independent SQL controls for the packaged Tableau dashboard deliverables."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as E

import pandas as pd
from tableauhyperapi import Connection, HyperProcess, Telemetry

from weeks_7_outlier_detection import fingerprint

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports/weeks_8_10/workbook_validation"
BOOKS = ROOT / "tableau/deliverables"
TABLE = '"Extract"."Extract"'


def validate():
    OUT.mkdir(parents=True, exist_ok=True)
    extract_sha = fingerprint(BOOKS / "Data/residential_events.hyper")
    packages = {}
    for name, expected in [("market_analysis", 6), ("competitive_analysis", 5)]:
        path = BOOKS / (name + ".twbx")
        with ZipFile(path) as archive:
            assert archive.testzip() is None
            root = E.fromstring(archive.read(name + ".twb"))
            assert len(root.findall("dashboards/dashboard")) == expected
            extracts = [n for n in archive.namelist() if n.endswith(".hyper")]
            assert len(extracts) == 1
            assert hashlib.sha256(archive.read(extracts[0])).hexdigest() == extract_sha
            assert root.find("shared-views/shared-view/filter") is not None
            for dash in root.findall("dashboards/dashboard"):
                assert len(dash.findall(".//zone[@type-v2='filter']")) == 5
            for sheet in root.findall("worksheets/worksheet"):
                filters = sheet.findall("table/view/filter")
                assert all(f.get("column", "").startswith("[residential].") for f in filters), (
                    "Unqualified worksheet filter reference: native reopen can warn. "
                    "Create preserved review copies with repair_tableau_filter_references.py."
                )
                for field in ["County", "City", "ZIP", "Subtype"]:
                    assert any(field + ":" in f.get("column", "") for f in filters)
        packages[name] = {"sha256": fingerprint(path), "dashboards": expected}

    with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU,
                      parameters={"log_dir": str(OUT)}) as hyper:
        with Connection(hyper.endpoint, BOOKS / "Data/residential_events.hyper") as db:
            counts = db.execute_list_query(f'''SELECT COUNT(*), COUNT(DISTINCT "EventID"),
                COUNT(DISTINCT "Month"), SUM("ClosedSales"), SUM("NewListings"),
                COUNT("Price"), MIN("Month"), MAX("Month") FROM {TABLE}''')[0]
            assert counts[:3] == [1109188, 1109188, 32]
            assert counts[3] == 479782
            january = db.execute_list_query(f'''SELECT COUNT(*), COUNT("NewListings")
                FROM {TABLE} WHERE "Month" = DATE '2026-01-01' ''')[0]
            assert january[0] > 0 and january[1] == 0
            geography = db.execute_list_query(f'''SELECT
                CASE WHEN "ZipEligible" AND "State"='CA' AND "ZIP">='90000' AND "ZIP"<'96200'
                    THEN 'California ZIP candidate' ELSE 'Excluded by map plausibility rule' END AS status,
                COUNT(*), SUM("ClosedSales"), COUNT("Price") FROM {TABLE} GROUP BY status''')
            pd.DataFrame(geography, columns=["MapStatus", "EventRows", "ClosedSales", "PriceObservations"]).to_csv(OUT / "map_geographic_controls.csv", index=False)
            cases = {"all": "TRUE", "los_angeles": '"County" = \'LOS ANGELES\'',
                     "2025_onward": '"Month" >= DATE \'2025-01-01\'',
                     "san_diego_city": '"City" = \'SAN DIEGO\'',
                     "zip_92101": '"ZIP" = \'92101\'',
                     "condominiums": '"Subtype" = \'CONDOMINIUM\''}
            rank_controls = []
            for case, condition in cases.items():
                monthly = db.execute_list_query(f'''SELECT "Month", MEDIAN("Price"),
                    AVG("DOM"), AVG("Ratio"), SUM("NewListings"), SUM("ClosedSales")
                    FROM {TABLE} WHERE {condition} GROUP BY "Month" ORDER BY "Month"''')
                pd.DataFrame(monthly, columns=["Month", "MedianClosePrice", "AverageDOM",
                    "AverageRatio", "NewListings", "ClosedSales"]).to_csv(OUT / (case + "_monthly.csv"), index=False)
                for who in ["Agent", "Office"]:
                    for metric in ["Volume", "Units"]:
                        field = who + metric
                        rows = db.execute_list_query(f'''SELECT "{who}", SUM("{field}") AS value
                            FROM {TABLE} WHERE {condition} GROUP BY "{who}"
                            HAVING SUM("{field}") > 0
                            ORDER BY value DESC, "{who}" LIMIT 100''')
                        rank_controls.append({"selection": case, "entity": who, "metric": metric,
                            "marks": len(rows), "top_100_sum": sum(row[1] for row in rows),
                            "leader": rows[0][0], "leader_value": rows[0][1]})
            ranks = pd.DataFrame(rank_controls)
            ranks.to_csv(OUT / "ranking_controls.csv", index=False)
            # Values read from Tableau's native worksheet/dashboard status bar.
            for case, who, expected in [("all", "Agent", 44290785600),
                                        ("all", "Office", 310598532095),
                                        ("los_angeles", "Agent", 19445397447),
                                        ("2025_onward", "Agent", 33684579250)]:
                actual = ranks.query("selection == @case and entity == @who and metric == 'Volume'").iloc[0]
                assert actual["marks"] == 100 and abs(actual["top_100_sum"] - expected) < 1
    result = {"packages": packages, "rows": counts[0], "months": counts[2],
              "closed_sales": counts[3], "publication_listing_units": counts[4],
              "central_market_observations": counts[5], "january_2026_listing_values": january[1],
              "sql_controls_passed": True}
    (OUT / "validation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    validate()
