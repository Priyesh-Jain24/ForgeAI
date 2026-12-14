import unittest

from shipping import discount


class ShippingTests(unittest.TestCase):
    def test_case_0(self) -> None:
        self.assertEqual(discount(100, 25), 25)

    def test_case_1(self) -> None:
        self.assertEqual(discount(49, 10), 4)

    def test_case_2(self) -> None:
        self.assertEqual(discount(30, 0), 0)
