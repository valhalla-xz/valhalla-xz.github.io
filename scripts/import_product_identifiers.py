"""Collect traceable product identifiers from catalogue snapshots without importing descriptions."""

import argparse
import gzip
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from html import unescape
from itertools import islice
from pathlib import Path

from build_catalog_extension import canonical_brand, identity
from build_reference_catalog import ROOT

WDC_TYPES = {
    "Computers_and_Accessories": "Computing",
    "Other_Electronics": "Electronics",
    "Cellphones_and_Accessories": "Mobile",
    "Camera_and_Photo": "Camera",
    "Office_Products": "Office",
    "Video_Games": "Gaming",
}
PRODUCT_TERMS = {
    "Computing": r"laptop|notebook|chromebook|desktop|computer|pc|mini pc|thin client|tablet|server|motherboard"
                 r"|processor|graphics card|gpu|ram|ddr\d|ssd|hard drive|power supply|heatsink|cpu cooler"
                 r"|keyboard|mouse|monitor|toner|printer|scanner|dock|hub|cable|adapter|case|headset|switch|router",
    "Electronics": r"adapter|cable|charger|power bank|battery|converter|splitter|receiver|amplifier|headphone"
                   r"|earphone|earbud|headset|soundbar|speaker|microphone|monitor|projector|tv|television"
                   r"|remote|radio|console|media player|access point|router|switch|repeater|modem|camera"
                   r"|computer|card reader|usb|ethernet|antenna|ups|ssd|flash drive",
    "Mobile": r"phone|smartphone|iphone|android|galaxy|pixel|mobile|tablet|ipad|case|charger|cable"
              r"|screen protector|stylus|adapter|power bank|car mount|cradle|headset",
    "Camera": r"digital camera|camera lens|camcorder|camera body|camera|tripod|monopod|sd card|flash"
              r"|lens cap|lens hood|teleconverter|camera battery|camera mount|gimbal",
    "Office": r"printer|plotter|scanner|toner|ink cartridge|cartridge|label maker|label printer|projector|shredder",
    "Gaming": r"console|controller|gamepad|gaming headset|joystick|racing wheel|capture card|charging dock",
}
TERM_MATCH = {kind: re.compile(r"\b(?:" + pattern + r")s?\b", re.I) for kind, pattern in PRODUCT_TERMS.items()}
NON_HARDWARE = re.compile(r"\b(?:clipart|wallpaper|vector image|stock photo|royalty free|ebook|"
                          r"windows license|download code|digital download|wordpress theme|manual only|"
                          r"refurbished|pre-owned|open box|wholesale lot)\b", re.I)
PLACEHOLDERS = {"-", "na", "n/a", "none", "null", "unknown", "not applicable", "generic", "unbranded", "other"}
MODEL_CODE = re.compile(r"^[\w][\w ./+#-]{1,63}$", re.UNICODE)
def short_text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unescape(value).split()).strip(' "\'')


def brand_name(value):
    value = short_text(value)
    if (len(value) > 70 or value.casefold() in PLACEHOLDERS or "://" in value
            or not any(char.isalnum() for char in value)):
        return ""
    return canonical_brand(value)


def model_code(value):
    value = short_text(value)
    if (not MODEL_CODE.fullmatch(value) or value.casefold() in PLACEHOLDERS
            or not re.search(r"\d", value) or re.fullmatch(r"\d[.]\d", value)):
        return ""
    return value


def valid_gtin(value):
    if not re.fullmatch(r"(?:\d{8}|\d{12,14})", value) or len(set(value)) == 1:
        return ""
    check = sum(int(char) * (3 if index % 2 else 1)
                for index, char in enumerate(reversed(value)))
    return value.zfill(14) if check % 10 == 0 else ""


def listing_kind(category, title):
    kind = WDC_TYPES.get(category)
    if not kind or not TERM_MATCH[kind].search(title) or NON_HARDWARE.search(title):
        return ""
    return kind


def wdc_product(row):
    title = short_text(row.get("title"))
    kind = listing_kind(row.get("category"), title)
    if not kind:
        return None
    brand = brand_name(row.get("brand"))
    codes = {}
    for node in row.get("identifiers") or []:
        for field, raw in node.items():
            # WDC stores values as a bracketed list. Multiple values for the
            # same identifier are ambiguous for identifying a single model.
            value = short_text(raw).strip("[] ")
            if "," not in value:
                codes[field.rsplit("/", 1)[-1].casefold()] = value
    gtin = next((valid_gtin(code) for field, code in codes.items()
                 if field in {"gtin", "gtin8", "gtin12", "gtin13", "gtin14", "ean", "upc"}
                 and valid_gtin(code)), "")
    model = model_code(codes.get("mpn"))
    if not (gtin or (brand and model)):
        return None
    cluster, offer = row.get("cluster_id"), row.get("id")
    if not isinstance(cluster, int) or not isinstance(offer, int) or cluster < 0 or offer < 0:
        return None
    return ("wdc", str(cluster), str(offer), kind, brand, model, gtin)


