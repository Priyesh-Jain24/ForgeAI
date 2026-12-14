import unittest

from shipping import overlap


class ShippingTests(unittest.TestCase):
    def test_case_0(self) -> None:
        self.assertEqual(overlap(1, 4, 2, 5), 2)

    def test_case_1(self) -> None:
        self.assertEqual(overlap(1, 2, 4, 5), 0)

    def test_case_2(self) -> None:
        self.assertEqual(overlap(0, 3, 3, 7), 0)
