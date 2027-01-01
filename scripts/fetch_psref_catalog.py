"""Retrieve PC families and the relevant columns of Lenovo's public PSREF Excel exports."""

import argparse
import gzip
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
from pathlib import Path
from time import time
from urllib.parse import urlencode
from zipfile import BadZipFile, ZipFile

from lxml import etree

from build_catalog_extension import clean

PSREF_EXPORT = "https://psref.lenovo.com/api/search/DefinitionFilterAndSearch/ShowModelExcelExport"
PSREF_TREE = "https://psref.lenovo.com/api/ph/ProductCategoryTree"
PC_CLASSES = {"Laptops", "Desktops & AIOs", "Workstations"}
PORTABLE_CLASSES = {"Tablets"}
KEY = re.compile(r"[A-Za-z0-9_]+")
CELL_REF = re.compile(r"[A-Z]+")
COLUMNS = ("Model", "Processor", "Memory", "Storage", "Product", "Country/Region", "EAN / UPC / JAN")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
DRIVE_COLUMNS = ("PCIe NVMe Drive", "M.2 SSD Drive", "SATA/SAS Drive")
EMPTY_DRIVE = {"", "-", "none", "n/a"}


def storage_columns(header):
    return ("Storage",) if "Storage" in header else tuple(name for name in DRIVE_COLUMNS if name in header)


def combine_drives(values):
    return " + ".join(value for raw in values if (value := clean(raw)).casefold() not in EMPTY_DRIVE)



def pc_families(tree, classes=PC_CLASSES):
    families = {}
    for category in tree["data"]["ProductClassificationList"]:
        if category["ClassificationName"] not in classes:
            continue
        for line in category["ProductLineList"]:
            for series in line["ProductSeriesList"]:
                for item in series["ProductList"]:
                    key, model = item["ProductKey"], clean(item["ProductName"])
                    if KEY.fullmatch(key) and model:
                        families[key] = {
                            "name": model, "line": clean(line["ProductLine"]),
                            "classification": category["ClassificationName"],
                        }
    if not families:
        raise ValueError("No PC families in the PSREF product tree")
    return families


def fetch(url, limit):
    response = subprocess.run(
        ["curl", "--compressed", "--fail", "--silent", "--show-error", "--max-time", "45",
         "--max-filesize", str(limit), url], capture_output=True
    )
    if response.returncode:
        raise ValueError(response.stderr.decode(errors="replace").strip() or "Download failed")
    if len(response.stdout) > limit:
        raise ValueError("Response exceeds size limit")
    return response.stdout


def cell_value(cell, shared):
    cell_type = cell.get("t")
    value = cell.findtext(NS + "v", "")
    if cell_type == "s" and value:
        return shared[int(value)]
    if cell_type == "inlineStr":
        return "".join(cell.itertext())
    return value


def project_xlsx(content):
    """Select columns from the first sheet without materializing the whole workbook."""
    with ZipFile(BytesIO(content)) as book:
        if book.getinfo("xl/worksheets/sheet1.xml").file_size > 350 * 1024 * 1024:
            raise ValueError("Uncompressed worksheet exceeds size limit")
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = etree.fromstring(book.read("xl/sharedStrings.xml"),
                                      parser=etree.XMLParser(resolve_entities=False, no_network=True))
            shared = ["".join(item.itertext()) for item in strings.iterchildren(NS + "si")]
        with book.open("xl/worksheets/sheet1.xml") as sheet:
            wanted = None
            for _, row in etree.iterparse(sheet, events=("end",), tag=NS + "row",
                                          resolve_entities=False, no_network=True):
                if wanted is None:
                    header = {cell_value(cell, shared).strip(): CELL_REF.match(cell.get("r", ""))[0]
                              for cell in row.iterchildren(NS + "c") if CELL_REF.match(cell.get("r", ""))}
                    drives = storage_columns(header)
                    if not {"Model", "Processor", "Memory", "Product"} <= header.keys() or not drives:
                        raise ValueError("Expected model specification columns are absent")
                    wanted = {header[label]: index for index, label in enumerate(COLUMNS)
                              if label in header and label != "Storage"}
                    drive_positions = {header[label]: index for index, label in enumerate(drives)}
                else:
                    projected = [""] * len(COLUMNS)
                    drive_values = [""] * len(drives)
                    for cell in row.iterchildren(NS + "c"):
                        column = cell.get("r", "").rstrip("0123456789")
                        if column in wanted:
                            projected[wanted[column]] = cell_value(cell, shared)
                        elif column in drive_positions:
                            drive_values[drive_positions[column]] = cell_value(cell, shared)
                    projected[3] = combine_drives(drive_values)
                    if projected[0]:
                        yield projected
                row.clear()
                while row.getprevious() is not None:
                    del row.getparent()[0]


def download_family(directory, key):
    path = directory / "model-columns" / (key + ".json.gz")
    if path.exists() or (directory / "models" / (key + ".xlsx")).exists():
        return "cached", 0
    params = urlencode({
        "pageindex": 1, "pagesize": 30, "product_key": key, "filter": "[]", "search": "",
        "search_rule": 1, "orderby": "", "In_positive_or_reverse_order": 0,
        "filter_option": "", "mt": "", "vertical": "true", "t": int(time() * 1000),
    })
    try:
        rows = list(project_xlsx(fetch(PSREF_EXPORT + "?" + params, 32 * 1024 * 1024)))
    except (ValueError, BadZipFile, KeyError, IndexError, etree.XMLSyntaxError) as error:
        return str(error), 0
    if not rows:
        return "empty export", 0
    pending = path.with_suffix(".pending")
    with gzip.open(pending, "wt", encoding="utf-8") as stream:
        json.dump(rows, stream, ensure_ascii=False, separators=(",", ":"))
    pending.replace(path)
    return "ok", len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    parser.add_argument("--family", action="append", default=[])
    parser.add_argument("--tablets", action="store_true", help="download tablet families only")
    args = parser.parse_args()
    directory = args.snapshots
    (directory / "model-columns").mkdir(exist_ok=True, parents=True)
    tree = directory / "psref-families.json"
    if not tree.exists():
        raw = fetch(PSREF_TREE, 2_000_000)
        pc_families(json.loads(raw))
        tree.write_bytes(raw)
    families = pc_families(json.loads(tree.read_text()), PORTABLE_CLASSES if args.tablets else PC_CLASSES)
    selected = [key for key in families if not args.family or key in args.family]
    done = total_rows = available = 0
    with ThreadPoolExecutor(max_workers=7) as pool:
        jobs = {pool.submit(download_family, directory, key): key for key in selected}
        for job in as_completed(jobs):
            done += 1
            status, rows = job.result()
            if status in {"ok", "cached"}:
                available += 1
                total_rows += rows
            else:
                print(f"{jobs[job]}: {status}", flush=True)
            if done % 30 == 0:
                print(f"{done}/{len(jobs)} exports checked, {available} available, {total_rows:,} new raw rows", flush=True)
    print(f"{available}/{len(selected)} exports available, {total_rows:,} new raw rows")


if __name__ == "__main__":
    main()
