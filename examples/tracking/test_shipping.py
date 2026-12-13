import unittest

from shipping import longest_delay


class ShippingTests(unittest.TestCase):
    def test_case_0(self) -> None:
        self.assertEqual(longest_delay([]), 0)

    def test_case_1(self) -> None:
        self.assertEqual(longest_delay([1, 1, 0, 1]), 2)

    def test_case_2(self) -> None:
        self.assertEqual(longest_delay([0, 1, 1, 1]), 3)
