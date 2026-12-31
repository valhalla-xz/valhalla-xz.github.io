"""Build the expansion from public catalogue snapshots in a local directory."""

import argparse
import csv
import gzip
import json
import re
import unicodedata
from collections import Counter
from html import unescape
from pathlib import Path

from build_reference_catalog import (
    BRAND_PATTERN, GROUPS, ROOT, SOURCE_ROOT, load_products, positive,
)

SOURCES = {
    "usb": ("USB-IF", "official"),
    "wifi": ("Wi-Fi Alliance", "official"),
    "energy-star": ("ENERGY STAR", "official"),
    "ubuntu": ("Canonical", "official"),
    "pc-parts": ("PC Part Dataset", "reference"),
    "best-buy": ("Best Buy Open Data", "reference"),
}

PC_PARTS = {
    "cpu": ("CPU", {"core_count": "cores", "core_clock": "base_clock_ghz",
                    "boost_clock": "boost_clock_ghz", "microarchitecture": "architecture",
                    "graphics": "integrated_graphics"}),
    "video-card": ("GPU", {"chipset": "gpu_chip", "memory": "vram_gb", "length": "length_mm"}),
    "motherboard": ("Motherboard", {"socket": "socket", "form_factor": "form_factor",
                                   "max_memory": "max_memory_gb", "memory_slots": "ram_slots"}),
    "monitor": ("Monitor", {"screen_size": "screen_size_in", "resolution": "resolution",
                            "refresh_rate": "refresh_rate_hz", "panel_type": "panel_type"}),
    "external-hard-drive": ("ExternalStorage", {"type": "device_type", "interface": "connection_type",
                                               "capacity": "capacity_gb"}),
    "fan-controller": ("FanController", {"channels": "channels", "channel_wattage": "channel_output_w",
                                          "pwm": "pwm", "form_factor": "form_factor"}),
    "optical-drive": ("OpticalDrive", {"bd": "bd_read_speed", "dvd": "dvd_read_speed",
                                       "cd": "cd_read_speed"}),
    "sound-card": ("SoundCard", {"channels": "channels", "digital_audio": "audio_bits",
                                 "chipset": "chipset", "interface": "connection_type"}),
    "speakers": ("Speakers", {"configuration": "speaker_configuration", "wattage": "rated_output_w"}),
    "thermal-paste": ("ThermalPaste", {"amount": "weight_g"}),
    "ups": ("UPS", {"capacity_w": "rated_output_w", "capacity_va": "rated_output_va"}),
    "webcam": ("Webcam", {"resolutions": "video_modes", "connection": "connection_type",
                          "focus_type": "focus_type", "fov": "view_angle_deg"}),
    "wired-network-card": ("NetworkCard", {"interface": "connection_type"}),
    "wireless-network-card": ("NetworkCard", {"interface": "connection_type", "protocol": "wifi_standard"}),
}

BRAND_ALIASES = {
    "asustek": "ASUS", "asus": "ASUS", "hewlett packard": "HP", "hewlett-packard": "HP",
    "hp": "HP", "dell": "Dell", "lenovo": "Lenovo", "acer": "Acer",
    "samsung": "Samsung", "micro-star": "MSI", "msi": "MSI", "gigabyte": "GIGABYTE",
    "lg electronics": "LG", "lg": "LG", "tp-link": "TP-Link", "tplink": "TP-Link",
    "sonicwall": "SonicWall", "d-link": "D-Link", "dlink": "D-Link", "netgear": "NETGEAR",
    "intel": "Intel", "apple": "Apple", "cisco": "Cisco", "motorola": "Motorola",
    "sony": "Sony", "canon": "Canon", "seiko epson": "Epson", "epson": "Epson",
    "creative labs": "Creative", "viewsonic": "ViewSonic", "zebra technologies": "Zebra",
    "belkin international": "Belkin", "belkin": "Belkin", "logitech": "Logitech",
}

GENERIC = re.compile(r"^(?:n/?a|none|unknown|generic|default|product|model|test|various|not applicable|tbd)$", re.I)
REGION_SUFFIX = re.compile(r"(?:[-_/](?:US|UK|EU|JP|CN|AU|CA|KR|TW)|\s*\((?:US|UK|EU|JP|CN|AU|CA|KR|TW)\))$", re.I)


