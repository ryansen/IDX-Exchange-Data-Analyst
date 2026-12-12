"""Identity evidence is not permission to merge similar names or guess coverage."""
import unittest

import pandas as pd

from investigate_tableau_sources import identity_map


class IdentityInvestigationTests(unittest.TestCase):
    def test_formatting_aliases_need_the_same_existing_surrogate(self):
        data = pd.DataFrame({"ListAgentID": ["a", "a", "b"],
            "ListAgentName": ["JANE Q. DOE", "JANE Q DOE", "JANE Q DOE"],
            "ListOfficeID": ["x", "x", "z"]})
        mapping, _, _ = identity_map(data)
        a = mapping.set_index("ListAgentID").loc["a"]
        self.assertEqual(a.IdentityResolutionStatus, "formatting_alias_only_same_surrogate")
        self.assertFalse(a.AgentIdentityReviewFlag)
        self.assertEqual(set(mapping.ListAgentID), {"a", "b"})

    def test_shared_email_different_names_is_unresolved(self):
        data = pd.DataFrame({"ListAgentID": ["shared", "shared"],
            "ListAgentName": ["JANE DOE", "JOHN SMITH"], "ListOfficeID": ["x", "x"]})
        mapping, _, _ = identity_map(data)
        self.assertTrue(mapping.AgentSubstantiveNameConflictFlag.iloc[0])
        self.assertTrue(mapping.AgentIdentityReviewFlag.iloc[0])

    def test_multiple_emails_same_name_office_are_not_merged(self):
        data = pd.DataFrame({"ListAgentID": ["first", "second"],
            "ListAgentName": ["JANE DOE", "JANE DOE"], "ListOfficeID": ["x", "x"]})
        mapping, _, evidence = identity_map(data)
        self.assertEqual(len(mapping), 2)
        self.assertTrue(mapping.AgentIdentitySplitRiskFlag.all())
        self.assertEqual(len(evidence), 2)

    def test_no_name_has_no_identity_clearance(self):
        data = pd.DataFrame({"ListAgentID": ["a", None],
            "ListAgentName": [None, "JANE DOE"], "ListOfficeID": ["x", "x"]})
        mapping, _, _ = identity_map(data)
        self.assertEqual(len(mapping), 1)
        self.assertTrue(mapping.AgentIdentityReviewFlag.iloc[0])


if __name__ == "__main__":
    unittest.main()
