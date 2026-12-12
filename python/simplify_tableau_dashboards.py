"""Keep six market views / five competitive views and add one overview each.

Works from the repaired local packages, preserves a backup, and never changes
the extract, metric formulas, ranking cutoffs or shared filters.
"""
from copy import deepcopy
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as E

from build_tableau_prototypes import sub, uid

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / 'tableau/deliverables/reviewed'
REPORT = ROOT / 'reports/weeks_8_12_review'
PPSF = 'Monthly median price per square foot'
MARKET = ['Monthly median close price', 'Average days on market',
          'Average close-to-original-list ratio', 'New listings', 'Closed sales', PPSF]
COMP = ['Top 100 agents by sales volume', 'Top 100 agents by sale units',
        'Top 100 offices by sales volume', 'Top 100 offices by sale units',
        'ZIP heat map - median close price', 'ZIP heat map - homes sold',
        'Office negotiation and selling speed']


def layout(template, name, title, note, sheets, rectangles, overview=False):
    dash = deepcopy(template)
    dash.set('name', name)
    for element in dash.findall('simple-id'): dash.remove(element)
    uid(dash)
    zone = dash.find('zones/zone')
    # Keep the five existing filter cards and replace only display zones.
    for item in list(zone):
        if item.tag != 'zone' or item.get('type-v2') != 'filter': zone.remove(item)
    zone.set('id','0')
    for index, text, y, h, size in [(1,title,1000,6500,22),(2,note,8000,6500,10)]:
        z=sub(zone,'zone',id=str(index),type_v2='text',x='1500',y=str(y),w='97000',h=str(h))
        sub(sub(z,'formatted-text'),'run',text,fontsize=str(size),fontcolor='#20394b',**({'bold':'true'} if index==1 else {}))
    for i,z in enumerate(zone.findall("zone[@type-v2='filter']")):
        z.set('id',str(i+3));z.set('name',sheets[0])
        for k,v in dict(x=1500+i*19500,y=15000,w=18700,h=7000).items():z.set(k,str(v))
    for i,(sheet,rect) in enumerate(zip(sheets,rectangles)):
        x,y,w,h=rect
        z=sub(zone,'zone',id=str(i+10),name=sheet,x=str(x),y=str(y),w=str(w),h=str(h))
        sub(z,'layout-cache',type_h='fixed',type_w='fixed')
        sub(sub(z,'zone-style'),'format',attr='margin',value='7')
    return dash


def dashboard_window(name, sheets, active=False):
    w=E.Element('window',{'class':'dashboard','name':name})
    if active:w.set('maximized','true')
    v=sub(w,'viewpoints')
    for sheet in sheets:
        sub(sub(v,'viewpoint',name=sheet),'zoom',type='fit-width' if sheet.startswith('Top 100') else 'entire-view')
    sub(w,'active',id='-1')
    sub(sub(w,'device-preview'),'device',name='Generic Phone',type='Phone',is_portrait='true')
    uid(w)
    return w


