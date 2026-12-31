"""Publish browser-searchable shards from validated identifier imports."""

import argparse
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from itertools import groupby
from pathlib import Path

from build_reference_catalog import ROOT
from import_product_identifiers import SCHEMA

RECORDS_PER_FILE = 1000
LABELS = {
    "Computing": "PC・PCパーツ",
    "Electronics": "電子機器・周辺機器",
    "Mobile": "モバイル機器・アクセサリー",
    "Camera": "カメラ・撮影機材",
    "Office": "オフィス機器",
    "Gaming": "ゲーム機・周辺機器",
}


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def base_count():
    data = json.loads((ROOT / "data.json").read_text())
    reference = json.loads((ROOT / "reference-data.json").read_text())
    catalog = json.loads((ROOT / "catalog/index.json").read_text())
    return len(data) + sum(len(group["products"]) for group in reference["groups"]) + sum(
        source["count"] for source in catalog
    )


def tokens(record):
    brand, model, gtin, source, item_id, _citation = record
    identifiers = " ".join((brand, model, gtin, gtin.lstrip("0"), item_id if source == "amazon" else ""))
    normalized = unicodedata.normalize("NFKC", identifiers).lower()
    return {word for word in re.findall(r"[^\W_]+", normalized) if len(word) >= 2}


def prefix(key):
    return "-".join(format(ord(c), "x") for c in key[:2])


def combine(connection, inputs):
    connection.executescript(SCHEMA)
    connection.execute("DELETE FROM products")
    connection.commit()
    for path in inputs:
        connection.execute("ATTACH DATABASE ? AS snapshot", (str(path.resolve()),))
        try:
            with connection:
                before = connection.total_changes
                connection.execute("""
                    INSERT OR IGNORE INTO products
                    SELECT * FROM snapshot.products
                    WHERE brand_model <> '' OR gtin <> ''
                    ORDER BY rowid
                """)
                print(path.name, f"{connection.total_changes - before:,} unique records", flush=True)
        finally:
            connection.execute("DETACH DATABASE snapshot")


def export(connection, directory, target):
    directory.mkdir(parents=True, exist_ok=True)
    for name in ("records", "lookup"):
        (directory / name).mkdir(exist_ok=True)

    connection.executescript("""
        DROP TABLE IF EXISTS postings;
        CREATE TABLE postings (prefix TEXT, term TEXT, entry INTEGER);
    """)
    previous_count = base_count()
    if target <= previous_count:
        raise ValueError("Target must exceed the existing catalogue count.")
    rows = connection.execute("""
        SELECT kind, brand, model, gtin, source, item_id, citation
        FROM (SELECT * FROM products ORDER BY rowid LIMIT ?)
        ORDER BY kind, brand COLLATE NOCASE, model COLLATE NOCASE, gtin, source, item_id
    """, (target - previous_count,))

    batch, index_batch, groups = [], [], []
    tally = Counter()
    count = 0
    for kind, group in groupby(rows, key=lambda row: row[0]):
        first = count
        for _, *record in group:
            index_batch.extend((prefix(word), word, count) for word in tokens(record))
            tally[record[3]] += 1
            batch.append(record)
            count += 1
            if len(batch) == RECORDS_PER_FILE:
                block = (count - 1) // RECORDS_PER_FILE
                write_json(directory / "records" / f"{block}.json", batch)
                batch.clear()
            if len(index_batch) >= 50000:
                connection.executemany("INSERT INTO postings VALUES (?,?,?)", index_batch)
                index_batch.clear()
        groups.append({"key": kind, "label": LABELS[kind], "start": first, "count": count - first})
        print(kind, f"{count - first:,} records indexed", flush=True)

    if not count:
        raise ValueError("No identifier records found.")
    if batch:
        write_json(directory / "records" / f"{(count - 1) // RECORDS_PER_FILE}.json", batch)
    connection.executemany("INSERT INTO postings VALUES (?,?,?)", index_batch)
    connection.commit()

    partitions = []
    postings = connection.execute("SELECT prefix, term, entry FROM postings ORDER BY prefix, term, entry")
    for key, partition in groupby(postings, key=lambda row: row[0]):
        index = {word: [row[2] for row in group]
                 for word, group in groupby(partition, key=lambda row: row[1])}
        write_json(directory / "lookup" / f"{key}.json", index)
        partitions.append(key)

    manifest = {
        "schema": 1, "base_count": previous_count, "count": count,
        "block_size": RECORDS_PER_FILE, "groups": groups, "partitions": partitions,
        "sources": dict(tally),
    }
    write_json(directory / "index.json", manifest)
    print(f"Total catalogue: {previous_count + count:,} (target {target:,})", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("database", type=Path, help="Working database for deduplication and index generation.")
    cli.add_argument("inputs", type=Path, nargs="+", help="Databases produced by import_product_identifiers.py.")
    cli.add_argument("--output", type=Path, default=ROOT / "identifiers")
    cli.add_argument("--target", type=int, default=1000000)
    args = cli.parse_args()
    with sqlite3.connect(args.database) as connection:
        combine(connection, args.inputs)
        export(connection, args.output, args.target)


if __name__ == "__main__":
    main()
