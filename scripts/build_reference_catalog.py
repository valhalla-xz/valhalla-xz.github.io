"""Build reference-data.json from the pinned PC Part Dataset JSONL files."""

import argparse
import io
import json
import re
import unicodedata
from itertools import zip_longest
from pathlib import Path
from urllib.request import urlopen

REVISION = "c52a04ca9465c83997ed335f7767b09a2005dd26"
REPOSITORY = "docyx/pc-part-dataset"
SOURCE_ROOT = f"https://github.com/{REPOSITORY}/blob/{REVISION}/data/jsonl/"
RAW_ROOT = f"https://raw.githubusercontent.com/{REPOSITORY}/{REVISION}/data/jsonl/"
ROOT = Path(__file__).resolve().parent.parent

# Prefer the four requested component groups. Fill the remaining places
# evenly from the other groups while preserving upstream order within each group.
GROUPS = {
    "memory": "Memory",
    "internal-hard-drive": "Storage",
    "power-supply": "PowerSupply",
    "case": "Case",
    "cpu-cooler": "CPUCooler",
    "case-fan": "CaseFan",
    "keyboard": "Keyboard",
    "mouse": "Mouse",
    "headphones": "Headphones",
}
PRIMARY_GROUPS = ("memory", "internal-hard-drive", "power-supply", "case")

BRANDS = (
    "ADATA", "Aerocool", "Acer", "Adesso", "Akasa", "Alphacool", "Antec", "AOC",
    "Apevia", "Apacer", "ARCTIC", "ASRock", "ASUS", "Audio-Technica", "Avexir",
    "be quiet!", "BenQ", "BitFenix", "Chieftec", "Cherry", "Cooler Master",
    "Corsair", "Cougar", "Creative", "Crucial", "DeepCool", "Dell", "Ducky",
    "DIYPC", "ENDORFY", "Enermax", "EVGA", "Fractal Design", "FSP Group", "FSP",
    "G.SKILL", "GALAX", "GeIL", "GIGABYTE", "Hitachi", "HP HyperX", "HP", "HyperX",
    "HYTE", "ID-COOLING", "In Win", "Intel", "JBL", "Jonsbo", "Kensington",
    "Keychron", "Kingston", "Kioxia", "Koss", "Lenovo", "Lexar", "Lian Li",
    "Logitech G", "Logitech", "Mad Catz", "MCHOSE", "Microsoft", "Montech", "MSI",
    "Mushkin", "Noctua", "NZXT", "OCZ", "OLOy", "Panasonic", "Patriot",
    "Phanteks", "Philips", "PNY", "Razer", "Rosewill", "Samsung", "SanDisk",
    "Scythe", "Seagate", "Seasonic", "Sennheiser", "Silicon Power", "SilverStone",
    "Skullcandy", "Sony", "SteelSeries", "Super Flower", "Supermicro",
    "TEAMGROUP", "Thermalright", "Thermaltake", "Toshiba", "Transcend", "Verbatim",
    "ViewSonic", "Western Digital", "XPG", "Zalman",
    "3M", "A4Tech", "Addlink", "AGI", "AKG", "Alpenföhn", "AMD", "Angelbird",
    "Anidees", "Apotop", "Apple", "Athenatech", "Astro", "Audeze", "Audiovox",
    "AZIO", "Azza", "Belkin", "Beyerdynamic", "Bitspower", "Biwin", "CiT",
    "Coby", "CoolMax", "CRYORIG", "DarkFlash", "Denon", "Diablotek", "DROP",
    "Dynatron", "EK", "Endgame Gear", "Evercool", "FanXiang", "Fantom",
    "Fastro", "Fellowes", "Filco", "Foxconn", "GameMax", "GAMDIAS", "Gelid",
    "Genius", "Glorious", "GOODRAM", "HEC", "HiFiMAN", "Iceberg Thermal",
    "Inland", "Integral", "Inter-Tech", "IOGEAR", "IQUNIX", "KeyTronic",
    "KFA2", "Kinesis", "KingBank", "KingSpec", "Kingwin", "Klevv", "KOLINK",
    "LC-Power", "LEPA", "Leopold", "Leven", "Lite-On", "Logisys",
    "MagniumGear", "Mars Gaming", "Masscool", "Memorex", "Micron", "Mionix",
    "MyDigitalSSD", "Nanoxia", "Neo Forza", "Netac", "Nextorage", "NoiseBlocker",
    "Noua", "NOX", "NuPhy", "Ocypus", "Orico", "OWC", "Panram", "Pareema",
    "Perixx", "Pioneer", "Plantronics", "Plextor", "PROXMEM", "Pulsar",
    "Pyle", "Raidmax", "RAIJINTEK", "Redragon", "ROCCAT", "Sabrent",
    "SAMA", "Sentey", "SHARKOON", "Shure", "SIIG", "SilentiumPC", "SilenX",
    "SK hynix", "SolidTek", "Sparkle", "StarTech", "Syba", "Targus",
    "Tecware", "Timetec", "Topower", "Topre", "Trust", "TRYX", "Turtle Beach",
    "upHere", "V7", "Vantec", "V-Color", "Vetroo", "VisionTek", "Wintec",
    "Wooting", "XClio", "XFX", "Xigmatek", "Xilence", "Xion", "Yamaha",
    "YEYIAN", "Zowie",
)
BRAND_PATTERN = re.compile(
    r"^(?:" + "|".join(map(re.escape, sorted(BRANDS, key=len, reverse=True))) + r")(?=\s|$)",
    re.IGNORECASE,
)
ALTERNATE_BRANDS = {"hp hyperx": "HyperX", "logitech g": "Logitech"}

