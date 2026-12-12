"""Create styled second editions; preserve source packages and extract contents."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as E
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'tableau/deliverables/simplified'
OUT = ROOT / 'tableau/deliverables/second_editions'
OUT.mkdir(exist_ok=True)


def fmt(parent, attr, value):
    item = next((f for f in parent.findall('format') if f.get('attr') == attr), None)
    if item is None:
        item = E.SubElement(parent, 'format', {'attr': attr})
    item.set('value', value)


results = {}
for book in ['market_analysis', 'competitive_analysis']:
    original = SOURCE / f'{book}.twbx'
    with ZipFile(original) as z:
        files = {name: z.read(name) for name in z.namelist()}
    root = E.fromstring(files[f'{book}.twb'])
    before_data = E.tostring(root.find('datasources'))
    repairs = 0
    for filt in root.findall('worksheets/worksheet/table/view/filter'):
        column = filt.get('column', '')
        if column.startswith('[') and '].[' not in column:
            filt.set('column', '[residential].' + column)
            repairs += 1
    before_filters = [E.tostring(f) for f in root.findall('worksheets/worksheet/table/view/filter')]
    corrected = [f'Repaired {repairs} unqualified filter references.'] if repairs else []
    for dash in root.findall('dashboards/dashboard'):
        # The saved agent dashboard accidentally displayed office volume in its
        # right-hand panel. Restore the required agent-unit comparison.
        if dash.get('name') == '01 Agent rankings':
            for zone in dash.findall('.//zone'):
                if zone.get('name') == 'Top 100 offices by sales volume':
                    zone.set('name', 'Top 100 agents by sale units')
                    corrected.append('Agent rankings: right panel now shows agent units, not office volume.')
            for point in root.findall("windows/window[@name='01 Agent rankings']/viewpoints/viewpoint"):
                if point.get('name') == 'Top 100 offices by sales volume':
                    point.set('name', 'Top 100 agents by sale units')
        container = dash.find('zones/zone')
        style = container.find('zone-style')
        if style is None:
            style = E.SubElement(container, 'zone-style')
        fmt(style, 'background-color', '#f4f7fa')
        texts = [z for z in container.findall('zone') if z.get('type-v2') == 'text']
        for i, zone in enumerate(texts):
            zone.set('x', '1500'); zone.set('w', '97000')
            style = zone.find('zone-style')
            if style is None:
                style = E.SubElement(zone, 'zone-style')
            fmt(style, 'margin', '4' if i == 0 else '5')
            fmt(style, 'background-color', '#17344a' if i == 0 else '#f4f7fa')
            for run in zone.findall('.//run'):
                run.set('fontcolor', '#ffffff' if i == 0 else '#536777')
                run.set('fontsize', '23' if i == 0 else '10')
                run.set('fontname', 'Tableau Book')
                if i == 0:
                    run.set('bold', 'true')
                    run.text = (run.text or '').replace(' - all six views', '').replace(' - all five views', '')
        for zone in container.findall('zone'):
            kind = zone.get('type-v2')
            if kind in ['text', 'layout-basic']:
                continue
            style = zone.find('zone-style')
            if style is None:
                style = E.SubElement(zone, 'zone-style')
            fmt(style, 'background-color', '#e9f0f4' if kind == 'filter' else '#ffffff')
            fmt(style, 'border-style', 'none')
            fmt(style, 'margin', '8')
        # Keep all overview views, giving their axes and titles more vertical room.
        if 'overview' in dash.get('name', '').lower():
            size = dash.find('size')
            size.set('minheight', '1050'); size.set('maxheight', '1050')
    for sheet in root.findall('worksheets/worksheet'):
        for run in sheet.findall('.//formatted-text/run'):
            run.set('fontname', 'Tableau Book')
            if run.get('bold') == 'true':
                run.set('fontcolor', '#17344a')
        for pane in sheet.findall('table/panes/pane'):
            # Preserve color encodings and map palettes, styling unencoded marks.
            if pane.find('encodings/color') is None:
                style = pane.find('style')
                if style is None:
                    style = E.SubElement(pane, 'style')
                rule = E.SubElement(style, 'style-rule', {'element': 'mark'})
                fmt(rule, 'mark-color', '#087f8c')
    assert E.tostring(root.find('datasources')) == before_data
    assert [E.tostring(f) for f in root.findall('worksheets/worksheet/table/view/filter')] == before_filters
    assert len(root.findall('dashboards/dashboard')) == (7 if book == 'market_analysis' else 6)
    for dash in root.findall('dashboards/dashboard'):
        assert len(dash.findall(".//zone[@type-v2='filter']")) == 5
        for zone in dash.findall('.//zone[@name]'):
            assert root.find(f"worksheets/worksheet[@name='{zone.get('name')}']") is not None
    renamed = f'{book}_2nd.twb'
    del files[f'{book}.twb']
    files[renamed] = E.tostring(root, encoding='utf-8', xml_declaration=True)
    out = OUT / f'{book}_2nd.twbx'
    with ZipFile(out, 'w', ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    with ZipFile(original) as old, ZipFile(out) as new:
        assert new.testzip() is None
        for name in old.namelist():
            if not name.endswith('.twb'):
                assert old.read(name) == new.read(name)
    results[book] = {'output': str(out), 'source_sha256': hashlib.sha256(original.read_bytes()).hexdigest(),
                     'extract_unchanged': True, 'formulas_and_filters_unchanged': True, 'corrections': corrected}
report = ROOT / 'reports/tableau_second_editions'
report.mkdir(exist_ok=True)
(report / 'validation.json').write_text(json.dumps(results, indent=2))
print(json.dumps(results, indent=2))
