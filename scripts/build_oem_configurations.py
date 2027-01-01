"""Import fixed-configuration PCs from public manufacturer HTML snapshots."""

import argparse
import gzip
import json
import re
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.request import Request, urlopen

from lxml import html

from build_catalog_extension import ROOT, identity
from build_compatibility_catalog import gtin, keys, products, read, write

BRANDS = {"acer": "Acer", "asus": "ASUS", "dynabook": "Dynabook", "fujitsu": "富士通",
          "hp": "HP", "nec": "NEC", "panasonic": "パナソニック"}
HOSTS = {
    "acer": ("store.acer.com",),
    "asus": ("in.store.asus.com", "estore.asus.com", "jp.store.asus.com"),
    "dynabook": ("dynabook.com",),
    "fujitsu": ("fmworld.net", "www.fmworld.net"),
    "hp": ("jp.ext.hp.com", "support.hp.com"),
    "nec": ("www.nec-lavie.jp", "support.nec-lavie.jp"),
    "panasonic": ("panasonic.jp",),
}
CAPACITY = re.compile(r"(?<![0-9.])(\d+(?:\.\d+)?)\s*(TB|GB|MB)(?![A-Za-z0-9])", re.I)
OPTION = re.compile(r"以下より|いずれか|選択可能|カスタマイズ|choose from|customi[sz]able", re.I)
CPU_FAMILY = re.compile(
    r"(?:Core(?:\s+Ultra)?\s*(?:i[3579][- ]?|[3579]\s+)?|Ryzen(?:\s+(?:AI|PRO|MAX|[3579])){0,4}\s+|"
    r"Xeon(?:\s+(?:E|W|Silver|Gold|Platinum))?\s*|"
    r"(?:Celeron|Pentium)(?:\s+(?:Gold|Silver))?\s+|Intel\s+(?:Processor\s+)?|"
    r"Snapdragon\s*(?:X(?:\s+(?:Plus|Elite))?\s+)?|Atom\s+|"
    r"Kompanio\s+|Athlon(?:\s+(?:Gold|Silver))?\s+)"
    r"(?:[A-Za-z]{0,3}[- ]?\d{3,5}[A-Za-z\d-]{0,8})(?![A-Za-z\d])", re.I
)
MODEL = re.compile(r"(?=[A-Z0-9.#/_-]{5,38}$)(?=.*[A-Z])(?=.*\d)[A-Z0-9.#/_-]+")


def clean(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).split())


def value(node):
    return clean("".join(node.itertext()))


def first(values):
    return next((item for item in values if item), "")


def title(doc):
    header = first([value(node) for node in doc.xpath("//main//h1|//h1")])
    return (header or clean(doc.findtext(".//title"))).split(" | ")[0][:115]


def cpu_name(text):
    if OPTION.search(text):
        return ""
    text = text.replace("インテル", "Intel").replace("®", "").replace("™", "").replace("TM", "")
    text = re.sub(r"プロセッサ[ー]?|\bProcessor\b", " ", text, flags=re.I)
    if match := re.search(r"Snapdragon\s+X\s+(X1\s+\d{2}\s+\d{3})", text, re.I):
        return "Qualcomm Snapdragon X " + "-".join(match[1].split())
    if match := CPU_FAMILY.search(clean(text)):
        cpu = match[0]
        if cpu.lower().startswith(("core", "celeron", "pentium", "xeon", "atom")):
            cpu = "Intel " + cpu
        elif cpu.lower().startswith(("ryzen", "athlon")):
            cpu = "AMD " + cpu
        elif cpu.lower().startswith("kompanio"):
            cpu = "MediaTek " + cpu
        elif cpu.lower().startswith("snapdragon"):
            cpu = "Qualcomm " + cpu
        return cpu
    return ""


