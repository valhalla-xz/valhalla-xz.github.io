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
from fetch_psref_catalog import COLUMNS, KEY, PC_CLASSES, PORTABLE_CLASSES, combine_drives, pc_families, storage_columns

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


def workbook_rows(path):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = book.active.values
        columns = {str(name).strip(): index for index, name in enumerate(next(rows, ()))}
        drives = storage_columns(columns)
        if not {"Model", "Processor", "Memory", "Product"} <= columns.keys() or not drives:
            return
        for row in rows:
            values = [row[columns[name]] if name in columns else "" for name in COLUMNS]
            values[3] = combine_drives(row[columns[name]] for name in drives)
            yield values
    finally:
        book.close()


def model_sources(snapshots):
    projected = set()
    for path in sorted((snapshots / "model-columns").glob("*.json.gz")):
        key = path.name.removesuffix(".json.gz")
        if KEY.fullmatch(key):
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                yield key, json.load(stream)
            projected.add(key)
    for path in sorted((snapshots / "models").glob("*.xlsx")):
        if path.stem not in projected and KEY.fullmatch(path.stem):
            yield path.stem, workbook_rows(path)


def unpack_models(data):
    if isinstance(data, list):
        return data
    return [[model, *data["specs"][spec], data["markets"][market]]
            for model, spec, market in data["records"]]


def pack_models(rows):
    specs = {}
    markets = {}
    records = []
    for model, cpu, memory, storage, market in rows:
        spec = specs.setdefault((cpu, memory, storage), len(specs))
        market_index = markets.setdefault(market, len(markets))
        records.append([model, spec, market_index])
    return dict(records=records, specs=list(specs), markets=list(markets))


TABLET_MODEL = re.compile(r"\b(?:TB|YT)-?[A-Z0-9]{5,8}\b", re.I)


def portable_kind(key, family):
    if key.startswith("Legion_Go_"):
        return "handheld"
    if key == "Lenovo_Smart_Paper":
        return ""
    if family.get("classification") == "Tablets" or key.startswith((
        "ThinkPad_X12_Detachable", "ThinkPad_X1_Tablet", "IdeaPad_Duet", "Lenovo_Chromebook_Duet",
    )):
        return "tablet"
    return family.get("device_kind", "")


def configurations(snapshots):
    output = ROOT / "configurations"
    output.mkdir(exist_ok=True)
    previous = read(output / "index.json") if (output / "index.json").exists() else {"families": []}
    families = {
        p["source_url"].rsplit("/", 1)[-1]: p["model"] for p in read(ROOT / "catalog/pc-lenovo.json")
        if p["type"] == "Computer"
    }
    tree = snapshots / "psref-families.json"
    tree_families = pc_families(read(tree), PC_CLASSES | PORTABLE_CLASSES) if tree.exists() else {}
    tree_families.pop("Lenovo_Smart_Paper", None)
    families.update({key: item["name"] for key, item in tree_families.items()})
    # Keep already published configurations when expanding from an incomplete set of exports.
    families.update({entry["key"]: entry["name"] for entry in previous["families"]})
    normalized_families = {key: identity("Lenovo", name) for key, name in families.items()}

    existing_models = {identity("Lenovo", model)[1] for p in products()
                       if p.get("manufacturer", "").casefold() == "lenovo" for model in keys(p)}
    existing_gtins = set()
    for path in (ROOT / "identifiers/records").glob("*.json"):
        for maker, model, product_gtin, *_ in read(path):
            if identity(maker, "")[0] == "lenovo":
                existing_models.add(identity(maker, model)[1])
                if code := gtin(product_gtin):
                    existing_gtins.add(code)

    baseline = {}
    records = {}
    conflicts = set()
    for entry in previous["families"]:
        key = entry["key"]
        rows = unpack_models(read(output / f"{key}.json"))
        if len(rows) != entry["count"]:
            raise ValueError(f"Previous configuration count does not match: {key}")
        baseline[key] = entry
        for row in rows:
            records[row[0]] = (key, row)
    published = set(records)

    for key, rows in model_sources(snapshots):
        if key not in families:
            continue
        family = normalized_families[key]
        tablet_export = tree_families.get(key, {}).get("classification") == "Tablets"
        for code, processor, ram, drive, product, region, barcode in rows:
            model = clean(code).upper()
            if not MTM.fullmatch(model) or model.endswith("CTO") or model[4:7] == "CTO":
                continue
            if model in published or model.casefold() in existing_models or gtin(clean(barcode)) in existing_gtins:
                continue
            # Tablet workbooks sometimes identify the device by its regulatory model rather than
            # the marketed family name. The workbook was exported using that exact family key.
            if identity("Lenovo", clean(product)) != family and not (tablet_export and TABLET_MODEL.search(clean(product))):
                continue
            cpu = clean(processor).split(" (", 1)[0].split(",", 1)[0].strip()
            memory, storage = clean(ram), clean(drive)
            if any(DEFAULT.fullmatch(value) for value in (cpu, memory, storage)):
                continue
            if any(not re.search(r"\d\s*(?:GB|TB)\b", value, re.I) for value in (memory, storage)):
                continue
            item = (key, [model, cpu, memory, storage, clean(region)])
            if model in records and records[model] != item:
                conflicts.add(model)
            records[model] = item

    shards = defaultdict(list)
    prefixes = defaultdict(set)
    for model, (key, row) in sorted(records.items()):
        if model not in conflicts:
            shards[key].append(row)
            prefixes[model[:4]].add(key)
    if not shards:
        raise ValueError("No PSREF export rows matched the registered product families")
    index = []
    for key in sorted(shards, key=lambda item: families[item].casefold()):
        rows = shards[key]
        entry = dict(key=key, name=families[key], count=len(rows))
        line = tree_families.get(key, baseline.get(key, {})).get("line")
        if line:
            entry["line"] = line
        if device_kind := portable_kind(key, tree_families.get(key, baseline.get(key, {}))):
            entry["device_kind"] = device_kind
        if entry["count"] != baseline.get(key, {}).get("count"):
            write(output / f"{key}.json", pack_models(rows))
        index.append(entry)
    count = sum(len(rows) for rows in shards.values())
    write(output / "index.json", dict(count=count, families=index,
                                      prefixes={key: sorted(files) for key, files in sorted(prefixes.items())}))
    ids_path = ROOT / "identifiers/index.json"
    identifiers = read(ids_path)
    identifiers["configuration_count"] = count
    write(ids_path, identifiers)
    print(f"PSREF: {count:,} configurations of {len(index)} product families, "
          f"{count - len(published):,} added, {len(conflicts):,} ambiguous MTMs skipped")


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