def clean(value):
    return " ".join(unescape(str(value or "")).replace("™", "").replace("®", "").split())


def canonical_brand(value):
    brand = clean(value).replace("_", " ")
    for prefix, name in BRAND_ALIASES.items():
        if brand.casefold() == prefix or brand.casefold().startswith((prefix + " ", prefix + ",")):
            return name
    return brand


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def identity(brand, model):
    model = clean(model)
    brand = canonical_brand(brand).casefold()
    model = re.sub(r"^" + re.escape(brand) + r"\s+", "", model, flags=re.I) if brand else model
    return normalize(brand), normalize(REGION_SUFFIX.sub("", model))


def make_part(kind, model, brand, url, **attributes):
    model, brand = clean(model), canonical_brand(brand)
    if not (model and brand and 2 <= len(model) <= 140 and not GENERIC.fullmatch(model)):
        return None
    return dict(type=kind, model=model, manufacturer=brand, source_url=url,
                **{key: value for key, value in attributes.items() if value not in (None, "", [])})


def usb_class(category):
    category = category.casefold()
    for word, kind in (("printer", "Printer"), ("camera", "Camera"), ("scanner", "Scanner"),
                       ("hub", "Hub"), ("keyboard", "Keyboard"), ("mouse", "Mouse"),
                       ("storage", "ExternalStorage"), ("cable assembly", "Cable"),
                       ("connector", "Cable"), ("power brick", "Charger")):
        if word in category:
            return kind
    return "USBDevice"


def usb(directory):
    raw = json.loads((directory / "usb-all.out").read_text())
    for row in raw.values():
        model = clean(row.get("field_usb_model_part_number"))
        name = clean(row.get("name"))
        # A certification may cover a list. Use a single explicit model or
        # a specific product name, leaving multi-model and generic entries out.
        if not model or GENERIC.fullmatch(model) or model in {"-", "*"}:
            if not re.search(r"\b[A-Z]{1,8}[- ]?\d{2,}[A-Z0-9-]*\b", name, re.I):
                continue
            model = name
        if re.search(r"[,;]|\s/\s|[*?]", model) or re.fullmatch(r"\d+[.]\d+|[-–]", model):
            continue
        category = next((clean(row[k]) for k in (
            "field_cable_marketing_category", "field_device_category",
            "field_pd_silicon_and_brick_marke", "field_silicon_marketing_categori"
        ) if row.get(k)), "USB")
        test_id = clean(row.get("device_tid"))
        if row.get("field_device_status") != "Pass" or not test_id.isdecimal():
            continue
        speed = next((clean(row[k]) for k in (
            "field_usb_cable_max_speed", "field_connector_max_speed", "field_maximum_speed_of_the_produ"
        ) if row.get(k)), "")
        yield make_part(usb_class(category), model, row.get("device_company_view_field"),
                        "https://www.usb.org/products", certification_id=test_id,
                        certificate_date=clean(row.get("global_pass_date"))[:10],
                        device_type=category.split(">")[-1].strip(), usb_speed=speed,
                        connection_type=clean(row.get("field_usb_device_connector_type") or row.get("field_usb_connector")))


def wifi(directory):
    files = [directory / "wifi-download.out", *sorted(directory.glob("wifi-*.csv"))]
    for file in files:
        with file.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                model = clean(row.get("Model Number"))
                cid = clean(row.get("CID"))
                category = clean(row.get("Category"))
                if (not re.fullmatch(r"WFA\d+", cid) or not model or
                        re.search(r"[,;]|[*?]", model) or len(model) > 80):
                    continue
                if category == "Other" or re.search(r"\breference (?:design|platform)\b", row.get("Product") or "", re.I):
                    continue
                kind = {"Routers": "Networking", "Phones": "Mobile",
                        "Televisions & Set Top Boxes": "AV", "Smart Home": "SmartHome"}.get(category, "WiFiDevice")
                standards = []
                for key, value in row.items():
                    if key and key.startswith("Wi-Fi CERTIFIED") and value == "Yes":
                        standards.append(clean(key).removeprefix("Wi-Fi CERTIFIED "))
                yield make_part(kind, model, row.get("Brand"),
                                f"https://www.wi-fi.org/product-finder?keywords={cid}",
                                product_name=clean(row.get("Product")), device_type=category,
                                certificate_date=row.get("Date of Last Certification"),
                                frequency_bands=row.get("Frequency Band(s)"),
                                wifi_standards=standards, certification_id=cid)


