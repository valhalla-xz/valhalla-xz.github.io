"""Download public ASUS, MSI and Lenovo snapshots used by the compatibility import."""

import argparse
import re
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
from pathlib import Path
from time import time
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from build_catalog_extension import ROOT
from build_compatibility_catalog import read, write

FAMILIES = re.compile(
    r"^ThinkPad_(?:(?:T14s?|E14|L14|P14s)_Gen_[45678]_|X1_Carbon_Gen_1[34]|P1_Gen_[6789])"
    r"|^ThinkCentre_M(?:70q|75q|90q)|^ThinkStation_P(?:3_|5|7)"
    r"|^Legion_(?:Pro_5_(?:16IRX9|16IRX10|16AFR10)|5_(?:15APH9|15IRX9|16IAX10))"
    r"|^Yoga_(?:7_2_in_1|Slim_7_14I(?:MH9|LL1[01]))"
)
ASUS_TABS = {"cpu": "helpdesk_cpu/", "qvl": "helpdesk_qvl_memory/", "tech": "techspec/"}
PSREF_EXPORT = "https://psref.lenovo.com/api/search/DefinitionFilterAndSearch/ShowModelExcelExport"


def motherboard_sources():
    for part in read(ROOT / "data.json"):
        if part["type"] != "Motherboard":
            continue
        source = part["source_url"]
        url = urlsplit(source)
        ref = sha1(source.encode()).hexdigest()[:12]
        if part["manufacturer"] == "ASUS" and url.netloc == "www.asus.com":
            base = re.sub(r"/(?:techspec|helpdesk_cpu|specifications)/?$", "/", url.path, flags=re.I)
            if "/motherboard/" not in base.lower() and "/motherboards/" not in base.lower():
                continue
            for area, tab in ASUS_TABS.items():
                yield f"asus-{ref}-{area}.html", urlunsplit(url._replace(
                    path=base.rstrip("/") + "/" + tab, query="", fragment=""
                ))
        elif part["manufacturer"] == "MSI" and url.netloc == "www.msi.com" and url.path.endswith("/Specification"):
            yield f"msi-{ref}-tech.html", source


def configuration_sources(selected):
    for part in read(ROOT / "catalog/pc-lenovo.json"):
        if part["type"] != "Computer":
            continue
        key = part["source_url"].rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9_]+", key):
            continue
        if (selected and key not in selected) or (not selected and not FAMILIES.match(key)):
            continue
        query = urlencode({
            "pageindex": 1, "pagesize": 30, "product_key": key, "filter": "[]", "search": "",
            "search_rule": 1, "orderby": "", "In_positive_or_reverse_order": 0,
            "filter_option": "", "mt": "", "vertical": "true", "t": int(time() * 1000),
        })
        yield key + ".xlsx", PSREF_EXPORT + "?" + query


def download(job):
    path, url = job
    if path.exists() or path.with_suffix(path.suffix + ".gz").exists():
        return None

    limit = 15 * 1024 * 1024
    try:
        request = Request(url, headers={"User-Agent": "UNKO PC catalog importer"})
        with urlopen(request, timeout=30) as response:
            content = response.read(limit + 1)
    except (URLError, TimeoutError, OSError) as error:
        return f"{path.name}: {error}"
    if not 300 < len(content) <= limit or (path.suffix == ".xlsx" and not content.startswith(b"PK\x03\x04")):
        return f"{path.name}: unexpected format or size"
    path.write_bytes(content)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    parser.add_argument("--only", choices=("boards", "configurations"))
    parser.add_argument("--family", action="append", default=[], help="PSREF product key, repeat for multiple families")
    args = parser.parse_args()
    jobs = []
    if args.only != "configurations":
        docs = args.snapshots / "docs"
        docs.mkdir(exist_ok=True, parents=True)
        pages = dict(motherboard_sources())
        write(args.snapshots / "requests.json", pages)
        jobs.extend((docs / name, url) for name, url in pages.items())
    if args.only != "boards":
        books = args.snapshots / "models"
        books.mkdir(exist_ok=True, parents=True)
        jobs.extend((books / name, url) for name, url in configuration_sources(args.family))
    with ThreadPoolExecutor(max_workers=4) as pool:
        failures = 0
        for result in pool.map(download, jobs):
            if result:
                failures += 1
                print(result, flush=True)
    print(f"{len(jobs) - failures}/{len(jobs)} snapshots available.")


if __name__ == "__main__":
    main()