def memory_size(text):
    if OPTION.search(text) or re.match(r"^(?:up to|最大)", text, re.I):
        return ""
    if m := CAPACITY.search(text):
        repeated = re.fullmatch(r"\s*(\d+)\s*[x×]\s*", text[:m.start()], re.I)
        if repeated:
            return f"{float(m[1]) * int(repeated[1]):g} {m[2].upper()}"
        memory_mix = re.findall(r"(\d+)\s*GB", text, re.I)
        if re.fullmatch(r"\d+\s*GB[^+]+\+\s*\d+\s*GB[^+]*", text, re.I) and len(memory_mix) == 2:
            return f"{sum(map(int, memory_mix))} GB"
        return m[1] + " " + m[2].upper()
    return ""


def drive_size(text, kind=""):
    if OPTION.search(text) or re.match(r"^(?:up to|最大)", text, re.I):
        return ""
    # Partition and bundled cloud quotas are separate from the installed drive.
    text = re.split(r"クラウド|cloud storage|空き容量|パーティション", text, maxsplit=1, flags=re.I)[0]
    if re.search(r"[+＋]", text):
        drives = [drive_size(entry, kind) for entry in re.split(r"[+＋]", text)]
        if all(drives) and len(drives) == 2 and all(re.search(r"(?:SSD|HDD)$", drive) for drive in drives):
            return " + ".join(drives)
    m = CAPACITY.search(text)
    if not m:
        return ""
    drive = re.search(r"(?<![A-Za-z])(SSD|HDD|eMMC|UFS)(?![A-Za-z])|ハードディスク", text, re.I)
    drive_type = (drive[0].upper() if drive else kind) or ""
    if drive_type == "ハードディスク":
        drive_type = "HDD"
    return " ".join(item for item in (m[1], m[2].upper(), drive_type) if item)


def table_rows(node):
    return [[value(cell) for cell in row.xpath("./th|./td")] for row in node.xpath(".//tr[td]")]


def fields(rows):
    return {row[0]: row[-1] for row in rows if len(row) >= 2}


def product_meta(doc, name):
    return first(doc.xpath(f'//meta[@property="{name}"]/@content'))


def acer(doc, url):
    tables = [fields(table_rows(table)) for table in doc.xpath("//table")]
    specs = next((table for table in tables if "型番" in table or "Manufacturer Part Number" in table), fields(table_rows(doc)))
    local = "型番" in specs
    model = specs.get("型番") or specs.get("Manufacturer Part Number")
    if not model:
        # US and regional pages sometimes explicitly expose a Part Number without a table row.
        model = first([specs.get("Part Number"), specs.get("Part #"), product_meta(doc, "product:retailer_item_id")])
    processor = specs.get("CPU") or specs.get("プロセッサー") or clean(" ".join(filter(None, [
        specs.get("Processor Manufacturer"), specs.get("Processor Type"), specs.get("Processor Model")
    ])))
    memory = first([specs.get("システム メモリー"), specs.get("システムメモリー"), specs.get("システム・メモリー"),
                    specs.get("標準メモリ"), specs.get("Standard Memory"), specs.get("System Memory"),
                    specs.get("Total Installed System Memory")])
    disk = first([specs.get("ストレージ"), specs.get("SSD Storage Capacity"), specs.get("Total Solid State Drive Capacity"),
                  specs.get("Total Hard Drive Capacity"), specs.get("Flash Memory Capacity")])
    disk_type = ("SSD" if disk and any(disk == specs.get(key) for key in
                 ("SSD Storage Capacity", "Total Solid State Drive Capacity")) else "")
    if not local and not model:
        match = re.search(r"(?i)\b(?:NX|NH|UN|DG|DT)\.[A-Z0-9]{5}\.[A-Z0-9]{3}\b", clean(doc.findtext(".//title")))
        model = match[0] if match else ""
    yield model, title(doc), processor, memory, disk, disk_type, specs.get("JANコード") or specs.get("EAN") or specs.get("UPC"), url


