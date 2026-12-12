"""Create review copies with fully qualified worksheet filter references.

The original native-saved files contain bare County filter columns that Tableau
warns about on reopening. This changes references only, never measures or data.
"""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json
import xml.etree.ElementTree as E

ROOT = Path(__file__).resolve().parent.parent


def repair():
    folder = ROOT / "tableau/deliverables"
    output = folder / "reviewed"
    output.mkdir(exist_ok=True)
    changes = []
    for name in ["market_analysis", "competitive_analysis"]:
        with ZipFile(folder / (name + ".twbx")) as source:
            root = E.fromstring(source.read(name + ".twb"))
            for sheet in root.findall("worksheets/worksheet"):
                for filt in sheet.findall("table/view/filter"):
                    column = filt.get("column", "")
                    if column.startswith("[") and "].[" not in column:
                        filt.set("column", "[residential]." + column)
                        changes.append([name, sheet.get("name"), column, filt.get("column")])
            with ZipFile(output / (name + ".twbx"), "w", ZIP_DEFLATED) as target:
                for item in source.infolist():
                    value = E.tostring(root, encoding="utf-8", xml_declaration=True) if item.filename == name + ".twb" else source.read(item.filename)
                    target.writestr(item, value)
    report = ROOT / "reports/weeks_8_12_review"
    report.mkdir(exist_ok=True)
    (report / "reference_repairs.json").write_text(json.dumps(changes, indent=2))


if __name__ == "__main__":
    repair()