def amazon_category(categories, title):
    labels = " ".join(str(value).casefold() for value in categories)
    if re.search(r"clothing|fashion|apparel|jewelry|cosmetics|health & personal|furniture", labels):
        return ""
    if re.search(r"computer|tablet|laptops", labels):
        category = "Computers_and_Accessories"
    elif re.search(r"camera|photo", labels):
        category = "Camera_and_Photo"
    elif re.search(r"cell phone|mobile phones", labels):
        category = "Cellphones_and_Accessories"
    elif re.search(r"printer|scanner|office electronics|ink & toner", labels):
        category = "Office_Products"
    elif re.search(r"video game|gaming", labels):
        category = "Video_Games"
    else:
        category = "Other_Electronics"
    return listing_kind(category, title)


def amazon_product(row):
    asin = row.get("parent_asin")
    info = row.get("details") or {}
    if not isinstance(asin, str) or not re.fullmatch(r"[A-Z0-9]{10}", asin) or not isinstance(info, dict):
        return None
    title = short_text(row.get("title"))
    kind = amazon_category(row.get("categories") or [], title)
    if not kind:
        return None
    brand = brand_name(info.get("Brand") or info.get("Manufacturer"))
    model = ""
    for key in ("Item model number", "Model Number", "Part Number", "Model"):
        model = model_code(info.get(key))
        if model:
            break
    gtin = next((valid_gtin(short_text(info[key])) for key in ("UPC", "EAN", "GTIN")
                 if key in info and valid_gtin(short_text(info[key]))), "")
    if not (gtin or (brand and model)):
        return None
    return ("amazon", asin, asin, kind, brand, model, gtin)


SCHEMA = """
CREATE TABLE IF NOT EXISTS existing (key TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS products (
    source TEXT NOT NULL, item_id TEXT NOT NULL, citation TEXT NOT NULL,
    kind TEXT NOT NULL, brand TEXT NOT NULL, model TEXT NOT NULL, gtin TEXT NOT NULL,
    brand_model TEXT NOT NULL,
    UNIQUE (source, item_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS unique_brand_model ON products (brand_model) WHERE brand_model <> '';
CREATE UNIQUE INDEX IF NOT EXISTS unique_gtin ON products (gtin) WHERE gtin <> '';
"""


def record_identity(brand, model):
    if not brand or not model:
        return ""
    maker, code = identity(brand, model)
    return f"{maker}/{code}" if maker and code else ""


def initialize(connection):
    connection.executescript(SCHEMA)
    if connection.execute("SELECT 1 FROM existing LIMIT 1").fetchone():
        return
    official = json.loads((ROOT / "data.json").read_text())
    reference = json.loads((ROOT / "reference-data.json").read_text())
    extension = json.loads((ROOT / "catalog/index.json").read_text())
    records = official + [part for group in reference["groups"] for part in group["products"]]
    for source in extension:
        records.extend(json.loads((ROOT / "catalog" / source["file"]).read_text()))
    rows = set()
    for part in records:
        for key in ("model", "part_number"):
            value = record_identity(part.get("manufacturer"), part.get(key))
            if value:
                rows.add((value,))
    connection.executemany("INSERT OR IGNORE INTO existing VALUES (?)", rows)
    connection.commit()


def ingest(connection, stream, source, limit=None):
    parser = {"wdc": wdc_product, "amazon": amazon_product}[source]
    inserted, categories = 0, Counter()
    batch = []
    for index, line in enumerate(islice(stream, limit), 1):
        part = parser(json.loads(line))
        if part:
            batch.append((*part, record_identity(part[4], part[5])))
            categories[part[3]] += 1
        if len(batch) >= 5000:
            inserted += flush(connection, batch)
            batch.clear()
        if index % 1000000 == 0:
            print(f"{source}: {index:,} examined; {inserted:,} added", flush=True)
    inserted += flush(connection, batch)
    print(f"{source}: {inserted:,} added; candidates by category {dict(categories)}", flush=True)


def flush(connection, batch):
    before = connection.total_changes
    with connection:
        connection.executemany(
            """INSERT OR IGNORE INTO products
               SELECT ?, ?, ?, ?, ?, ?, ?, ?
               WHERE NOT EXISTS (SELECT 1 FROM existing WHERE key = ?)""",
            ((*row, row[-1]) for row in batch),
        )
    return connection.total_changes - before


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("database", type=Path)
    cli.add_argument("source", choices=("wdc", "amazon"))
    cli.add_argument("snapshot", help="Path to a gzip JSONL snapshot, or - for stdin.")
    cli.add_argument("--lines", type=int, help="Optional sample size for source assessment.")
    args = cli.parse_args()
    with sqlite3.connect(args.database) as connection:
        initialize(connection)
        if args.snapshot == "-":
            with gzip.GzipFile(fileobj=sys.stdin.buffer) as stream:
                ingest(connection, stream, args.source, args.lines)
        else:
            with gzip.open(args.snapshot, "rb") as stream:
                ingest(connection, stream, args.source, args.lines)
        count = connection.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        print(f"Distinct identifier records: {count:,}")


if __name__ == "__main__":
    main()
