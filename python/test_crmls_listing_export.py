"""An interrupted or invalid export must not become a normal monthly input."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from crmls_listed import BASE_URL, export_month
import concat_mls_residential as combine


def response(rows, count=None, link=None, status=200):
    payload = {"value": rows}
    if count is not None:
        payload["@odata.count"] = count
    if link:
        payload["@odata.nextLink"] = link
    return Mock(status_code=status, json=lambda: payload)


def row(key, date="2026-01-15T00:00:00Z"):
    return {"ListingKey": key, "ListingContractDate": date}


class ListingExportTests(unittest.TestCase):
    def setUp(self):
        folder = Path(__file__).resolve().parent.parent / "reports"
        folder.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=folder)
        self.path = Path(self.temp.name) / "candidate.csv"

    def tearDown(self):
        self.temp.cleanup()

    def export(self):
        return export_month(2026, 1, {}, ["ListingKey", "ListingContractDate"], self.path)

    def test_complete_pages_count_and_manifest(self):
        pages = [response([row("a")], 2, BASE_URL + "?$skip=1"), response([row("b")])]
        with patch("crmls_listed.requests.get", side_effect=pages) as request:
            manifest = self.export()
        self.assertTrue(self.path.exists())
        self.assertEqual((manifest["rows"], manifest["pages"]), (2, 2))
        self.assertEqual(request.call_args_list[0].kwargs["params"]["$count"], "true")
        self.assertTrue(json.loads(self.path.with_suffix(".metadata.json").read_text())["complete"])

    def test_http_error_never_promotes_partial(self):
        with patch("crmls_listed.requests.get", side_effect=[response([row("a")], 2, BASE_URL+"?$skip=1"), response([], status=500)]):
            with self.assertRaises(RuntimeError):
                self.export()
        self.assertFalse(self.path.exists())
        self.assertTrue(self.path.with_suffix(".csv.part").exists())

    def test_wrong_count_duplicate_dates_and_untrusted_links_are_rejected(self):
        cases = [response([row("a")], 2), response([row("a"), row("a")], 2),
                 response([row("a", "2026-02-01T00:00:00Z")], 1),
                 response([row("a")], 2, "https://example.com/steal")]
        for number, page in enumerate(cases):
            self.path = Path(self.temp.name) / f"case{number}.csv"
            with patch("crmls_listed.requests.get", return_value=page):
                with self.assertRaises(RuntimeError):
                    self.export()
            self.assertFalse(self.path.exists())

    def test_preserves_existing_destination(self):
        self.path.write_text("original")
        with patch("crmls_listed.requests.get") as request:
            with self.assertRaises(FileExistsError):
                self.export()
        self.assertEqual(self.path.read_text(), "original")
        request.assert_not_called()

    def test_manifest_encoding_is_used_and_tampering_is_rejected(self):
        self.path = Path(self.temp.name) / "CRMLSListing202601.csv"
        entry = {**row("a"), "PropertyType": "Residential", "ListAgentFullName": "Zoë Núñez"}
        with patch("crmls_listed.requests.get", return_value=response([entry], 1)):
            export_month(2026, 1, {}, list(entry), self.path)
        with patch.object(combine, "DATA_DIR", Path(self.temp.name)):
            data, missing = combine.read_monthly_files("CRMLSListing", ["202601"])
            self.assertEqual(data.ListAgentFullName.iloc[0], "Zoë Núñez")
            self.assertFalse(missing)
            self.path.write_text("changed", encoding="utf-8")
            with self.assertRaises(ValueError):
                combine.read_monthly_files("CRMLSListing", ["202601"])


if __name__ == "__main__":
    unittest.main()