def energy_star(directory):
    for filename, group, kind in (("energy-pc.out", "computers", "Computer"),
                                   ("energy-server.out", "enterprise-servers", "Server")):
        rows = json.loads((directory / filename).read_text())
        for row in rows:
            model = clean(row.get("model_number"))
            if re.search(r"[*#,;]|\s/\s", model) or len(model) > 80:
                continue
            registry_id = clean(row.get("pd_id"))
            if not registry_id.isdecimal():
                continue
            yield make_part(kind, model, row.get("brand_name"),
                            f"https://www.energystar.gov/productfinder/product/certified-{group}/details/{registry_id}",
                            device_type=row.get("type") or row.get("product_form_factor"),
                            processor=row.get("processor_name"), system_memory_gb=row.get("system_memory_ram_gb"),
                            os=row.get("operating_system_name"), certification_id=registry_id)


def ubuntu(directory):
    data = json.loads((directory / "canonical.out").read_text())
    for row in data["results"]:
        identifier = row.get("canonical_id", "")
        category = row.get("category", "")
        if not re.fullmatch(r"\d{6}-\d+", identifier):
            continue
        kind = "Server" if category == "Server" else "Computer"
        if category not in {"Laptop", "Desktop", "Server", "Workstation"}:
            continue
        yield make_part(kind, row.get("model"), row.get("make"), f"https://ubuntu.com/certified/{identifier}",
                        device_type=category, os=row.get("release"), certification_id=identifier,
                        certificate_date=(row.get("completed") or "")[:10])


def best_buy(directory):
    allowed = {
        "Computers & Tablets": ("Computer", {"Software"}),
        "Cell Phones": ("Mobile", {"Refurbished & Pre-Owned Phones"}),
        "Audio": ("AudioDevice", set()),
        "Cameras & Camcorders": ("Camera", {"Binoculars, Telescopes & Optics", "Trail Cameras & Rangefinders"}),
        "TV & Home Theater": ("AV", {"TV Stands, Mounts & Furniture"}),
        "Wearable Technology": ("Wearable", {"Pet Tracking Devices"}),
        "Connected Home & Housewares": ("SmartHome", set()),
    }
    with gzip.open(directory / "bestbuy-products.out", "rt", encoding="utf-8") as stream:
        products = json.load(stream)
    for row in products:
        model = clean(row.get("model"))
        name = clean(row.get("name"))
        path = [c["name"] for c in row.get("category") or []]
        if (len(path) < 2 or path[0] not in allowed or not model or
                re.search(r"\b(refurbished|pre-owned)\b", name, re.I)):
            continue
        kind, exclude = allowed[path[0]]
        if path[1] in exclude or any(re.search(r"\b(Software|Cases|Covers|Sleeves|Gift Cards|Furniture)\b", c) for c in path[1:]):
            continue
        if path[0] == "Connected Home & Housewares" and path[1] not in {
            "Connected Home", "Office Electronics", "Scanners, Faxes & Copiers"
        }:
            continue
        if any("Printer" in c for c in path):
            kind = "Printer"
        elif any("Networking" in c for c in path):
            kind = "Networking"
        elif any("Monitor" in c for c in path):
            kind = "Monitor"
        elif any("Headphone" in c for c in path):
            kind = "Headphones"
        elif "Accessories" in path[1]:
            kind = "Accessory"
        sku = row.get("sku")
        if not sku or not row.get("manufacturer"):
            continue
        yield make_part(kind, model, row["manufacturer"],
                        "https://github.com/BestBuyAPIs/open-data-set/blob/007fab14a0d429fb9d550085888015343c61da3d/products.json.gz",
                        retailer_sku=str(sku), product_name=name, device_type=path[-1])


