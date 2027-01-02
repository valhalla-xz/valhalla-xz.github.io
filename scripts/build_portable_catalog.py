"""Import portable devices and public DMI model names from manufacturer/source snapshots."""

import argparse
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from lxml import html

from build_catalog_extension import ROOT, clean, identity, make_part
from build_compatibility_catalog import keys, read, unpack_models, write
from build_epeat_catalog import manufacturer
from build_oem_configurations import normalized_code

APPLE = "https://support.apple.com/en-us/108043"
SURFACE = "https://learn.microsoft.com/en-us/surface/surface-system-sku-reference"
ROG = "https://rog.asus.com/gaming-handhelds/rog-ally/"
DMI_REV = "57b21bc6fdd863380e99c228c22aafcd1509528c"
FILES = {
    "portable-pcs.json": ("メーカー公式資料", "official"),
    "dmi-computers.json": ("Linux Hardware Project DMI", "reference"),
}
FORM = {"HandheldPC": "ハンドヘルドPC", "Tablet": "タブレットPC"}
CAPACITY = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(GB|TB)(?![A-Za-z])", re.I)
CHIP = re.compile(r"\(([AM]\d{1,2}(?: Pro| Max)?)\)")
DMI_VENDORS = {
    "Acer", "Apple", "ASUS", "AYANEO", "AOKZOE", "Chuwi", "Dell", "Dynabook",
    "Framework", "Fujitsu", "Gateway", "Getac", "GIGABYTE", "Google", "GPD",
    "HP", "Huawei", "Intel", "LG", "Microsoft", "MSI", "NEC", "One-Netbook",
    "Packard Bell", "Panasonic", "Razer", "Samsung", "Sony", "Toshiba", "TUXEDO",
    "Valve", "VAIO", "ZOTAC", "Medion", "CLEVO", "eMachines", "System76",
}
DMI_ALIASES = {
    "ayadevice": "AYANEO", "fujitsu client computing": "Fujitsu", "fujitsu siemens": "Fujitsu",
    "intel client systems": "Intel", "one-netbook technology": "One-Netbook",
    "one-netbook technology co.": "One-Netbook", "gpd": "GPD", "gamepad digital": "GPD",
    "valve corporation": "Valve", "giga-byte technology": "GIGABYTE", "tuxedo computers": "TUXEDO",
}
DMI_TYPES = {"Notebook": "ノートPC", "Convertible": "コンバーチブルPC", "Tablet": "タブレットPC",
             "All In One": "一体型PC", "Mini Pc": "ミニPC", "Desktop": "デスクトップPC"}
DESKTOP = re.compile(
    r"OptiPlex|Precision|Inspiron|Alienware|Vostro|XPS|ProDesk|EliteDesk|Pavilion|"
    r"Z[12468]\d\d|Pro Tower|Elite Tower|Victus|OMEN|Compaq|Veriton|Aspire|"
    r"ESPRIMO|FMV|LAVIE|VAIO|iMac|Macmini|Mac Pro|MacPro|NUC|ThinkCentre|ThinkStation|"
    r"PRO DP|Vivobook|ExpertCenter|VivoMini|ROG Strix|VivoPC|Pavilion|Legion Tower", re.I
)
HANDHELD = re.compile(r"ROG (?:Xbox )?Ally|MSI Claw|\bClaw A[128]|Legion Go|Steam Deck|"
                     r"\bJupiter\b|\bGalileo\b|ONEXPLAYER|ONEXFLY|AYANEO|GPD WIN|WIN Mini", re.I)
INVALID = re.compile(r"default string|to be filled|not applicable|virtual machine|"
                     r"system product name|invalid|chromebook recovery|serial number|"
                     r"unknown|oem system|system model|online to be filled", re.I)
AYANEO_HANDHELDS = re.compile(r"^(?:AYA NEO|AIR|GEEK|KUN|SLIDE)\b", re.I)


def compact(node):
    return clean(" ".join(node.itertext()))


def document(path):
    return html.fromstring(path.read_bytes(), parser=html.HTMLParser(encoding="utf-8"))


def capacities(text):
    return list(dict.fromkeys(f"{m[1]} {m[2].upper()}" for m in CAPACITY.finditer(text)))


def portable(kind, name, brand, url, **specs):
    return make_part(kind, name, brand, url, device_type=FORM[kind], **specs)


