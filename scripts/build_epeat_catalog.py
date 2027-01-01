"""Import PC-related models from the EPEAT Product Finder Excel export."""

import argparse
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from openpyxl import load_workbook

from build_catalog_extension import ROOT, canonical_brand, clean, identity
from build_compatibility_catalog import keys, read, unpack_models, write
from build_oem_configurations import brand_key, normalized_code
from import_product_identifiers import valid_gtin

FILE = "epeat-computers.json"
KINDS = {
    "Notebook": ("Computer", "ノートPC"), "Desktop": ("Computer", "デスクトップPC"),
    "Integrated Desktop Computer": ("Computer", "一体型PC"), "Workstation": ("Computer", "ワークステーション"),
    "Thin Client": ("Computer", "シンクライアント"), "Monitors": ("Monitor", "PCモニター"),
    "Tablet/Slate": ("Tablet", "タブレットPC"),
}
PLACEHOLDER = re.compile(r"\*|\[[^]]*\]|\b(?:series|models?)\s*:|\s+or\s+|;", re.I)
PRODUCT_LINK = re.compile(r"https://www\.epeat\.net/(?:v2/)?product-details/[a-f0-9]{32}")
PART_NUMBER = re.compile(r"(?=[A-Z0-9.#/_-]{4,45}$)(?=.*\d)[A-Z0-9.#/_-]+", re.I)
BARCODE_FIELDS = ("Global Trade Item Number", "Japanese Article Number",
                  "European Article Number", "Universal Product Code")


@lru_cache(maxsize=4096)
def manufacturer(value):
    value = clean(value)
    for pattern, replacement in (
        (r"^Lenovo\b", "Lenovo"), (r"^Dell\b", "Dell"), (r"^H(?:P\b|ewlett[- ]Packard\b)", "HP"),
        (r"^Acer\b", "Acer"), (r"^ASUS(?:tek)?\b", "ASUS"), (r"^Apple\b", "Apple"),
        (r"^LG\b", "LG"), (r"^Fujitsu\b", "Fujitsu"), (r"^Panasonic\b", "Panasonic"),
        (r"^Toshiba\b|^Dynabook\b", "Dynabook"), (r"^NEC\b", "NEC"),
        (r"^ViewSonic\b", "ViewSonic"), (r"^Samsung\b", "Samsung"), (r"^AOC\b", "AOC"),
    ):
        if re.search(pattern, value, re.I):
            return replacement
    return canonical_brand(value)


@lru_cache(maxsize=4096)
def maker_key(value):
    return brand_key(manufacturer(value))


def model_id(brand, value):
    return maker_key(brand), identity(manufacturer(brand), value)[1]


def export_rows(path):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in book:
            if sheet.title not in {"EPEAT 1.0", "EPEAT 2.0"}:
                continue
            rows = sheet.values
            header = next(rows, ())
            for row in rows:
                yield sheet.title, {str(key): clean(value) for key, value in zip(header, row) if value is not None}
    finally:
        book.close()


