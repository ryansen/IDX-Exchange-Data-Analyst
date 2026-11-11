"""Verify Tableau event grain, usable measures, geography and identity rules."""
import unittest

import numpy as np
import pandas as pd

from weeks_8_10_tableau_preparation import add_dimensions, add_measures, canonical_events, postal_codes


class TableauPreparationTests(unittest.TestCase):
    def test_postal_formats_do_not_invent_digits(self):
        values = pd.Series(["90210", "90210-1234", "94513-999", "0", "6061", "907013", None], dtype="string")
        result = postal_codes(values)
        self.assertEqual(result.iloc[:3].tolist(), ["90210", "90210", "94513"])
        self.assertTrue(result.iloc[3:].isna().all())

    def test_duplicate_versions_are_not_counted_twice_and_conflicts_remain_visible(self):
        data = pd.DataFrame({"ListingKey": ["a", "a", "b", "b"], "SourceMonth": ["202401", "202402"] * 2,
            "SourceRecordNumber": [1, 2, 3, 4], "CloseDate": ["2024-01-10"] * 3 + ["2024-02-20"],
            "ClosePrice": [100, 100, 200, 250]})
        for field in ["City", "CountyOrParish", "PostalCode", "PropertySubType", "ListAgentID", "ListOfficeID"]:
            data[field] = "same"
        result, review = canonical_events(data, "Closed Sale", "CloseDate")
        self.assertEqual(len(result), 2)
        self.assertEqual(len(review), 4)
        self.assertFalse(result.loc[result.ListingKey.eq("a"), "IdentityConflictFlag"].iloc[0])
        self.assertTrue(result.loc[result.ListingKey.eq("b"), "IdentityConflictFlag"].iloc[0])
        self.assertEqual(result.SourceRecordNumber.tolist(), [2, 4])
        self.assertTrue(result.EventID.is_unique)

    def test_event_counts_volume_and_market_subset_are_separate(self):
        data = pd.DataFrame({"EventDate": pd.to_datetime(["2024-01-05"] * 4 + ["2025-01-05"]),
            "EventType": ["Closed Sale", "Closed Sale", "New Listing", "Closed Sale", "Closed Sale"],
            "IdentityConflictFlag": [False, False, False, True, False],
            "MarketAnalysisEligible": [True, False, False, True, True],
            "ClosePrice": [100, 50000000, np.nan, 400, 500],
            "DaysOnMarket": [0, 300, np.nan, 10, 20], "PriceRatio": [1, 1000000, np.nan, 1, 1],
            "PricePerSqFt": [100, 5000, np.nan, 200, 200],
            "ListAgentID": ["a"] * 5, "ListOfficeID": ["o"] * 5,
            "Latitude": [34] * 5, "Longitude": [-118] * 5})
        result = add_measures(data, pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-01"))
        self.assertEqual(result.ClosedSalesUnits.tolist(), [1, 1, 0, 0, 0])
        self.assertEqual(result.NewListingsUnits.tolist(), [0, 0, 1, 0, 0])
        self.assertEqual(result.SalesVolume.sum(), 50000100)
        self.assertEqual(result.MarketClosePrice.count(), 1)
        self.assertEqual(result.MarketCloseToOriginalListRatio.mean(), 1)
        self.assertEqual(result.MarketDaysOnMarket.iloc[0], 0)

    def test_agent_surrogates_are_stable_and_emails_are_not_exported(self):
        data = pd.DataFrame({"ListAgentEmail": [" agent@example.com ", "AGENT@example.com", None],
            "ListAgentFullName": ["Jane Doe", "Jane Doe", "Jane Doe"],
            "ListAgentFirstName": [None] * 3, "ListAgentLastName": [None] * 3,
            "City": ["Los Angeles"] * 3, "CountyOrParish": ["Los Angeles"] * 3,
            "PostalCode": ["90210"] * 3, "PropertySubType": ["Condominium"] * 3,
            "PropertyType": ["Residential"] * 3, "StateOrProvince": ["CA"] * 3,
            "ListOfficeName": ["Office A"] * 3})
        result = add_dimensions(data)
        self.assertEqual(result.ListAgentID.iloc[0], result.ListAgentID.iloc[1])
        self.assertNotEqual(result.ListAgentID.iloc[0], result.ListAgentID.iloc[2])
        self.assertEqual(result.AgentIdentityBasis.iloc[2], "name + office surrogate")
        self.assertNotIn("ListAgentEmail", result)


if __name__ == "__main__":
    unittest.main()
