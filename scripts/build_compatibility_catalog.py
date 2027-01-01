"""Import manufacturer compatibility tables and PSREF machine types.

Input snapshots and regeneration instructions are in catalog/COMPATIBILITY-SOURCES.md.
"""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from hashlib import sha1
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from lxml import html
from openpyxl import load_workbook

from build_catalog_extension import ROOT, clean, identity

MTM = re.compile(r"(?=[A-Z0-9]{10}$)(?=.*[A-Z])(?=.*\d)[A-Z0-9]+")
SHARING = re.compile(r"shar(?:e|es|ing)|disabl|unavailable|cannot|will not|switch", re.I)
SATA_PORT = re.compile(r"\bSATA(?:\s*6G)?[ _-]*(?:[1-8]|port|connector|slot)", re.I)
DEFAULT = re.compile(r"^(?:-|n/?a|none|not available|configurable|\s*)$", re.I)


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")


def keys(part):
    numbers = part.get("part_number") or []
    if isinstance(numbers, str):
        numbers = [numbers]
    return [part["model"], *numbers]


def products():
    for part in read(ROOT / "data.json"):
        yield part
    for source in read(ROOT / "catalog/index.json"):
        yield from read(ROOT / "catalog" / source["file"])
    for group in read(ROOT / "reference-data.json")["groups"]:
        yield from group["products"]


def gtin(value):
    return value.zfill(14) if re.fullmatch(r"(?:\d{8}|\d{12,14})", value) and int(value) else ""


def configurations(snapshots):
    families = {
        p["source_url"].rsplit("/", 1)[-1]: p for p in read(ROOT / "catalog/pc-lenovo.json")
        if p["type"] == "Computer"
    }
    existing_models = {identity("Lenovo", model)[1] for p in products()
                       if p.get("manufacturer", "").casefold() == "lenovo" for model in keys(p)}
    existing_gtins = set()
    for path in (ROOT / "identifiers/records").glob("*.json"):
        for maker, model, product_gtin, *_ in read(path):
            if identity(maker, "")[0] == "lenovo":
                existing_models.add(identity(maker, model)[1])
                if code := gtin(product_gtin):
                    existing_gtins.add(code)

    records = {}
    conflicts = set()
    for path in sorted((snapshots / "models").glob("*.xlsx")):
        family = families.get(path.stem)
        if not family:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_]+", path.stem):
            continue
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = book.active.values
            columns = {str(name).strip(): pos for pos, name in enumerate(next(rows))}
            if not {"Model", "Processor", "Memory", "Storage", "Product"} <= columns.keys():
                continue
            for row in rows:
                def field(label):
                    return clean(row[columns[label]]) if label in columns else ""

                model = field("Model").upper()
                product_gtin = gtin(field("EAN / UPC / JAN"))
                if not MTM.fullmatch(model) or model.endswith("CTO") or model[4:7] == "CTO":
                    continue
                if model.casefold() in existing_models or product_gtin in existing_gtins:
                    continue
                if identity("Lenovo", field("Product")) != identity("Lenovo", family["model"]):
                    continue
                cpu = field("Processor").split(",", 1)[0].strip()
                memory, storage = field("Memory"), field("Storage")
                country = field("Country/Region")
                if any(DEFAULT.fullmatch(value) for value in (cpu, memory, storage)):
                    continue
                if not re.search(r"\d\s*(?:GB|TB)\b", memory, re.I) or not re.search(r"\d\s*(?:GB|TB)\b", storage, re.I):
                    continue
                item = (path.stem, [model, cpu, memory, storage, country])
                if model in records and records[model] != item:
                    conflicts.add(model)
                records[model] = item
        finally:
            book.close()

    output = ROOT / "configurations"
    output.mkdir(exist_ok=True)
    previous = read(output / "index.json") if (output / "index.json").exists() else {"families": []}
    shards = defaultdict(list)
    prefixes = defaultdict(set)
    for model, (key, row) in sorted(records.items()):
        if model in conflicts:
            continue
        shards[key].append(row)
        prefixes[model[:4]].add(key)
    if not shards:
        raise ValueError("No PSREF export rows matched the registered product families")
    index = []
    for key in sorted(shards, key=lambda item: families[item]["model"].casefold()):
        write(output / f"{key}.json", shards[key])
        index.append(dict(key=key, name=families[key]["model"], count=len(shards[key])))
    for key in {entry["key"] for entry in previous["families"]} - shards.keys():
        (output / f"{key}.json").unlink(missing_ok=True)
    count = sum(len(rows) for rows in shards.values())
    write(output / "index.json", dict(count=count, families=index,
                                      prefixes={key: sorted(files) for key, files in sorted(prefixes.items())}))
    ids_path = ROOT / "identifiers/index.json"
    identifiers = read(ids_path)
    identifiers["configuration_count"] = count
    write(ids_path, identifiers)
    print(f"PSREF: {count:,} configurations of {len(index)} product families, {len(conflicts)} ambiguous MTMs")