def collect(paths):
    candidates = {}
    for path in paths:
        for version, row in export_rows(path):
            kind = row.get("Product Type")
            if row.get("Product Category") != "Computers & Displays" or kind not in KINDS:
                continue
            brand = manufacturer(row.get("Manufacturer", ""))
            model, url = row.get("Product Name", ""), row.get("Product Url", "")
            status = row.get("Status")
            if not brand or status not in {"Active", "Archived"} or not PRODUCT_LINK.fullmatch(url):
                continue
            mpn = row.get("Manufacturer Part Number", "")
            if not PART_NUMBER.fullmatch(mpn):
                mpn = ""
            if not 3 <= len(model) <= 125 or PLACEHOLDER.search(model) or not re.search(r"\d", model):
                model = mpn
            if not model:
                continue
            reference = (status == "Active", version, row.get("Registered on", ""), url)
            key = model_id(brand, model)
            markets = {market.strip() for market in row.get("Registered in", "").split(",") if market.strip() not in {"", "*"}}
            codes = {barcode for field in BARCODE_FIELDS
                     for raw in re.split(r"[,;\s]+", row.get(field, "")) if (barcode := valid_gtin(raw))}
            part = {
                "model": model, "manufacturer": brand, "type": KINDS[kind][0],
                "device_type": KINDS[kind][1], "certification": version,
                "certification_status": "登録中" if status == "Active" else "アーカイブ",
                "certification_tier": row.get("EPEAT Tier", ""),
                "certified_date": row.get("Registered on", "").split(" ", 1)[0],
                "source_url": url,
            }
            if mpn and model_id(brand, mpn) != key:
                part["part_number"] = mpn
            bucket = candidates.setdefault(key, {"reference": reference, "part": part,
                                                  "markets": set(), "barcodes": set(), "keys": set()})
            if bucket["reference"][0] != reference[0] and reference[0]:
                bucket["markets"].clear()
            if reference >= bucket["reference"]:
                bucket["part"], bucket["reference"] = part, reference
            if bucket["reference"][0] == reference[0]:
                bucket["markets"].update(markets)
            bucket["barcodes"].update(codes)
            bucket["keys"].add(key)
            if mpn:
                bucket["keys"].add(model_id(brand, mpn))
    return candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path, nargs="+")
    args = parser.parse_args()
    candidates = collect(args.exports)
    if not candidates:
        raise ValueError("No computer or monitor entries in the supplied EPEAT exports")
    brands = {key[0] for key in candidates}
    folder = ROOT / "catalog"
    manifest_path = folder / "index.json"
    manifest = [source for source in read(manifest_path) if source["file"] != FILE]
    official = read(ROOT / "data.json")
    reference = read(ROOT / "reference-data.json")["groups"]
    baseline = len(official) + sum(len(group["products"]) for group in reference)
    known = set()
    known_gtins = set()

    def mark(parts):
        for part in parts:
            brand = part.get("manufacturer", "")
            if maker_key(brand) in brands:
                known.update(model_id(brand, name) for name in keys(part))

    mark(official)
    for group in reference:
        mark(group["products"])
    for source in manifest:
        parts = read(folder / source["file"])
        if len(parts) != source["count"]:
            raise ValueError(f"Count mismatch: {source['file']}")
        baseline += len(parts)
        mark(parts)
    for path in (ROOT / "identifiers/records").glob("*.json"):
        for maker, model, gtin, *_ in read(path):
            if maker_key(maker) in brands:
                known.add(model_id(maker, model))
                if gtin := valid_gtin(gtin):
                    known_gtins.add(gtin)

    configs = ROOT / "configurations"
    for entry in read(configs / "index.json")["families"]:
        for model, *_ in unpack_models(read(configs / (entry["key"] + ".json"))):
            known.add(("lenovo", model.casefold()))
    for entry in read(configs / "oem-index.json")["families"]:
        maker = entry["key"].removeprefix("OEM_").lower()
        for model, *_ in read(configs / (entry["key"] + ".json")):
            known.add((maker, normalized_code(model).casefold()))

    installed = folder / FILE
    previous = {model_id(part["manufacturer"], part["model"]) for part in read(installed)} if installed.exists() else set()
    products = []
    # When a new registration shares a GTIN with an already published model, preserve the established card.
    for key, item in sorted(candidates.items(), key=lambda pair:
                            (pair[0] not in previous, not pair[1]["reference"][0], pair[0])):
        if not key[1] or item["keys"] & known or item["barcodes"] & known_gtins:
            continue
        part = item["part"]
        if item["markets"]:
            part["registered_markets"] = sorted(item["markets"])
        products.append({field: value for field, value in part.items() if value})
        known.update(item["keys"])
        known_gtins.update(item["barcodes"])
    products.sort(key=lambda part: (part["manufacturer"].casefold(), part["model"].casefold()))
    (folder / FILE).write_text("[\n" + ",\n".join(
        json.dumps(part, ensure_ascii=False, separators=(",", ":")) for part in products
    ) + "\n]\n")
    manifest.append(dict(file=FILE, name="EPEAT Registry", kind="official", count=len(products)))
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    identifier_path = ROOT / "identifiers/index.json"
    counts = read(identifier_path)
    counts["base_count"] = baseline + len(products)
    write(identifier_path, counts)
    print(f"EPEAT: {len(products):,} new records of {len(candidates):,} model/brand pairs")
    print(dict(Counter(row["certification_status"] for row in products)))


if __name__ == "__main__":
    main()