def asus(doc, url):
    specs = fields(table_rows(doc))
    model = product_meta(doc, "product:retailer_item_id")
    if urlsplit(url).netloc == "estore.asus.com":
        for block in doc.xpath('//script[@type="application/ld+json"]/text()'):
            try:
                item = json.loads(block)
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("@type") == "Product":
                model = item.get("sku") or model
        for label, detail in re.findall(r"^\s*(Processor|Memory|Storage):[ \t]*(.+)$",
                                         product_meta(doc, "og:description"), re.M):
            specs.setdefault(label, clean(detail))
        for node in doc.xpath('//div[contains(@class,"asus-spec-title")]'):
            key = {"Processore": "Processor", "Memoria": "Memory", "Archiviazione": "Storage"}.get(value(node))
            if key and node.getnext() is not None:
                specs.setdefault(key, value(node.getnext()))
    if not re.fullmatch(r"90[A-Z0-9]{6}-[A-Z0-9]{6}", model, re.I):
        return
    yield model, title(doc), specs.get("Processor", ""), specs.get("Memory", ""), specs.get("Storage", ""), "", "", url


def hp(doc, url):
    for heading in doc.xpath('//h3[contains(@class,"d_model_name")]'):
        summary = value(heading)
        codes = re.findall(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{7}(?:#[A-Z]{3})?\b", summary)
        if len(codes) != 1:
            continue
        bullets = [value(item) for item in heading.getparent().xpath('.//*[contains(@class,"d_model_spec")]//li')]
        processor = first([line for line in bullets if cpu_name(line)])
        memory = first([line for line in bullets if CAPACITY.search(line) and not re.search(r"SSD|HDD|eMMC|UFS|VRAM|NVIDIA|Radeon|Arc|クラウド", line, re.I)])
        disk = first([line for line in bullets if CAPACITY.search(line) and re.search(r"SSD|HDD|eMMC|UFS|ハードディスク", line, re.I)])
        yield codes[0], title(doc), processor, memory, disk, "", "", url


def panasonic(doc, url):
    for row in doc.xpath("//tr[td]"):
        cells = row.xpath("./td")
        if len(cells) < 3:
            continue
        anchors = cells[0].xpath(".//a[@href]")
        if len(anchors) != 1:
            continue
        model = value(anchors[0])
        if not re.fullmatch(r"(?:CF|FZ)-[0-9A-Z]{5,}", model):
            continue
        text = value(cells[1])
        memory = re.search(r"メモリ[ー]?:\s*[^、。]{2,45}", text)
        disk = re.search(r"(?:SSD|HDD|ハードディスク)\s*[:：]?\s*[^、。]{2,65}", text, re.I)
        if memory and disk:
            yield model, "Let's note " + model, text, memory[0], disk[0], "", "", urljoin(url, anchors[0].get("href"))


def dynabook_spec_map(node, models):
    if node is None:
        return {}
    blocks = node.xpath("./p")
    assignments = {}
    conflicts = set()
    previous = ""
    for block in blocks:
        text = clean(" ".join(block.itertext()))
        if text.startswith("■"):
            for model in models & set(re.findall(r"[A-Z0-9]{7,}", text)):
                if model in assignments and assignments[model] != previous:
                    conflicts.add(model)
                elif previous:
                    assignments[model] = previous
        else:
            previous = text
    if assignments:
        return {model: detail for model, detail in assignments.items() if model not in conflicts}
    if len(blocks) > 1:
        return {}
    text = clean(" ".join(node.itertext()))
    return dict.fromkeys(models, text)


def dynabook_series(doc, url):
    specs = {}
    for node in doc.xpath('//dt[contains(@class,"dbk-spec-table__category-title")]'):
        label = value(node)
        if node.getnext() is not None and node.getnext().tag == "dd":
            specs.setdefault(label, node.getnext())
    labeled = {key: next((node for label, node in specs.items() if re.search(pattern, label)), None)
               for key, pattern in (("model", r"型番"), ("cpu", r"^CPU$"),
                                    ("ram", r"^メモリ"), ("disk", r"^SSD(?:\b|\()"))}
    if any(node is None for node in labeled.values()):
        return
    models = set(re.findall(r"(?:W[67]|P1|A6)[A-Z0-9]{6,12}", clean(" ".join(labeled["model"].itertext()))))
    cpu = dynabook_spec_map(labeled["cpu"], models)
    ram = dynabook_spec_map(labeled["ram"], models)
    disk = dynabook_spec_map(labeled["disk"], models)
    family = clean(doc.findtext(".//title")).split(" | ")[0].split(" 仕様")[0].split(" ハードウェア")[0]
    for code in sorted(models & cpu.keys() & ram.keys() & disk.keys()):
        yield code, family, cpu[code], ram[code], disk[code], "SSD", "", url


def dynabook(doc, url):
    query = parse_qs(urlsplit(url).query)
    model = first(query.get("salesNumber", []) + query.get("salesModelNo", [])).upper()
    header = clean(doc.findtext(".//title"))
    if not model:
        yield from dynabook_series(doc, url)
        return
    if model not in header.upper():
        return
    rows = []
    for item in doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," dbk-productsearch__detail-productspec-item ")]'):
        row = [value(node) for node in item.xpath("./div")]
        if len(row) == 2:
            rows.append(row)
    specs = fields(rows)
    family = header.split("(型番", 1)[0]
    yield model, family, specs.get("CPU", ""), first([specs.get("メモリ"), specs.get("メモリー")]), first([specs.get("ストレージ"), specs.get("ハードディスク")]), "", "", url


