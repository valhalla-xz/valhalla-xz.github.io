"""Add PC-only catalogue shards from the snapshots documented in catalog/PC-SOURCES.md."""

import argparse
import json
import re
import tarfile
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree

from build_catalog_extension import ROOT, canonical_brand, clean, identity, make_part, normalize

BUILDCORES_REV = "ef7e601b78875a931a4ad9fa1ccce7000f3e5ecf"
SMART_REV = "cd6494d06b41f16820ff4268cb9edbb77565190e"
SOURCES = {
    "pc-lenovo.json": ("Lenovo PSREF", "official"),
    "pc-dell.json": ("Dell Driver Pack / PC Catalog", "official"),
    "pc-opendb-components.json": ("BuildCores OpenDB", "reference"),
    "pc-opendb-peripherals.json": ("BuildCores OpenDB", "reference"),
    "pc-smart.json": ("Linux Hardware Project SMART", "reference"),
}

COMPONENTS = {
    "CPU": ("CPU", {"socket": "socket", "microarchitecture": "architecture"}),
    "GPU": ("GPU", {"chipset": "gpu_chip", "memory": "vram_gb", "memory_type": "vram_type",
                    "interface": "pcie", "length": "length_mm", "total_slot_width": "slot_width"}),
    "Motherboard": ("Motherboard", {"socket": "socket", "form_factor": "form_factor",
                                   "chipset": "chipset"}),
    "RAM": ("Memory", {"ram_type": "memory_type", "speed": "transfer_rate_mt_s",
                       "capacity": "capacity_gb", "cas_latency": "cas_latency",
                       "form_factor": "form_factor"}),
    "Storage": ("Storage", {"capacity": "capacity_gb", "form_factor": "form_factor",
                            "interface": "storage_interface", "rpm": "drive_rpm"}),
    "PSU": ("PowerSupply", {"wattage": "rated_output_w", "form_factor": "form_factor",
                           "efficiency_rating": "efficiency_rating", "modular": "modular",
                           "length": "length_mm"}),
    "PCCase": ("Case", {"form_factor": "form_factor", "side_panel": "side_panel",
                       "volume": "volume_l", "max_video_card_length": "max_gpu_length_mm",
                       "max_cpu_cooler_height": "max_cpu_cooler_height_mm",
                       "supported_motherboard_form_factors": "supported_board_sizes",
                       "supported_power_supply_form_factors": "supported_psu_sizes"}),
    "CPUCooler": ("CPUCooler", {"radiator_size": "radiator_mm", "cpu_sockets": "supported_sockets",
                               "height": "height_mm"}),
    "CaseFan": ("CaseFan", {"size": "fan_size_mm", "pwm": "pwm", "connector": "connection_type"}),
    "NetworkCard": ("NetworkCard", {"interface": "connection_type"}),
    "SoundCard": ("SoundCard", {"interface": "connection_type", "channels": "channels"}),
    "ThermalCompound": ("ThermalPaste", {}),
}
PERIPHERALS = {
    "Monitor": ("Monitor", {"screen_size": "screen_size_in", "refresh_rate": "refresh_rate_hz",
                           "panel_type": "panel_type", "connectors": "display_interfaces",
                           "adaptive_sync": "adaptive_sync"}),
    "Keyboard": ("Keyboard", {"switch": "switches", "size": "keyboard_style",
                              "layout": "keyboard_layout", "backlighting": "backlight",
                              "connectivity": "connection_type"}),
    "Mouse": ("Mouse", {"sensor_type": "tracking_method", "max_dpi": "max_dpi",
                        "connectivity": "connection_type"}),
    "Webcam": ("Webcam", {"connectivity_type": "connection_type"}),
    "CaptureCard": ("CaptureCard", {"interface": "connection_type"}),
    "Laptop": ("Computer", {}),
    "PrebuiltDesktop": ("Computer", {}),
}