FIELDS = {
    "case": {"type": "form_factor", "side_panel": "side_panel",
             "psu": "included_psu_w", "external_volume": "volume_l", "internal_35_bays": "bays_35"},
    "power-supply": {"type": "form_factor", "wattage": "rated_output_w",
                     "efficiency": "efficiency_rating", "modular": "modular"},
    "cpu-cooler": {"rpm": "fan_rpm", "noise_level": "noise_db", "size": "radiator_mm"},
    "case-fan": {"rpm": "fan_rpm", "noise_level": "noise_db", "size": "fan_size_mm",
                 "airflow": "airflow_cfm", "pwm": "pwm"},
    "keyboard": {"style": "keyboard_style", "switches": "switches", "backlit": "backlight",
                 "tenkeyless": "tenkeyless", "connection_type": "connection_type"},
    "mouse": {"tracking_method": "tracking_method", "max_dpi": "max_dpi",
              "connection_type": "connection_type", "hand_orientation": "hand_orientation"},
    "headphones": {"type": "headphone_style", "enclosure_type": "enclosure_type",
                   "microphone": "microphone", "wireless": "wireless"},
}
REQUIRED_FIELD = {"case": "form_factor", "power-supply": "rated_output_w",
                  "case-fan": "fan_size_mm", "keyboard": "connection_type",
                  "mouse": "connection_type", "headphones": "headphone_style"}


def positive(value):
    return type(value) in (int, float) and value > 0


def positive_pair(value):
    return isinstance(value, list) and len(value) == 2 and all(positive(n) for n in value)


def specifications(slug, row):
    if slug == "memory":
        speed, modules = row.get("speed"), row.get("modules")
        if (not positive_pair(speed) or speed[0] not in range(1, 6)
                or not positive_pair(modules) or type(modules[0]) is not int):
            return None
        generation, rate = speed
        quantity, capacity = modules
        return {
            "memory_type": f"DDR{generation}", "transfer_rate_mt_s": rate,
            "module_count": quantity, "module_capacity_gb": capacity,
            "capacity_gb": quantity * capacity,
            "cas_latency": row.get("cas_latency") if positive(row.get("cas_latency")) else None,
        }

    if slug == "internal-hard-drive":
        if row.get("type") != "SSD" or not positive(row.get("capacity")):
            return None
        return {"capacity_gb": row["capacity"], "form_factor": row.get("form_factor"),
                "storage_interface": row.get("interface")}

    specs = {target: row.get(field) for field, target in FIELDS[slug].items()}
    if slug in REQUIRED_FIELD and not specs[REQUIRED_FIELD[slug]]:
        return None
    if slug == "power-supply" and not positive(specs["rated_output_w"]):
        return None
    if slug == "case-fan" and not positive(specs["fan_size_mm"]):
        return None
    return specs