def expand_table(table):
    """Expand HTML table spans so each column keeps the correct model's specifications."""
    carried = {}
    for tr in table.xpath(".//tr[not(ancestor::table[2])]"):
        positions = {i: item[0] for i, item in carried.items()}
        carried = {i: (text, left - 1) for i, (text, left) in carried.items() if left > 1}
        cursor = 0
        for cell in tr.xpath("./td|./th"):
            while cursor in positions:
                cursor += 1
            text = value(cell)
            try:
                width = min(int(cell.get("colspan", "1")), 24)
                height = min(int(cell.get("rowspan", "1")), 50)
            except ValueError:
                width = height = 1
            for index in range(cursor, cursor + width):
                positions[index] = text
                if height > 1:
                    carried[index] = (text, height - 1)
            cursor += width
        if positions:
            yield [positions.get(i, "") for i in range(max(positions) + 1)]


def fujitsu(doc, url):
    for table in doc.xpath("//table"):
        rows = list(expand_table(table))
        if not rows:
            continue
        match = next(((row, i) for row in rows for i, cell in enumerate(row[:3])
                      if cell == "型名" and any(re.search(r"\bFMV[A-Z0-9-]{4,}\b", text) for text in row[i + 1:])), None)
        if not match:
            continue
        codes, _ = match
        offset = max(i for i, cell in enumerate(codes[:4]) if cell == "型名")
        family = next((row for row in rows if "品名" in row[:offset + 1]), [])
        length = len(codes)
        selected = {}
        for row in rows:
            if len(row) != length:
                continue
            left = " ".join(row[:offset + 1])
            if re.search(r"(?:^| )CPU(?: |$)", left, re.I):
                selected.setdefault("cpu", row)
            if re.search(r"メインメモリ.*(?:標準|最大)", left):
                selected.setdefault("ram", row)
            if re.search(r"ストレージ|ハードディスク(?:ドライブ)?(?:\s|$)|(?:^| )SSD(?:\s|$)", left, re.I):
                if any(CAPACITY.search(cell) for cell in row[offset + 1:]):
                    selected.setdefault("disk", row)
        if len(selected) != 3:
            continue
        for i in range(offset + 1, length):
            product = family[i] if i < len(family) else title(doc)
            if OPTION.search(product) or re.search("WEB MART|カスタムメイド", product, re.I):
                continue
            for code in set(re.findall(r"FMV[A-Z0-9-]{4,}?(?=FMV|[^A-Z0-9-]|$)", codes[i])):
                yield code, "FMV " + product, selected["cpu"][i], selected["ram"][i], selected["disk"][i], "", "", url


