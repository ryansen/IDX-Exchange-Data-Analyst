"""When authorized credentials are configured, download a NEW January candidate.

Never substitutes a candidate for historical inputs automatically. The manifest
certifies query completion, not equivalence to the historical entitlement scope.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import requests

from crmls_listed import BASE_URL, export_month, get_template_fields, get_token

ROOT = Path(__file__).resolve().parent.parent
IDENTITY_FIELDS = ["ListingKey", "ListingId", "OriginatingSystemKey", "OriginatingSystemName",
    "SourceSystemKey", "SourceSystemID", "SourceSystemName", "ListAgentKey", "ListAgentMlsId",
    "ListAgentStateLicense", "ListOfficeKey", "ListOfficeMlsId", "ListOfficeStateLicense"]


def run():
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.get(BASE_URL.rsplit("/", 1)[0] + "/$metadata", headers=headers, timeout=60)
    if response.status_code != 200:
        raise RuntimeError(f"Metadata request failed: HTTP {response.status_code}")
    xml = ET.fromstring(response.content)
    properties = set()
    for entity in xml.iter():
        if entity.tag.endswith("EntityType") and entity.get("Name") == "Property":
            properties.update(p.get("Name") for p in entity if p.tag.endswith("Property"))
    required = {"ListingKey", "ListingContractDate", "PropertyType"}
    if not required.issubset(properties):
        raise RuntimeError("Property metadata missing required fields; inspect entitlement/schema")
    fields = [field for field in dict.fromkeys(get_template_fields() + IDENTITY_FIELDS) if field in properties]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = ROOT / "csv/recovery" / stamp
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "metadata.xml").write_bytes(response.content)
    (folder / "identity_field_availability.json").write_text(json.dumps({field: field in properties for field in IDENTITY_FIELDS}, indent=2))
    export_month(2026, 1, headers, fields, folder / "CRMLSListing202601_candidate.csv")
    print("Candidate saved; reconcile MLS scope, Residential coverage and identities before promotion.")


if __name__ == "__main__":
    run()
