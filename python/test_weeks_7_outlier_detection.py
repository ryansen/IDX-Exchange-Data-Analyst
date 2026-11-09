"""Check fixed fences, inclusive boundaries, unknowns and subset decisions."""
import unittest

import numpy as np
import pandas as pd

from weeks_7_outlier_detection import FIELDS, make_flags


def sample():
    data = pd.DataFrame({field: pd.Series([10, 11, 12, 13, 14, 15, 16, 17, 100], dtype="Float64") for field in FIELDS})
    data["DaysOnMarket"] = pd.Series(range(9), dtype="Int64")
    return data


class OutlierTests(unittest.TestCase):
    def test_quartiles_union_and_input_preservation(self):
        data = sample()
        original = data.copy(deep=True)
        flags, thresholds = make_flags(data)
        price = thresholds.set_index("field").loc["ClosePrice"]
        self.assertEqual((price.q1, price.q3, price.lower_fence, price.upper_fence), (12, 16, 6, 22))
        self.assertEqual(flags.week7_analysis_eligible_flag.sum(), 8)
        self.assertTrue(flags.loc[8, "week7_ClosePrice_iqr_high_flag"])
        self.assertEqual(flags.loc[8, "week7_filter_reason"], "iqr_outlier")
        pd.testing.assert_frame_equal(data, original)

    def test_fence_equality_is_retained_and_lower_tail_flagged(self):
        data = pd.DataFrame({f: pd.Series([4, 5, 10, 10, 10, 12, 14, 14, 20, 21], dtype="Float64") for f in FIELDS})
        flags, thresholds = make_flags(data)
        # Q1=10, Q3=14 -> inclusive [4,20].
        self.assertFalse(flags.loc[0, "week7_ClosePrice_iqr_outlier_flag"])
        self.assertFalse(flags.loc[8, "week7_ClosePrice_iqr_outlier_flag"])
        self.assertTrue(flags.loc[9, "week7_ClosePrice_iqr_high_flag"])
        data.loc[0, FIELDS] = 3
        flags, _ = make_flags(data)
        self.assertTrue(flags.loc[0, "week7_ClosePrice_iqr_low_flag"])

    def test_missing_invalid_nonfinite_and_zero_dom(self):
        data = sample()
        data.loc[0, "DaysOnMarket"] = 0
        data.loc[1, "ClosePrice"] = pd.NA
        data.loc[2, "LivingArea"] = 0
        data.loc[3, "DaysOnMarket"] = -1
        data.loc[4, "ClosePrice"] = np.inf
        data.loc[5, "LivingArea"] = -np.inf
        flags, _ = make_flags(data)
        self.assertTrue(flags.loc[0, "week7_analysis_eligible_flag"])
        self.assertTrue(flags.loc[1, "week7_ClosePrice_missing_flag"])
        self.assertFalse(flags.loc[1, "week7_ClosePrice_iqr_outlier_flag"])
        self.assertEqual(flags.loc[1, "week7_filter_reason"], "missing_required_value")
        self.assertTrue(flags.loc[2:5, "week7_any_invalid_flag"].all())
        self.assertFalse(flags.loc[1:5, "week7_analysis_eligible_flag"].any())

    def test_review_only_extreme_does_not_exclude_record(self):
        data = sample()
        data.loc[0, "PriceRatio"] = 10000
        flags, _ = make_flags(data)
        self.assertTrue(flags.loc[0, "week7_PriceRatio_iqr_outlier_flag"])
        self.assertTrue(flags.loc[0, "week7_analysis_eligible_flag"])

    def test_zero_iqr_and_all_missing_are_explicit(self):
        data = sample()
        data["ClosePrice"] = pd.Series([10] * 8 + [100], dtype="Float64")
        data["LivingArea"] = pd.Series([pd.NA] * 9, dtype="Float64")
        flags, thresholds = make_flags(data)
        self.assertFalse(thresholds.set_index("field").loc["ClosePrice", "iqr_active"])
        self.assertFalse(flags.week7_ClosePrice_iqr_outlier_flag.any())
        self.assertTrue(flags.loc[8, "week7_ClosePrice_percentile_extreme_flag"])
        self.assertTrue(flags.week7_any_missing_flag.all())
        self.assertFalse(flags.week7_analysis_eligible_flag.any())


if __name__ == "__main__":
    unittest.main()
