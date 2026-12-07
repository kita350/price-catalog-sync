"""Проверка сложных случаев: python -m unittest test_compare.py"""
import unittest
from pathlib import Path
import tempfile

from compare_price import load_catalog, load_price, compare


def files(cat, price):
    d = Path(tempfile.mkdtemp())
    (d / "c.csv").write_text(cat, encoding="utf-8")
    (d / "p.csv").write_text(price, encoding="utf-8")
    return d / "c.csv", d / "p.csv"


class T(unittest.TestCase):
    def run_case(self, cat, price):
        c, p = files(cat, price)
        catalog, _ = load_catalog(c)
        pr, review, _ = load_price(p)
        return compare(catalog, pr), review

    def test_pack_to_units(self):
        res, _ = self.run_case("PBM-205;220;2\n", "PBM-205;Трос;2400;10;2\n")
        self.assertEqual(res["price_changed"], ["PBM-205 (стр.1): 220 → 240 ₽/шт"])
        self.assertEqual(res["stock_changed"], ["PBM-205 (стр.1): 2 → 20 шт"])

    def test_same_duplicate_once_after_sku_normalize(self):
        res, review = self.run_case("PBM-101;240;6\n", " pbm-101 ;Свеча;260;1;9\nPBM-101;Свеча;260;1;9\n")
        self.assertEqual(review, [])
        self.assertEqual(len(res["duplicates_merged"]), 1)
        self.assertEqual(res["stock_changed"], ["PBM-101 (стр.1,2): 6 → 9 шт"])

    def test_conflict_goes_to_review(self):
        res, review = self.run_case("PBM-310;1050;4\n", "PBM-310;Цепь;1100;1;5\nPBM-310;Цепь;1180;1;5\n")
        self.assertTrue(review[0].startswith("PBM-310: конфликтующие"))
        self.assertEqual(res["price_changed"], [])

    def test_empty_price_and_zero_pack(self):
        _, review = self.run_case("", "PBM-520;Звезда;;1;3\nPBM-820;Рычаг;300;0;3\n")
        self.assertEqual(len(review), 2)

    def test_zero_stock_unpublishable(self):
        res, _ = self.run_case("PBM-410;900;3\n", "PBM-410;Колодки;900;1;0\n")
        self.assertEqual(len(res["unpublishable"]), 1)


if __name__ == "__main__":
    unittest.main()
