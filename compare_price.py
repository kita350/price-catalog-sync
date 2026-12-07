"""Сравнение каталога с прайсом поставщика.

Запуск:  python compare_price.py catalog.csv price.csv [--json result.json]
catalog.csv: артикул;цена за штуку;остаток в штуках
price.csv:   артикул;название;цена упаковки;штук в упаковке;остаток упаковок
Файлы без заголовка, разделитель «;», кодировка UTF-8.
"""
import argparse
import csv
import json
from decimal import Decimal, InvalidOperation


def norm_sku(raw):
    return raw.strip().upper()


def to_dec(raw):
    raw = (raw or "").strip().replace(",", ".")
    if raw == "":
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        return "bad"


def fmt(d):
    if d is None:
        return "—"
    d = d.quantize(Decimal("0.01"))
    return format(d.to_integral(), "f") if d == d.to_integral() else format(d, "f")


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.reader(f, delimiter=";"), start=1):
            if row and any(c.strip() for c in row):
                yield n, row


def load_catalog(path):
    catalog, errors = {}, []
    for n, row in read_rows(path):
        if len(row) < 3:
            errors.append(f"каталог стр.{n}: мало полей: {';'.join(row)}")
            continue
        sku = norm_sku(row[0])
        price, stock = to_dec(row[1]), to_dec(row[2])
        if price in (None, "bad") or stock in (None, "bad"):
            errors.append(f"каталог стр.{n} {sku}: нечитаемая цена/остаток: {';'.join(row)}")
            continue
        catalog[sku] = {"price": price, "stock": stock, "line": n}
    return catalog, errors


def load_price(path):
    """Возвращает (позиции по артикулу, на проверку, ошибки)."""
    by_sku, review, errors = {}, [], []
    for n, row in read_rows(path):
        src = f"прайс стр.{n}: {';'.join(row)}"
        if len(row) < 5:
            errors.append(f"{src} — мало полей")
            continue
        sku = norm_sku(row[0])
        name = row[1].strip()
        pack_price, pack_qty, packs = to_dec(row[2]), to_dec(row[3]), to_dec(row[4])
        problems = []
        if pack_price is None:
            problems.append("пустая цена")
        elif pack_price == "bad" or pack_price < 0:
            problems.append("нечитаемая цена")
        if pack_qty in (None, "bad") or pack_qty == 0:
            problems.append("штук в упаковке = 0/пусто")
        if packs in (None, "bad") or (packs != "bad" and packs is not None and packs < 0):
            problems.append("нечитаемый остаток")
        item = {"sku": sku, "name": name, "lines": [n], "src": [src], "problems": problems}
        if not problems:
            item["unit_price"] = pack_price / pack_qty
            item["unit_stock"] = packs * pack_qty
        key = (sku, name, row[2].strip(), row[3].strip(), row[4].strip())
        prev = by_sku.get(sku)
        if prev is None:
            item["key"] = key
            by_sku[sku] = item
        elif prev.get("key") == key:          # одинаковый дубль — учитываем один раз
            prev["lines"].append(n)
            prev["src"].append(src)
            prev.setdefault("dups", []).append(n)
        else:                                  # конфликтующий дубль — на проверку
            prev.setdefault("conflict", []).append(src)
            prev["key"] = None
    for sku, item in list(by_sku.items()):
        if item.get("conflict"):
            review.append(f"{sku}: конфликтующие строки — " + " | ".join(item["src"] + item["conflict"]))
            del by_sku[sku]
        elif item["problems"]:
            review.append(f"{sku}: {', '.join(item['problems'])} — " + " | ".join(item["src"]))
            del by_sku[sku]
    return by_sku, review, errors


def compare(catalog, price):
    res = {"new": [], "price_changed": [], "stock_changed": [], "unchanged": [],
           "not_in_price": [], "unpublishable": [], "duplicates_merged": []}
    for sku, it in sorted(price.items()):
        lines = ",".join(map(str, it["lines"]))
        p, s = it["unit_price"], it["unit_stock"]
        if it.get("dups"):
            res["duplicates_merged"].append(f"{sku}: строки {lines} одинаковые, учтены один раз")
        if s == 0:
            res["unpublishable"].append(f"{sku} (стр.{lines}): остаток 0 — не публиковать")
        old = catalog.get(sku)
        if old is None:
            res["new"].append(f"{sku} {it['name']} (стр.{lines}): цена {fmt(p)} ₽/шт, остаток {fmt(s)} шт")
            continue
        changed = False
        if p != old["price"]:
            res["price_changed"].append(f"{sku} (стр.{lines}): {fmt(old['price'])} → {fmt(p)} ₽/шт")
            changed = True
        if s != old["stock"]:
            res["stock_changed"].append(f"{sku} (стр.{lines}): {fmt(old['stock'])} → {fmt(s)} шт")
            changed = True
        if not changed:
            res["unchanged"].append(f"{sku} (стр.{lines}): {fmt(p)} ₽/шт, {fmt(s)} шт")
    return res


TITLES = [("new", "Новые позиции"), ("price_changed", "Изменилась цена"),
          ("stock_changed", "Изменилось наличие"), ("unchanged", "Без изменений"),
          ("unpublishable", "Недоступно для публикации"),
          ("duplicates_merged", "Одинаковые дубли (учтены один раз)"),
          ("review", "На проверку"), ("not_in_price", "Есть в каталоге, нет в прайсе"),
          ("errors", "Ошибки чтения")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("catalog")
    ap.add_argument("price")
    ap.add_argument("--json")
    a = ap.parse_args()
    catalog, cat_err = load_catalog(a.catalog)
    price, review, price_err = load_price(a.price)
    res = compare(catalog, price)
    reviewed = {r.split(":")[0] for r in review}
    res["not_in_price"] = [f"{s} (каталог стр.{c['line']})" for s, c in sorted(catalog.items())
                           if s not in price and s not in reviewed]
    res["review"] = review
    res["errors"] = cat_err + price_err
    for key, title in TITLES:
        print(f"\n== {title}: {len(res[key])}")
        for line in res[key]:
            print("  - " + line)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