def apple_products(path):
    doc = document(path)
    for heading in doc.xpath('//h2[starts-with(normalize-space(.),"iPad")]'):
        name = compact(heading)
        group = []
        for node in heading.itersiblings():
            if node.tag == "h2":
                break
            group.append(node)
        for node in group:
            if node.tag != "ul" or "Model number" not in compact(node):
                continue
            sizes = []
            year = ""
            for li in node.xpath("./li"):
                line = compact(li)
                if line.startswith("Capacity:"):
                    sizes = capacities(line)
                if m := re.match(r"Year:\s*(\d{4})", line):
                    year = int(m[1])
            chip = CHIP.search(name)
            target = next((a.get("href") for item in group for a in item.xpath(".//a[@href]")
                           if "tech specs" in compact(item).casefold()), "")
            spec = urljoin(APPLE, target) if target else ""
            for li in node.xpath(".//li[not(ul)]"):
                if not (number := re.match(r"(A\d{4})\b", compact(li))):
                    continue
                line = compact(li)
                connection = ("Wi-Fi + Cellular" if re.search(r"Cellular|\b(?:GSM|CDMA)\b", line, re.I)
                              else "Wi-Fi" if "Wi-Fi" in line else "")
                yield portable("Tablet", number[1], "Apple", APPLE, product_name=name,
                               model_connectivity=connection, storage_options=sizes, launch_period=year,
                               processor=f"Apple {chip[1]}" if chip else None, manufacturer_spec_url=spec)


def surface_products(path):
    for row in document(path).xpath("//table//tr[td]"):
        cells = [compact(col) for col in row.xpath("./td")]
        if len(cells) != 3 or not re.match(r"Surface (?:Pro|Go|3)\b", cells[0]):
            continue
        device, system_model, sku = cells
        if re.fullmatch(r"Surface_[A-Za-z0-9_+]+", sku):
            yield portable("Tablet", sku, "Microsoft", SURFACE,
                           product_name=device, system_model=system_model)


def samsung_products(folder):
    manifest = folder / "samsung-manifest.json"
    if not manifest.exists():
        return
    for url, filename in read(manifest):
        doc = document(folder / "samsung-pages" / filename)
        if urlsplit(url).netloc != "www.samsung.com":
            continue
        result = re.search(r"\b(SM-[XTP][0-9A-Z]{5,18})\b", url, re.I)
        title = clean(doc.findtext(".//title"))
        if not result or not re.search(r"Galaxy\s+Tab\b", title, re.I):
            continue
        code = result[1].upper()
        if code not in doc.xpath("string(//head)").upper() and code not in (
            html.tostring(doc, encoding="unicode").upper()
        ):
            continue
        names = capacities(title)
        yield portable("Tablet", code, "Samsung", url, product_name=title.split("|")[0].strip(),
                       storage_options=names[:1])


def asus_products(folder):
    for key, suffix, kind in (
        ("asus", "rog-ally-x-2024", "HandheldPC"), ("asus-ally", "rog-ally-2023", "HandheldPC"),
        ("asus-xbox", "rog-xbox-ally-2025", "HandheldPC"), ("asus-xbox-x", "rog-xbox-ally-x-2025", "HandheldPC"),
        ("asus-flow", "", "Tablet"),
    ):
        path = folder / (key + ".html")
        if not path.exists():
            continue
        elements = document(path).xpath('//*[@data-sku][@data-spec][@data-modelname]')
        models = defaultdict(dict)
        for entry in elements:
            sku = entry.get("data-sku")
            label = clean(entry.get("data-spec")).casefold()
            if not sku or label not in {"processor", "memory", "storage", "operating system"}:
                continue
            models[sku][label] = entry
        for model, specs in models.items():
            if not {"processor", "memory", "storage"} <= specs.keys():
                continue
            cpu_node = specs["processor"].xpath('.//*[contains(@class,"descriptionItemValue")]')
            cpu = compact(cpu_node[0]) if cpu_node else compact(specs["processor"]).removeprefix("Processor").strip()
            cpu = re.split(r"\s+Processor\b|\s+GPU:", cpu, maxsplit=1, flags=re.I)[0]
            ram = compact(specs["memory"]).removeprefix("Memory").strip()
            disk = capacities(compact(specs["storage"]))
            if not disk or not cpu or not CAPACITY.search(ram):
                continue
            os = compact(specs["operating system"]).removeprefix("Operating System").strip() if "operating system" in specs else ""
            url = (ROG + suffix + "/spec/") if suffix else "https://rog.asus.com/laptops/rog-flow/rog-flow-z13-2025/spec/"
            yield portable(kind, model, "ASUS", url, product_name=specs["processor"].get("data-modelname"),
                           processor=cpu, memory_options=[ram], storage_options=disk, operating_system=os)