def pc_parts(directory, baseline):
    for slug, kind in GROUPS.items():
        incorporated = baseline.get(slug, set())
        for row in load_products(slug, directory / "pcpp"):
            line = row["source_line"]
            if line in incorporated:
                continue
            yield dict(row, type=kind, source_url=f"{SOURCE_ROOT}{slug}.jsonl#L{line}", variant=True)

    for slug, (kind, fields) in PC_PARTS.items():
        with (directory / "pcpp" / f"{slug}.jsonl").open(encoding="utf-8") as stream:
            for line, raw in enumerate(stream, 1):
                if not raw.strip():
                    continue
                row = json.loads(raw)
                name = clean(row.get("name"))
                match = BRAND_PATTERN.match(name)
                if not name:
                    continue
                brand = match[0] if match else ""
                if not brand:
                    # A known leading make must be present for exact matching
                    # against official products from the other sources.
                    continue
                details = {column: row.get(field) for field, column in fields.items()}
                if kind == "Monitor" and isinstance(details["resolution"], list):
                    details["resolution"] = " × ".join(map(str, details["resolution"]))
                if not any(v not in (None, "", []) for v in details.values()):
                    continue
                yield make_part(kind, name, brand, f"{SOURCE_ROOT}{slug}.jsonl#L{line}", **details)

    with (directory / "pcpp" / "internal-hard-drive.jsonl").open(encoding="utf-8") as stream:
        for line, raw in enumerate(stream, 1):
            if not raw.strip():
                continue
            row = json.loads(raw)
            if not positive(row.get("type")) or not positive(row.get("capacity")):
                continue
            name = clean(row.get("name"))
            match = BRAND_PATTERN.match(name)
            if match:
                yield make_part("HardDrive", name, match[0],
                                f"{SOURCE_ROOT}internal-hard-drive.jsonl#L{line}",
                                capacity_gb=row["capacity"], drive_rpm=row["type"],
                                connection_type=row.get("interface"), form_factor=row.get("form_factor"),
                                variant=True)


def write_catalog(target, directory):
    official = json.loads((ROOT / "data.json").read_text())
    reference = json.loads((ROOT / "reference-data.json").read_text())
    baseline = {Path(group["source_file"]).stem: {p["source_line"] for p in group["products"]}
                for group in reference["groups"]}
    count = len(official) + sum(map(len, baseline.values()))
    identities = {identity(p.get("manufacturer", ""), p["model"]) for p in official}
    for part in official:
        if part.get("part_number"):
            identities.add(identity(part.get("manufacturer", ""), part["part_number"]))
    for group in reference["groups"]:
        identities.update(identity(p.get("manufacturer", ""), p["model"]) for p in group["products"])

    output = ROOT / "catalog"
    sources = []
    products = {}
    for slug, records in (
        ("energy-star", energy_star(directory)), ("ubuntu", ubuntu(directory)),
        ("wifi", wifi(directory)), ("usb", usb(directory)), ("pc-parts", pc_parts(directory, baseline)),
        ("best-buy", best_buy(directory)),
    ):
        selected = []
        variants = set()
        for part in records:
            if count >= target:
                break
            if part is None:
                continue
            key = identity(part.get("manufacturer", ""), part["model"])
            if not key[1]:
                continue
            if part.pop("variant", False):
                signature = key, json.dumps({k: v for k, v in part.items() if k not in (
                    "source_line", "source_url", "model", "manufacturer")}, sort_keys=True)
                if signature in variants:
                    continue
                variants.add(signature)
            elif key in identities:
                continue
            identities.add(key)
            selected.append(part)
            count += 1
        if not selected:
            continue
        source_name, kind = SOURCES[slug]
        filename = f"{slug}.json"
        products[filename] = selected
        sources.append({"file": filename, "name": source_name, "kind": kind, "count": len(selected)})
        print(slug, len(selected), dict(Counter(p["type"] for p in selected)), flush=True)
    if count < target:
        raise ValueError(f"Only {count:,} distinct products are available for target {target:,}.")
    output.mkdir(exist_ok=True)
    for filename, selected in products.items():
        (output / filename).write_text("[\n" + ",\n".join(
            json.dumps(part, ensure_ascii=False, separators=(",", ":")) for part in selected) + "\n]\n",
            encoding="utf-8")
    (output / "index.json").write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
    print(f"Total: {count:,} (target {target:,})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot_directory", type=Path)
    parser.add_argument("--target", type=int, default=100000)
    args = parser.parse_args()
    write_catalog(args.target, args.snapshot_directory)


if __name__ == "__main__":
    main()
