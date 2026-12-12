"""Recheck January source lineage and reproduce the old puller's partial-save bug offline."""
import ast
from collections import Counter
from contextlib import redirect_stdout
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import Mock
import pandas as pd
from crmls_listed import month_bounds

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/january_2026_recheck'
OUT.mkdir(exist_ok=True)
CSV = ROOT / 'csv'
raw = pd.read_csv(CSV / 'CRMLSListing202601.csv', encoding='cp1252',
                  usecols=['ListingKey', 'ListingContractDate', 'PropertyType', 'MlsStatus'], dtype='string')
residential = raw[raw.PropertyType.eq('Residential')]
listed = pd.read_csv(CSV / 'CRMLSListing_Combined_Residential_202401_202608_With_MortgageRates.csv',
                     usecols=['ListingKey', 'ListingContractDate', 'SourceMonth', 'StateOrProvince'], dtype='string')
sold = pd.read_csv(CSV / 'CRMLSSold_Combined_Residential_202401_202608_With_MortgageRates.csv',
                   usecols=['ListingKey', 'ListingContractDate', 'CloseDate', 'StateOrProvince'], dtype='string')
listed['Month'] = pd.to_datetime(listed.ListingContractDate, format='mixed', utc=True, errors='coerce').dt.strftime('%Y%m')
sold['Date'] = pd.to_datetime(sold.ListingContractDate, format='mixed', utc=True, errors='coerce')
sold['Month'] = sold.Date.dt.strftime('%Y%m')
sold = sold.drop_duplicates(['Month', 'ListingKey'])
sold['Absent'] = ~sold.ListingKey.isin(listed.ListingKey)
monthly = sold[sold.Month.between('202401', '202608')].groupby('Month').agg(
    Sold_keys=('ListingKey', 'nunique'), Absent_keys=('Absent', 'sum'))
monthly['Absent_pct'] = 100 * monthly.Absent_keys / monthly.Sold_keys
monthly['Listing_rows'] = listed.groupby('Month').size()
monthly.to_csv(OUT / 'monthly_coverage.csv')
jan = listed[listed.SourceMonth.eq('202601')]
signature = lambda df: Counter(zip(df.ListingKey, df.ListingContractDate))
dates = pd.to_datetime(raw.ListingContractDate, format='mixed', utc=True, errors='coerce')
jan_sold = sold[sold.Month.eq('202601') & sold.StateOrProvince.eq('CA') &
                sold.Date.le(pd.to_datetime(sold.CloseDate, format='mixed', utc=True, errors='coerce'))]

# Execute only the committed export function, with fake HTTP responses, no token
# retrieval and no network access. The source filename and function are recorded.
legacy = subprocess.check_output(['git', 'show', 'HEAD:python/crmls_listed.py'], cwd=ROOT, text=True)
node = next(n for n in ast.parse(legacy).body if isinstance(n, ast.FunctionDef) and n.name == 'export_month')
fake_row = {'ListingKey': 'offline_example', 'ListingContractDate': '2026-01-15T00:00:00Z'}
first = Mock(status_code=200, json=lambda: {'value': [fake_row], '@odata.nextLink': 'https://example.invalid/page2'})
failed = Mock(status_code=500, text='Synthetic server failure')
http = Mock(get=Mock(side_effect=[first, failed]))
with tempfile.TemporaryDirectory(dir=OUT) as temp:
    namespace = {'Path': Path, 'OUTPUT_DIR': Path(temp), 'month_bounds': month_bounds,
                 'BASE_URL': 'https://example.invalid/Property', 'requests': http, 'csv': csv}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<legacy export only>', 'exec'), namespace)
    log = io.StringIO()
    with redirect_stdout(log):
        namespace['export_month'](2026, 1, {}, list(fake_row))
    saved = Path(temp) / 'CRMLSListing202601.csv'
    reproduction = {'network_used': False, 'http_calls_mocked': http.get.call_count,
                    'final_csv_left_after_http_500': saved.exists(),
                    'rows_left': len(pd.read_csv(saved)), 'console': log.getvalue()}
    assert reproduction['final_csv_left_after_http_500'] and reproduction['rows_left'] == 1

result = {'raw_rows': len(raw), 'raw_residential_rows': len(residential),
          'raw_sha256': hashlib.sha256((CSV / 'CRMLSListing202601.csv').read_bytes()).hexdigest(),
          'january_completion_manifest_present': (CSV / 'CRMLSListing202601.metadata.json').exists(),
          'raw_residential_equals_combined_key_date_multiset': signature(residential) == signature(jan),
          'invalid_raw_dates': int(dates.isna().sum()), 'raw_months': dates.dt.strftime('%Y%m').value_counts().to_dict(),
          'distinct_january_days': int(dates.dt.day.nunique()),
          'residential_status_counts': residential.MlsStatus.value_counts().to_dict(),
          'january_coverage': monthly.loc['202601'].to_dict(),
          'absent_ca_date_order_valid_keys': int((~jan_sold.ListingKey.isin(listed[listed.StateOrProvince.eq('CA')].ListingKey)).sum()),
          'authorized_api_key_configured': bool(os.environ.get('IDXEXCHANGE_TRESTLE_TOKEN_KEY')),
          'legacy_revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
          'legacy_failure_reproduction': reproduction,
          'conclusion': 'Gap originates in January raw input. Legacy downloader defect verified; historical cause unproven without request/page logs or a scope-matched replacement export.'}
assert result['raw_residential_equals_combined_key_date_multiset']
(OUT / 'findings.json').write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