DELL_PC = re.compile(
    r"^(?:Dell[ -]+)?(?:Latitude|OptiPlex|Precision|XPS|Alienware|Inspiron|Vostro|"
    r"Studio|Dimension|Dell Pro|Dell Plus|G[357]|Pro (?:Max|Micro|Slim|Tower|"
    r"Desktop|Laptop|Rugged|1[346]))\b", re.I
)
UNKNOWN = re.compile(r"^(?:unknown|unspecified|n/?a|none|null|not specified|-)$", re.I)
ACCESSORY = re.compile(
    r"keycap set|replacement keycaps|keyboard cover|keyboard case|keyboard switches|mouse feet|"
    r"grip tape|monitor arm|monitor stand|monitor mount|privacy screen|remote control", re.I
)
LICENSED_PATH = f"https://github.com/buildcores/buildcores-open-db/blob/{BUILDCORES_REV}"
BRANDS = {
    "wd": "Western Digital", "wdc": "Western Digital", "western digital": "Western Digital",
    "seagate technology": "Seagate", "asrock inc.": "ASRock", "lenovo group limited": "Lenovo",
}


def brand_name(value):
    brand = canonical_brand(value)
    return BRANDS.get(brand.casefold(), brand)


def model_code(value):
    value = clean(value)
    if (3 <= len(value) <= 65 and re.search(r"\d", value) and
            not re.fullmatch(r"[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}", value, re.I) and
            not re.fullmatch(r"(?:\d+(?:\.\d+)?\s*(?:TB|GB|MB|W|Hz|MHz)|0+)", value, re.I) and
            "..." not in value and "…" not in value):
        return value
    return ""


def known(value):
    if isinstance(value, str):
        value = clean(value)
        return value if value and not UNKNOWN.fullmatch(value) else None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if value > 0 else None
    if isinstance(value, list):
        return [item for item in (known(entry) for entry in value) if item]
    return None


def project(mapping, fields):
    return {name: known(mapping.get(key)) for key, name in fields.items()}


def opendb_specs(category, row, fields):
    specs = project(row, fields)
    if category == "CPU":
        values = row.get("specifications") or {}
        specs.update(project(row.get("cores") or {}, {
            "total": "cores", "threads": "threads", "performance": "p_cores",
            "efficiency": "e_cores",
        }))
        specs.update(project((row.get("clocks") or {}).get("performance") or {}, {
            "base": "base_clock_ghz", "boost": "boost_clock_ghz",
        }))
        specs["power_w"] = known(values.get("tdp"))
        specs["power_type"] = "TDP" if specs["power_w"] else None
        specs["integrated_graphics"] = known((values.get("integratedGraphics") or {}).get("model"))
    elif category == "GPU":
        specs["power_w"] = known(row.get("tdp"))
        specs["power_type"] = "TDP" if specs["power_w"] else None
    elif category == "Motherboard":
        specs.update(project(row.get("memory") or {}, {
            "max": "max_memory_gb", "ram_type": "memory_type", "slots": "ram_slots",
        }))
        slots = []
        for slot in row.get("pcie_slots") or []:
            lanes, count = known(slot.get("lanes")), known(slot.get("quantity"))
            if lanes and count:
                generation = known(slot.get("gen"))
                suffix = f"、Gen {generation}" if generation else ""
                slots.append(f"{count} × x{lanes}{suffix}")
        specs["pcie_slot_layout"] = slots
        specs["m2_slots"] = len(row.get("m2_slots") or []) or None
        specs["m2_interfaces"] = known(list(dict.fromkeys(
            slot.get("interface") for slot in row.get("m2_slots") or []
        )))
        ports = row.get("storage_devices") or {}
        specs["sata_ports"] = sum(known(ports.get(key)) or 0 for key in ("sata_6_gb_s", "sata_3_gb_s")) or None
    elif category == "RAM":
        specs.update(project(row.get("modules") or {}, {
            "quantity": "module_count", "capacity_gb": "module_capacity_gb",
        }))
    elif category in ("CPUCooler", "CaseFan"):
        specs["fan_rpm"] = list(dict.fromkeys(known([row.get("min_fan_rpm"), row.get("max_fan_rpm")])))
    elif category == "Monitor":
        resolution = row.get("resolution") or {}
        if known(resolution.get("horizontalRes")) and known(resolution.get("verticalRes")):
            specs["resolution"] = f"{resolution['horizontalRes']}×{resolution['verticalRes']}"
    elif category in ("Laptop", "PrebuiltDesktop"):
        specs["device_type"] = "ノートPC" if category == "Laptop" else "デスクトップPC"
    return {key: value for key, value in specs.items() if value not in (None, "", [])}