def nec_columns(node):
    result = {}
    cells = node.xpath('./div[starts-with(@class,"cell")]')
    for position, cell in enumerate(cells, 1):
        match = re.match(r"cell\d+_(\d+)(?:-(\d+))?\b", cell.get("class", ""))
        if match:
            start, end = int(match[1]), int(match[2] or match[1])
            if start == end and (start in result or start < position):
                start = end = max(result, default=0) + 1
            for index in range(start, end + 1):
                result[index] = value(cell)
    return result


def nec(doc, url):
    expected = {}
    for row in doc.xpath('//div[starts-with(@class,"DataLine")][div[starts-with(@class,"cell")]]'):
        labels = " ".join(value(cell) for cell in row.xpath('./div[starts-with(@class,"head")]'))
        if labels.startswith("型番"):
            expected.setdefault("codes", nec_columns(row))
        elif re.fullmatch(r"(?:CPU|プロセッサ[ー]?)\s*(?:\*\d+\s*)*", labels):
            expected.setdefault("cpu", nec_columns(row))
        elif "標準容量" in labels:
            expected.setdefault("ram", nec_columns(row))
        elif re.match(r"^(?:ストレージ\s*)?(?:SSD|HDD|ハードディスク)\s*(?:\*\d+\s*)*", labels):
            expected.setdefault("disk", nec_columns(row))
            expected.setdefault("disk_label", "SSD" if "SSD" in labels else "HDD")
    if not {"codes", "cpu", "ram", "disk"} <= expected.keys():
        return
    color_rows = doc.xpath('//*[@id="color"]/following-sibling::div[contains(@class,"specBox")]')
    fixed_codes = set(re.findall(r"PC-[A-Z][A-Z0-9-]{6,}?(?=PC-|[^A-Z0-9-]|$)", " ".join(value(row) for row in color_rows)))
    for index, name in expected["codes"].items():
        matches = re.findall(r"(?<![A-Z0-9])PC-[A-Z][A-Z0-9-]{5,}(?![A-Z0-9])", name)
        for code in matches:
            models = sorted(m for m in fixed_codes if m.startswith(code)) if "シリーズ" in name else [code]
            for model in models:
                yield model, title(doc), expected["cpu"].get(index, ""), expected["ram"].get(index, ""), expected["disk"].get(index, ""), expected["disk_label"], "", url


PARSERS = {"acer": acer, "asus": asus, "hp": hp, "panasonic": panasonic,
           "dynabook": dynabook, "fujitsu": fujitsu, "nec": nec}


def brand_key(maker):
    brand = identity(maker, "")[0]
    if brand in {"fujitsu", "fujitsuclientcomputing", "富士通"}:
        return "fujitsu"
    if brand in {"panasonic", "パナソニック"}:
        return "panasonic"
    if brand in {"dynabook", "toshiba", "東芝", "ダイナブック"}:
        return "dynabook"
    if brand.startswith("nec"):
        return "nec"
    return brand


def normalized_code(model):
    return re.sub(r"[^A-Z0-9]", "", clean(model).upper())


def snapshot_rows(snapshots, used_pages=None):
    for manifest in sorted(snapshots.glob("*.json")):
        if manifest.stem not in BRANDS:
            continue
        for maker, url, market in read(manifest):
            if maker != manifest.stem or urlsplit(url).netloc not in HOSTS[maker]:
                continue
            key = sha1(url.encode()).hexdigest()
            path = snapshots / "pages" / (key + ".gz")
            if not path.exists():
                continue
            raw = gzip.decompress(path.read_bytes())
            encoding = "cp932" if maker == "fujitsu" and re.search(rb'charset\s*=\s*["\x27]?shift[_-]jis', raw, re.I) else "utf-8"
            doc = html.fromstring(raw, parser=html.HTMLParser(encoding=encoding))
            for code, name, cpu, ram, disk, disk_kind, barcode, source in PARSERS[maker](doc, url):
                model = clean(code).upper()
                processor, memory, storage = cpu_name(cpu), memory_size(ram), drive_size(disk, disk_kind)
                if not MODEL.fullmatch(model) or not all((name, processor, memory, storage)):
                    continue
                if urlsplit(source).scheme != "https" or urlsplit(source).netloc not in HOSTS[maker]:
                    continue
                if used_pages is not None:
                    used_pages.add((maker, url, market))
                yield maker, [model, processor, memory, storage, market, source, name], gtin(clean(barcode))