def announced_products():
    for model, brand, url, specs in (
        ("Steam Deck OLED", "Valve", "https://www.steamdeck.com/en/tech",
         dict(processor="AMD Zen 2 APU", system_memory_gb=16, storage_options=["512 GB NVMe SSD", "1 TB NVMe SSD"],
              screen_size_in=7.4, operating_system="SteamOS 3")),
        ("Nitro Blaze 7 GN771", "Acer", "https://news.acer.com/acer-debuts-its-first-handheld-gaming-pc-the-nitro-blaze-7",
         dict(processor="AMD Ryzen 7 8840HS", system_memory_gb=16, screen_size_in=7, operating_system="Windows 11 Home")),
        ("Claw 8 AI+ A2VM-001US", "MSI", "https://storage-asset.msi.com/specSheet/us/hh/Claw%208%20AI%2B%20A2VM-001US.pdf",
         dict(processor="Intel Core Ultra 7 258V", system_memory_gb=32, storage_options=["1 TB NVMe SSD"], screen_size_in=8)),
        ("Claw 8 AI+ A2VM-006UK", "MSI", "https://storage-asset.msi.com/specSheet/uk/hh/Claw%208%20AI%2B%20A2VM-006UK.pdf",
         dict(processor="Intel Core Ultra 7 258V", screen_size_in=8)),
        ("Claw A8 BZ2EM-065US", "MSI", "https://storage-asset.msi.com/specSheet/us/hh/Claw%20A8%20BZ2EM-065US.pdf",
         dict(processor="AMD Ryzen Z2 Extreme", screen_size_in=8)),
        ("Claw A8 BZ2EM-022PH", "MSI", "https://storage-asset.msi.com/specSheet/ph/hh/Claw%20A8%20BZ2EM-022PH.pdf",
         dict(processor="AMD Ryzen Z2 Extreme", storage_options=["1 TB NVMe SSD"], screen_size_in=8)),
        ("WIN 4 (2025)", "GPD", "https://www.gpd.hk/gpdwin42025techspecs",
         dict(processor_options=["AMD Ryzen AI 9 HX 370", "AMD Ryzen 7 8840U"], screen_size_in=6)),
        ("WIN Max 2 (2025)", "GPD", "https://www.gpd.hk/gpdwinmax22025techspecs",
         dict(memory_options=["32 GB", "64 GB"], storage_options=["1 TB SSD", "2 TB SSD"])),
        ("KUN", "AYANEO", "https://store.ayaneo.com/article/784",
         dict(processor="AMD Ryzen 7 7840U", screen_size_in=8.4)),
        ("SLIDE", "AYANEO", "https://www.ayaneo.com/product/AYANEO-SLIDE.html",
         dict(processor="AMD Ryzen 7 7840U", operating_system="Windows")),
        ("X1 Intel Core Ultra 155H", "ONEXPLAYER", "https://onexplayerstore.com/products/x1-155h",
         dict(processor="Intel Core Ultra 7 155H", screen_size_in=10.95)),
    ):
        yield portable("HandheldPC", model, brand, url, **specs)
    yield portable("Tablet", "Latitude 7350 Detachable", "Dell",
                   "https://www.dell.com/en-us/shop/laptop-computers/spd/latitude7350det/7350_reg_02")


@lru_cache(maxsize=2048)
def dmi_brand(value):
    return DMI_ALIASES.get(value.casefold(), manufacturer(value))