def opendb(directory):
    with tarfile.open(directory / "buildcores.tar.gz", "r|gz") as archive:
        for entry in archive:
            path = entry.name.split("/")
            if len(path) != 4 or path[1] != "open-db" or not entry.isfile() or not path[3].endswith(".json"):
                continue
            category = path[2]
            kinds = COMPONENTS if category in COMPONENTS else PERIPHERALS
            if category not in kinds:
                continue
            row = json.load(archive.extractfile(entry))
            metadata = row.get("metadata") or {}
            brand = brand_name(metadata.get("manufacturer"))
            name = clean(metadata.get("name"))
            codes = list(dict.fromkeys(code for value in metadata.get("part_numbers") or []
                                       if (code := model_code(value))))
            if not brand or not name or UNKNOWN.fullmatch(brand) or (not codes and not model_code(name)):
                continue
            if category in PERIPHERALS and ACCESSORY.search(name):
                continue
            kind, fields = kinds[category]
            specs = opendb_specs(category, row, fields)
            if category == "Storage":
                drive = clean(row.get("storage_type")).upper()
                if drive not in {"HDD", "SSD", "SSHD"}:
                    continue
                kind = "Storage" if drive == "SSD" else "HardDrive"
                specs["device_type"] = drive
            source = "components" if kinds is COMPONENTS else "peripherals"
            part = make_part(kind, name, brand, f"{LICENSED_PATH}/{'/'.join(path[1:])}",
                             part_number=codes, **specs)
            if part:
                yield f"pc-opendb-{source}.json", part


def lenovo(directory):
    classes = json.loads((directory / "lenovo.out").read_text())["data"]["ProductClassificationList"]
    groups = {"Laptops": "ノートPC", "Desktops & AIOs": "デスクトップ・一体型PC",
              "Workstations": "ワークステーション", "Monitors": "PCモニター"}
    for group in classes:
        name = group["ClassificationName"]
        if name not in groups:
            continue
        for line in group["ProductLineList"]:
            for series in line["ProductSeriesList"]:
                for item in series["ProductList"]:
                    key = item["ProductKey"]
                    if not re.fullmatch(r"[\w.-]+", key, re.ASCII):
                        continue
                    part = make_part("Monitor" if name == "Monitors" else "Computer",
                                     item["ProductName"], "Lenovo", f"https://psref.lenovo.com/product/{key}",
                                     device_type=groups[name], product_series=series["SeriesName"])
                    if part:
                        yield "pc-lenovo.json", part


def dell(directory):
    packs = [
        ("dell.xml", "https://downloads.dell.com/catalog/DriverPackCatalog.cab"),
        ("dell-pc.xml", "https://downloads.dell.com/catalog/CatalogPC.cab"),
    ]
    models = {}
    for filename, link in packs:
        for _, element in ElementTree.iterparse(directory / filename, events=("end",)):
            tag = element.tag.rsplit("}", 1)[-1]
            if tag == "Model":
                system = element.get("systemID", "").upper()
                model = element.get("name") or next(
                    (item.text for item in element if item.get("lang") == "en"), ""
                )
                model = re.sub(r"^Dell\s+(?!Pro\b|Plus\b)", "", clean(model.replace("-", " ")), flags=re.I)
                if re.fullmatch(r"[0-9A-F]{4}", system) and DELL_PC.match(model) and re.search(r"\d", model):
                    key = identity("Dell", model)
                    if key not in models:
                        models[key] = make_part("Computer", model, "Dell", link, system_id=[])
                    part = models[key]
                    identifiers = part.setdefault("system_id", [])
                    # Only list IDs documented by the source link on the card.
                    if part["source_url"] == link and system not in identifiers:
                        identifiers.append(system)
            elif tag not in ("Display",):
                element.clear()
    for part in models.values():
        yield "pc-dell.json", part


