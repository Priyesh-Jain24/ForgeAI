import unittest

from shipping import fee


class ShippingTests(unittest.TestCase):
    def test_small(self) -> None:
        self.assertEqual(fee(49), 5)

    def test_boundary(self) -> None:
        self.assertEqual(fee(50), 0)

    def test_large(self) -> None:
        self.assertEqual(fee(75), 0)