def dmi_products(path, vendors=DMI_VENDORS):
    for raw in path.read_bytes().decode("utf-8", errors="replace").split("\0"):
        components = raw.split("/")
        if len(components) != 4:
            continue
        form, maker, _, reported = components
        brand = dmi_brand(maker)
        if form not in DMI_TYPES or brand not in vendors:
            continue
        model = clean(reported)
        if "_" in model:
            head, tail = model.rsplit("_", 1)
            if tail and head.casefold().endswith(tail.casefold()):
                model = head
        if (not 3 <= len(model) <= 100 or INVALID.search(model)
                or re.search(r"[^\x20-\x7e]|[<>;{}@]", model)):
            continue
        handheld = (HANDHELD.search(model) or (brand == "AYANEO" and AYANEO_HANDHELDS.search(model))
                    or (brand == "AOKZOE" and re.match(r"^A[12]\b", model)))
        if not handheld and not (re.search(r"[A-Za-z]", model) and re.search(r"\d", model)):
            continue
        if not handheld and form == "Desktop" and not DESKTOP.search(model):
            continue
        if re.fullmatch(r"[0-9A-F]{12,}|[A-Z0-9]{22,}|[0-9A-F]{8}-[0-9A-F-]{20,}", model, re.I):
            continue
        kind = "HandheldPC" if handheld else "Tablet" if form == "Tablet" else "Computer"
        if brand == "Valve" and model in {"Jupiter", "Galileo"}:
            # The Steam Deck product card already represents these DMI board aliases.
            continue
        path_url = f"https://github.com/linuxhw/DMI/tree/{DMI_REV}/{quote(raw)}"
        yield make_part(kind, model, brand, path_url,
                        device_type=FORM.get(kind, DMI_TYPES[form]), reported_model=reported if model != reported else None)


def identity_set(part):
    maker = dmi_brand(part.get("manufacturer", ""))
    values = [identity(maker, value) for value in keys(part)]
    return {(brand, model) for brand, model in values if brand and model}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    args = parser.parse_args()
    path = args.snapshots
    official = [
        *apple_products(path / "apple.html"), *surface_products(path / "surface.html"),
        *samsung_products(path), *asus_products(path), *announced_products(),
    ]
    dmi = list(dmi_products(path / "dmi-directories.nul"))
    group_brands = {brand for product in official + dmi if product for brand, _ in identity_set(product)}
    catalog = ROOT / "catalog"
    index_path = catalog / "index.json"
    sources = [entry for entry in read(index_path) if entry["file"] not in FILES]
    baseline = read(ROOT / "data.json")
    existing = set()
    count = len(baseline)

    def add_existing(parts):
        for part in parts:
            if identity(dmi_brand(part.get("manufacturer", "")), "")[0] in group_brands:
                existing.update(identity_set(part))

    add_existing(baseline)
    for group in read(ROOT / "reference-data.json")["groups"]:
        count += len(group["products"])
        add_existing(group["products"])
    for source in sources:
        entries = read(catalog / source["file"])
        if len(entries) != source["count"]:
            raise ValueError(f"Count mismatch: {source['file']}")
        count += len(entries)
        add_existing(entries)
    for record_file in (ROOT / "identifiers/records").glob("*.json"):
        for maker, model, *_ in read(record_file):
            brand = dmi_brand(maker)
            if identity(brand, "")[0] in group_brands:
                existing.add(identity(brand, model))
    configs = ROOT / "configurations"
    for entry in read(configs / "oem-index.json")["families"]:
        brand = entry["key"].removeprefix("OEM_").lower()
        if brand in group_brands:
            for model, *_ in read(configs / (entry["key"] + ".json")):
                existing.add((brand, normalized_code(model).casefold()))

    for filename, candidates in zip(FILES, (official, dmi)):
        entries = []
        for part in candidates:
            if not part or not (identities := identity_set(part)) or identities & existing:
                continue
            existing.update(identities)
            entries.append(part)
        if not entries:
            raise ValueError(f"No usable entries for {filename}")
        entries.sort(key=lambda part: (part["manufacturer"].casefold(), part["model"].casefold()))
        (catalog / filename).write_text("[\n" + ",\n".join(
            json.dumps(part, ensure_ascii=False, separators=(",", ":")) for part in entries
        ) + "\n]\n")
        name, kind = FILES[filename]
        sources.append(dict(file=filename, name=name, kind=kind, count=len(entries)))
        count += len(entries)
        print(filename, len(entries), dict(Counter(part["type"] for part in entries)),
              len({part["manufacturer"] for part in entries}), flush=True)

    index_path.write_text(json.dumps(sources, ensure_ascii=False, indent=2) + "\n")
    identifier_path = ROOT / "identifiers/index.json"
    data = read(identifier_path)
    data["base_count"] = count
    write(identifier_path, data)


if __name__ == "__main__":
    main()
