import csv
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests


BASE_URL = "https://api-trestle.corelogic.com/trestle/odata/Property"
AUTH_ENDPOINT = "https://idxexchange.com/internal-api/trestle_token.php"
AUTH_KEY_ENV = "IDXEXCHANGE_TRESTLE_TOKEN_KEY"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "csv"
TEMPLATE_FILE = OUTPUT_DIR / "CRMLSListing202604.csv"

# Missing listing months needed for the 202401-202608 combined dataset.
MONTHS_TO_EXPORT = [
    (2026, 5),
    (2026, 6),
    (2026, 7),
    (2026, 8),
]


def get_token():
    auth_key = os.environ.get(AUTH_KEY_ENV)
    if not auth_key:
        raise RuntimeError(f"Set {AUTH_KEY_ENV} in your local environment before exporting.")

    for attempt in range(1, 4):
        try:
            response = requests.get(AUTH_ENDPOINT, params={"key": auth_key}, timeout=30)
        except requests.RequestException:
            raise RuntimeError("Token request failed; credential details omitted") from None
        if response.status_code == 429 and attempt < 3:
            time.sleep(60)
            continue
        if response.status_code != 200:
            raise RuntimeError(f"Token request failed: HTTP {response.status_code}")
        token = response.json().get("access_token")
        if not token:
            raise RuntimeError("Error retrieving token: access_token not found")
        return token
    raise RuntimeError("Unable to retrieve token")


def get_template_fields():
    with open(TEMPLATE_FILE, newline="", encoding="cp1252", errors="replace") as file:
        return next(csv.reader(file))


def month_bounds(year, month):
    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)
    return start, end


def export_month(year, month, headers, fieldnames, output_file=None):
    """Save only a complete, count-checked export; never overwrite a source file."""
    start, end = month_bounds(year, month)
    month_key = f"{year}{month:02d}"
    output_file = Path(output_file) if output_file else OUTPUT_DIR / f"CRMLSListing{month_key}.csv"
    if output_file.exists() or output_file.with_suffix(".metadata.json").exists():
        raise FileExistsError("Export destination already exists; choose a new candidate filename")
    output_file.parent.mkdir(parents=True, exist_ok=True)
    partial = output_file.with_suffix(output_file.suffix + ".part")

    selected_fields = list(dict.fromkeys(fieldnames))
    params = {
        "$select": ",".join(selected_fields),
        "$filter": (
            "ListingContractDate ge "
            f"{start.isoformat(timespec='milliseconds')}Z and "
            "ListingContractDate lt "
            f"{end.isoformat(timespec='milliseconds')}Z"
        ),
        "$top": 1000,
        "$count": "true",
        "$orderby": "ListingKey asc",
    }

    total_records, pages, expected = 0, 0, None
    keys, visited = set(), set()
    request_url = BASE_URL
    # The partial file is never a normal monthly input to concatenation.
    with open(partial, mode="x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()

        while True:
            if request_url in visited:
                raise RuntimeError("Repeated pagination link; export left as .part")
            visited.add(request_url)
            response = requests.get(
                request_url,
                params=params,
                headers=headers,
                timeout=60,
            )
            if response.status_code != 200:
                raise RuntimeError(f"Export failed: HTTP {response.status_code}; candidate not promoted")

            data = response.json()
            pages += 1
            if expected is None:
                expected = data.get("@odata.count")
                if type(expected) is not int or expected < 0:
                    raise RuntimeError("Missing valid @odata.count; candidate not promoted")
            elif "@odata.count" in data and data["@odata.count"] != expected:
                raise RuntimeError("API count changed during pagination; retry a new snapshot")
            observations = data.get("value", [])
            for row in observations:
                key = row.get("ListingKey")
                if not key or key in keys:
                    raise RuntimeError("Missing or duplicate ListingKey in export")
                keys.add(key)
                stamp = datetime.fromisoformat(row["ListingContractDate"].replace("Z", "+00:00"))
                if not start.replace(tzinfo=timezone.utc) <= stamp < end.replace(tzinfo=timezone.utc):
                    raise RuntimeError("API returned a record outside the requested UTC month")
            writer.writerows(observations)
            total_records += len(observations)

            next_link = data.get("@odata.nextLink")
            if not next_link:
                break

            next_url = urljoin(BASE_URL, next_link)
            if urlparse(next_url).scheme != "https" or urlparse(next_url).netloc != urlparse(BASE_URL).netloc or urlparse(next_url).path != "/trestle/odata/Property":
                raise RuntimeError("Unexpected pagination origin/path; credentials not forwarded")
            request_url = next_url
            params = None
    if total_records != expected:
        raise RuntimeError(f"Count mismatch: received {total_records}, expected {expected}; candidate not promoted")
    if output_file.exists():
        raise FileExistsError("Destination appeared during export; candidate not promoted")
    partial.replace(output_file)
    manifest = {"year_month": month_key, "api_count": expected, "rows": total_records,
        "pages": pages, "unique_listing_keys": len(keys), "fields": selected_fields,
        "downloaded_utc": datetime.now(timezone.utc).isoformat(), "complete": True, "encoding": "utf-8",
        "sha256": hashlib.sha256(output_file.read_bytes()).hexdigest()}
    output_file.with_suffix(".metadata.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Total {total_records} records exported to {output_file}")
    return manifest


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = get_template_fields()
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}

    for year, month in MONTHS_TO_EXPORT:
        export_month(year, month, headers, fieldnames)


if __name__ == "__main__":
    main()