def load_document(docs, filename):
    path = docs / filename
    if path.exists():
        return html.fromstring(path.read_bytes())
    packed = path.with_suffix(path.suffix + ".gz")
    if packed.exists():
        return html.fromstring(gzip.decompress(packed.read_bytes()))
    return None


def board_title(document, part):
    title = document.findtext(".//title", "").split("｜", 1)[0]
    title = re.sub(r"\s+-\s+Tech Specs\s*$", "", title, flags=re.I)
    return identity(part["manufacturer"], title) == identity(part["manufacturer"], part["model"])


def cells(row, tags):
    return [clean(" ".join(cell.itertext())) for cell in row.xpath(tags)]


def cpu_rows(document):
    for table in document.xpath("//table"):
        labels = [value.casefold() for value in cells(table, ".//th")]
        if not {"cpu", "validated since pcb", "validated since bios"} <= set(labels):
            continue
        positions = [labels.index(label) for label in ("cpu", "validated since pcb", "validated since bios")]
        for row in table.xpath(".//tr[td]"):
            values = cells(row, "./td")
            if len(values) <= max(positions):
                continue
            cpu, pcb, bios = (values[i] for i in positions)
            bios = re.sub(r"\s*GO$", "", bios).strip()
            if re.search(r"\d", cpu) and (re.fullmatch(r"[\w.\- ]{1,30}", bios) or bios == ""):
                yield [cpu, pcb, bios]


def qvl_rows(document):
    seen = set()
    payload = document.xpath('//script[@id="__NUXT_DATA__"]/text()')
    for raw in payload:
        data = json.loads(raw)
        active = next((value for value in data if isinstance(value, str)
                       and value.removeprefix("fetch-").startswith("https://www.asus.com/support/api/product.asmx/GetPDQVLMemory?")), "")
        if not active:
            continue
        scope = parse_qs(urlsplit(active).query).get("CPUSeries", [""])[0]
        rows = [{key: data[index] for key, index in item.items()}
                for item in data if isinstance(item, dict) and {"Vendors", "PartNo", "RunSpeed"} <= item.keys()]
        # Preserve the CPU scope of the rendered page for every kit.
        for item in rows:
            row = [clean(item.get(key)) for key in ("Vendors", "PartNo", "Size", "RunSpeed", "DIMM", "XMPEXPO")]
            signature = (scope, *row)
            if row[0] and not DEFAULT.fullmatch(row[1]) and signature not in seen:
                seen.add(signature)
                yield [scope, *row]


def storage_notes(document):
    # Keep only complete notes that mention both interfaces and a sharing condition.
    for node in document.xpath("//text()[contains(., 'SATA') and (contains(., 'M.2') or contains(., 'M2_'))]"):
        parent = node.getparent()
        if parent is not None and parent.tag not in {"div", "li", "p", "span", "td", "small", "strong", "em"}:
            continue
        note = clean(node).lstrip("*• ")
        if 25 <= len(note) <= 430 and SHARING.search(note) and SATA_PORT.search(note):
            yield note


def unique(rows):
    return [list(row) for row in dict.fromkeys(tuple(row) for row in rows)]


def boards(snapshots):
    output = ROOT / "compatibility"
    output.mkdir(exist_ok=True)
    manifest = read(snapshots / "requests.json")
    sources = {}
    shards = defaultdict(dict)
    counts = Counter()
    for part in read(ROOT / "data.json"):
        if part["type"] != "Motherboard" or part["manufacturer"] not in {"ASUS", "MSI"}:
            continue
        source = part["source_url"]
        maker = part["manufacturer"].lower()
        ref = sha1(source.encode()).hexdigest()[:12]
        data = {}
        for area in ("cpu", "qvl", "tech"):
            filename = f"{maker}-{ref}-{area}.html"
            if filename not in manifest:
                continue
            doc = load_document(snapshots / "docs", filename)
            if doc is None or not board_title(doc, part):
                continue
            if area == "cpu":
                rows = unique(cpu_rows(doc))
            elif area == "qvl":
                rows = unique(qvl_rows(doc))
            else:
                rows = list(dict.fromkeys(storage_notes(doc)))
            if rows:
                data[area] = dict(source=manifest[filename], rows=rows)
                counts[f"{area}_boards"] += 1
                counts[f"{area}_rows"] += len(rows)
        if data:
            shard = ref[:2]
            # Resolve by exact product-page URL and model to avoid transferring across variants.
            key = f"{source}\t{part['model']}"
            shards[shard][key] = data
            sources[key] = shard

    if not shards:
        raise ValueError("No motherboard compatibility snapshots matched the catalogue")
    previous = read(output / "index.json") if (output / "index.json").exists() else {}
    for name, entries in shards.items():
        write(output / f"{name}.json", entries)
    for name in set(previous.values()) - shards.keys():
        (output / f"{name}.json").unlink(missing_ok=True)
    write(output / "index.json", sources)
    print(f"Motherboards: {len(sources):,}, {dict(counts)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    parser.add_argument("--only", choices=("boards", "configurations"))
    args = parser.parse_args()
    if args.only != "configurations":
        boards(args.snapshots)
    if args.only != "boards":
        configurations(args.snapshots)


if __name__ == "__main__":
    main()