def run():
    backup=FOLDER/'backups'/datetime.now().strftime('%Y%m%d_%H%M%S')
    backup.mkdir(parents=True,exist_ok=True)
    summary={}
    for book in ['market_analysis','competitive_analysis']:
        path=FOLDER/(book+'.twbx');shutil.copy2(path,backup/path.name)
        with ZipFile(path) as archive:
            content={n:archive.read(n) for n in archive.namelist()}
        root=E.fromstring(content[book+'.twb'])
        # Start at the full reporting period with all categories selected.
        # Source workbooks can contain a saved test selection (including None).
        for filt in root.findall('.//filter'):
            column=filt.get('column','')
            if any(':'+field+':' in column for field in ['County','City','ZIP','Subtype']):
                for child in list(filt):filt.remove(child)
                level=column.split('].')[-1]
                E.SubElement(filt,'groupfilter',{'function':'level-members','level':level,
                    '{http://www.tableausoftware.com/xml/user}ui-enumeration':'all',
                    '{http://www.tableausoftware.com/xml/user}ui-marker':'enumerate'})
            if ':Month:' in column:
                for child in list(filt):filt.remove(child)
                sub(filt,'min','#2024-01-01#');sub(filt,'max','#2026-08-01#')
        templates=list(root.find('dashboards'))
        template=next(d for d in templates if len(d.findall('.//zone[@name]'))>=6)
        ds=root.find('dashboards');ds.clear()
        specs=[]
        if book=='market_analysis':
            labels=['01 Median close price','02 Average days on market','03 Close to original list ratio',
                    '04 New listings','05 Closed sales','06 Price per square foot']
            for name,sheet in zip(labels,MARKET):
                note='Residential | Jan 2024-Aug 2026 | Price, DOM, ratio and PPSF use the central-market sample.'
                if sheet=='New listings':note+=' January 2026 listings unavailable; the gap is not zero.'
                specs.append((layout(template,name,sheet,note,[sheet],[(1500,23500,97000,75000)]),[sheet]))
            rects=[(1500+(i%2)*49000,23500+(i//2)*25000,48000,24500) for i in range(6)]
            specs.append((layout(template,'07 Market overview','Market overview - all six views',
                'Use individual dashboards for detail. Shared filters apply to all six charts. January 2026 listing data unavailable; price statistics use the central-market sample.',MARKET,rects),MARKET))
            # Remove the two abandoned custom worksheets, retaining one extra view.
            for s in list(root.find('worksheets')):
                if s.get('name') not in MARKET:root.find('worksheets').remove(s)
        else:
            names=['01 Agent rankings','02 Office rankings','03 ZIP median close price','04 ZIP homes sold','05 Office positioning']
            for name,old in zip(names,['Listing-agent leaders dashboard','Listing-office leaders dashboard',
                    'ZIP heat map - median close price dashboard','ZIP heat map - homes sold dashboard','Office positioning dashboard']):
                # Preserve the complete individual views, notes and map legends.
                d=deepcopy(next(d for d in templates if d.get('name') in [old,name]))
                d.set('name',name)
                sheets=[z.get('name') for z in d.findall('.//zone[@name]') if not z.get('type-v2')]
                specs.append((d,sheets))
            rects=[(1500,23500,48000,18500),(50500,23500,48000,18500),
                   (1500,42500,48000,18500),(50500,42500,48000,18500),
                   (1500,61500,48000,18500),(50500,61500,48000,18500),
                   (1500,80500,97000,18500)]
            specs.append((layout(template,'06 Competitive overview','Competitive overview - all five views',
                'Shared filters | Top 100 charts scroll; open individual dashboards for detail and map legends. Agents provisional; unresolved IDs excluded. ZIP maps show California candidates only.',COMP,rects),COMP))
        windows=root.find('windows')
        sheet_windows=[deepcopy(w) for w in windows if w.get('class')=='worksheet' and
                       any(s.get('name')==w.get('name') for s in root.find('worksheets'))]
        windows.clear();windows.set('source-height','32')
        for i,(d,sheets) in enumerate(specs):
            ds.append(d);windows.append(dashboard_window(d.get('name'),sheets,i==len(specs)-1))
        for w in sheet_windows:
            w.attrib.pop('maximized',None);w.set('hidden','true');windows.append(w)
        thumbnails=root.find('thumbnails')
        if thumbnails is not None:thumbnails.clear()
        for s in root.findall('worksheets/worksheet'):
            for f in s.findall('table/view/filter'):
                if not f.get('column','').startswith('[residential].'):f.set('column','[residential].'+f.get('column'))
        xml=E.tostring(root,encoding='utf-8',xml_declaration=True)
        content[book+'.twb']=xml
        with ZipFile(path,'w',ZIP_DEFLATED) as archive:
            for n,value in content.items():archive.writestr(n,value)
        final=FOLDER.parent/'simplified'
        final.mkdir(exist_ok=True)
        shutil.copy2(path,final/path.name)
        expected=7 if book=='market_analysis' else 6
        assert len(ds)==expected
        assert len(specs[-1][1])==(6 if book=='market_analysis' else 7)
        for d,_ in specs:assert len(d.findall(".//zone[@type-v2='filter']"))==5
        with ZipFile(backup/path.name) as old,ZipFile(path) as new:
            assert new.testzip() is None
            h=next(n for n in new.namelist() if n.endswith('.hyper'))
            assert old.read(h)==new.read(h)
        summary[book]={'dashboards':[d.get('name') for d,_ in specs],
                       'worksheet_count':len(root.find('worksheets')),'extract_unchanged':True,
                       'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    REPORT.mkdir(exist_ok=True)
    (REPORT/'simplified_workbooks.json').write_text(json.dumps({'backup':str(backup),'books':summary},indent=2))
    print(json.dumps(summary,indent=2))


if __name__=='__main__':run()