def download_snapshots(snapshots):
    source_list = read(ROOT / "catalog/oem-source-pages.json")
    by_maker = defaultdict(list)
    cache = snapshots / "pages"
    cache.mkdir(exist_ok=True, parents=True)
    for maker, url, market in source_list:
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc not in HOSTS[maker]:
            raise ValueError(f"Unexpected manufacturer URL: {url}")
        by_maker[maker].append([maker, url, market])

    def download(entry):
        _, url, _ = entry
        path = cache / (sha1(url.encode()).hexdigest() + ".gz")
        if path.exists():
            return
        request = Request(url, headers={"User-Agent": "UNKO PC catalog importer"})
        with urlopen(request, timeout=30) as response:
            raw = response.read(4_000_001)
        if not 200 < len(raw) <= 4_000_000:
            raise ValueError(f"Unexpected response size: {url}")
        path.write_bytes(gzip.compress(raw))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, source_list))
    for maker, entries in by_maker.items():
        write(snapshots / (maker + ".json"), entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    parser.add_argument("--download", action="store_true", help="download the recorded manufacturer pages")
    parser.add_argument("--record-sources", action="store_true", help="record the snapshots with usable rows")
    args = parser.parse_args()
    if args.download:
        download_snapshots(args.snapshots)
    existing = set()
    registered_gtins = set()
    for part in products():
        brand = brand_key(part.get("manufacturer", ""))
        if brand in BRANDS:
            existing.update((brand, normalized_code(model)) for model in keys(part))
    for path in (ROOT / "identifiers/records").glob("*.json"):
        for maker, model, barcode, *_ in read(path):
            brand = brand_key(maker)
            if brand in BRANDS:
                existing.add((brand, normalized_code(model)))
                if barcode := gtin(barcode):
                    registered_gtins.add(barcode)
    records = {}
    conflicts = set()
    used_pages = set() if args.record_sources else None
    for maker, row, barcode in snapshot_rows(args.snapshots, used_pages):
        key = maker, normalized_code(row[0])
        if key in existing or barcode in registered_gtins:
            continue
        entry = records.get(key)
        if entry and entry[0][1:4] != row[1:4]:
            conflicts.add(key)
        elif not entry or (row[4] == "日本" and entry[0][4] != "日本"):
            records[key] = (row, barcode)

    prefixes = defaultdict(set)
    shards = defaultdict(list)
    for (maker, code), (row, barcode) in sorted(records.items()):
        if (maker, code) in conflicts or barcode in registered_gtins:
            continue
        if barcode:
            registered_gtins.add(barcode)
        key = "OEM_" + maker.upper()
        shards[key].append(row)
        prefixes[code[:4]].add(key)

    if len(shards) != len(BRANDS):
        raise ValueError(f"Missing complete configurations for {set(BRANDS) - {key[4:].lower() for key in shards}}")
    output = ROOT / "configurations"
    entries = []
    for key, rows in sorted(shards.items()):
        write(output / f"{key}.json", rows)
        entries.append(dict(key=key, name=BRANDS[key[4:].lower()], count=len(rows)))
        print(f"{BRANDS[key[4:].lower()]}: {len(rows):,}")
    count = sum(len(rows) for rows in shards.values())
    write(output / "oem-index.json", dict(count=count, families=entries,
                                          prefixes={key: sorted(value) for key, value in sorted(prefixes.items())}))
    ids_path = ROOT / "identifiers/index.json"
    data = read(ids_path)
    data["oem_configuration_count"] = count
    write(ids_path, data)
    if used_pages is not None:
        write(ROOT / "catalog/oem-source-pages.json", sorted(used_pages))
    print(f"Total: {count:,}; conflicting configurations omitted: {len(conflicts)}")


if __name__ == "__main__":
    main()