def load_products(slug, upstream_directory):
    filename = f"{slug}.jsonl"
    if upstream_directory:
        upstream = (upstream_directory / filename).read_text(encoding="utf-8")
    else:
        with urlopen(RAW_ROOT + filename, timeout=30) as response:
            upstream = response.read().decode("utf-8")

    seen = set()
    products = []
    for line_number, line in enumerate(io.StringIO(upstream), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        model = " ".join(row["name"].split())
        if not model or model.casefold() in {"generic", "unknown", "unbranded", "n/a"}:
            continue
        specs = specifications(slug, row)
        if specs is None:
            continue
        specs = {k: v for k, v in specs.items() if v not in (None, "", [])}
        if not specs:
            continue
        normalized_model = unicodedata.normalize("NFKC", model).casefold()
        signature = normalized_model, json.dumps(specs, sort_keys=True)
        if signature in seen:
            continue
        seen.add(signature)
        part = {"model": model}
        brand = BRAND_PATTERN.match(model)
        if brand:
            part["manufacturer"] = ALTERNATE_BRANDS.get(brand[0].casefold(), brand[0])
        part.update(specs, source_line=line_number)
        products.append(part)
    return products


def build_catalog(target, upstream_directory):
    official_count = len(json.loads((ROOT / "data.json").read_text(encoding="utf-8")))
    remaining = target - official_count
    if remaining < 1:
        raise ValueError("Target must exceed the count of official records.")

    candidates = {slug: load_products(slug, upstream_directory) for slug in GROUPS}
    selected = {slug: [] for slug in GROUPS}
    for slug in PRIMARY_GROUPS:
        selected[slug] = candidates[slug][:remaining]
        remaining -= len(selected[slug])

    other_groups = [slug for slug in GROUPS if slug not in PRIMARY_GROUPS]
    for batch in zip_longest(*(candidates[slug] for slug in other_groups)):
        for slug, part in zip(other_groups, batch):
            if part is not None and remaining:
                selected[slug].append(part)
                remaining -= 1
        if not remaining:
            break
    if remaining:
        raise ValueError(f"Need {remaining} more products to reach {target}.")

    return {
        "source_root": SOURCE_ROOT,
        "groups": [
            {"type": GROUPS[slug], "source_file": f"{slug}.jsonl", "products": selected[slug]}
            for slug in GROUPS if selected[slug]
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=int, default=40000)
    parser.add_argument("--upstream-directory", type=Path,
                        help="Use local copies of the pinned upstream JSONL files.")
    args = parser.parse_args()
    catalog = build_catalog(args.target, args.upstream_directory)
    # One record per line keeps the static file compact and the diff readable.
    with (ROOT / "reference-data.json.tmp").open("w", encoding="utf-8") as output:
        output.write('{"source_root": ' + json.dumps(catalog["source_root"]) + ', "groups": [\n')
        for index, group in enumerate(catalog["groups"]):
            metadata = {k: v for k, v in group.items() if k != "products"}
            output.write(json.dumps(metadata)[:-1] + ', "products": [\n')
            output.write(",\n".join(json.dumps(part, ensure_ascii=False, separators=(",", ":"))
                                    for part in group["products"]))
            output.write("\n]}" + (",\n" if index + 1 < len(catalog["groups"]) else "\n"))
        output.write("]}\n")
    (ROOT / "reference-data.json.tmp").replace(ROOT / "reference-data.json")
    print({group["type"]: len(group["products"]) for group in catalog["groups"]})


if __name__ == "__main__":
    main()
