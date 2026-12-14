import unittest

from shipping import distinct_count


class ShippingTests(unittest.TestCase):
    def test_case_0(self) -> None:
        self.assertEqual(distinct_count([1, 2, 2]), 2)

    def test_case_1(self) -> None:
        self.assertEqual(distinct_count([]), 0)

    def test_case_2(self) -> None:
        self.assertEqual(distinct_count([9, 9, 9]), 1)