def smart(directory):
    link = f"https://github.com/linuxhw/SMART/blob/{SMART_REV}/README.md"
    kind = None
    for number, line in enumerate((directory / "smart-pinned.md").read_text().splitlines(), 1):
        if line in ("HDD by Model", "SSD by Model"):
            kind = "HardDrive" if line.startswith("HDD") else "Storage"
        elif line in ("HDD by Vendor", "SSD by Vendor"):
            kind = None
        if not kind or not line.startswith("|"):
            continue
        cells = [value.strip() for value in line.strip("|").split("|")]
        if len(cells) != 7:
            continue
        maker, model, size = cells[:3]
        if not model_code(model) or not re.fullmatch(r"[\w.()+/-]+", model) or not maker.isalpha():
            continue
        capacity = re.fullmatch(r"(\d+(?:\.\d+)?) (MB|GB|TB)", size)
        if not capacity:
            continue
        value, unit = capacity.groups()
        reported_gb = round(float(value) * {"MB": 0.001, "GB": 1, "TB": 1000}[unit], 3)
        part = make_part(kind, model, brand_name(maker), f"{link}#L{number}", reported_capacity_gb=reported_gb)
        if part:
            yield "pc-smart.json", part


def model_keys(brand, models):
    return {key for model in models if model and (key := identity(brand_name(brand), model))[1]}


def part_keys(part):
    codes = part.get("part_number") or []
    if isinstance(codes, str):
        codes = [codes]
    return model_keys(part.get("manufacturer", ""), [part["model"], *codes])


def read(path):
    return json.loads(path.read_text())


def write(path, value, **options):
    path.write_text(json.dumps(value, ensure_ascii=False, **options) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    directory = parser.parse_args().snapshots
    catalog = ROOT / "catalog"
    manifest_path = catalog / "index.json"
    manifest = [source for source in read(manifest_path) if source["file"] not in SOURCES]
    official = read(ROOT / "data.json")
    reference = read(ROOT / "reference-data.json")["groups"]
    baseline_count = len(official) + sum(len(group["products"]) for group in reference)
    existing = set()
    for part in official:
        existing.update(part_keys(part))
    for group in reference:
        for part in group["products"]:
            existing.update(part_keys(part))
    for source in manifest:
        entries = read(catalog / source["file"])
        if len(entries) != source["count"]:
            raise ValueError(f"Count mismatch: {source['file']}")
        baseline_count += len(entries)
        for part in entries:
            existing.update(part_keys(part))
    for path in (ROOT / "identifiers/records").glob("*.json"):
        for brand, model, *_ in read(path):
            existing.update(model_keys(brand, [model]))

    additions = defaultdict(list)
    for products in (lenovo(directory), dell(directory), opendb(directory), smart(directory)):
        for filename, part in products:
            keys = part_keys(part)
            if not keys or keys & existing:
                continue
            existing.update(keys)
            additions[filename].append(part)

    if set(additions) != set(SOURCES):
        raise ValueError("Missing output shards. Check the snapshots and overlap with existing models.")
    for filename, (name, kind) in SOURCES.items():
        entries = additions[filename]
        entries.sort(key=lambda part: (part["manufacturer"].casefold(), part["model"].casefold()))
        (catalog / filename).write_text("[\n" + ",\n".join(
            json.dumps(part, ensure_ascii=False, separators=(",", ":")) for part in entries
        ) + "\n]\n")
        manifest.append(dict(file=filename, name=name, kind=kind, count=len(entries)))
        print(f"{filename}: {len(entries):,}")

    write(manifest_path, manifest, indent=2)
    identifier_path = ROOT / "identifiers/index.json"
    identifiers = read(identifier_path)
    identifiers["base_count"] = baseline_count + sum(map(len, additions.values()))
    write(identifier_path, identifiers, separators=(",", ":"))
    print(f"Total: {identifiers['base_count'] + identifiers['count']:,}")


if __name__ == "__main__":
    main()
