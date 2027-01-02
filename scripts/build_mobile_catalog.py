"""Build mobile cards from snapshots described in catalog/MOBILE-SOURCES.md."""
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

import yaml
from lxml import html

from build_compatibility_catalog import ROOT, keys, read, write

GOOGLE = "https://storage.googleapis.com/play_public/supported_devices.csv"
APPLE = "https://support.apple.com/en-us/108044"
WIKI = "https://en.wikipedia.org/wiki/List_of_"
FILES = {
    "android-phones.json": ("Google Play / Matomo Device Detector", "reference"),
    "iphones.json": ("Apple Support", "official"),
    "mobile-socs.json": ("Wikipedia – Qualcomm / MediaTek", "reference"),
}


def norm(value):
    return re.sub(r'[\W_]', '', unicodedata.normalize('NFKC', value).casefold().replace('+', 'plus'))


def android(path):
    devices = yaml.safe_load((path / 'mobile').read_text())
    brands = {norm(str(k)): str(k) for k in devices}
    brands.update(lge='LG', tctalcatel='Alcatel', redmi='Xiaomi', poco='Xiaomi')
    rules = {}
    with (path / 'google.csv').open(encoding='utf16') as stream:
        rows = csv.reader(stream)
        next(rows)
        for maker, name, code, model in rows:
            brand = brands.get(norm(maker))
            model = model.strip()
            if not brand or len(norm(model)) < 4 or not re.search(r'\d', model):
                continue
            if re.search(r'tablet|\btab|\bpad|mediapad|smartpad|watch|\btv\b|box|chromebook|reader|projector|\bpos\b', name+' '+model, re.I):
                continue
            if brand not in rules:
                entry = devices[brand]
                rules[brand] = []
                for rule in entry.get('models', []):
                    try:
                        regex = re.compile(rule['regex'], re.I)
                    except re.error:
                        continue
                    rules[brand].append((regex, rule.get('device', entry.get('device'))))
            # Require an explicit model rule. Never classify by brand alone.
            kind = next((k for r, k in rules[brand] if r.fullmatch(model)), None)
            if kind != 'smartphone':
                continue
            part = dict(type='Mobile', manufacturer=maker, model=model, device_type='スマートフォン',
                        source_url=GOOGLE)
            if name and norm(name) != norm(model):
                part['product_name'] = name
            yield part


def iphones(path):
    for h in html.parse(str(path / 'iphone')).xpath('//h2[starts-with(normalize-space(.),"iPhone")]'):
        for node in h.itersiblings():
            if node.tag == 'h2':
                break
            text = node.text_content().strip()
            if text.startswith('Model number'):
                for model in re.findall(r'\bA\d{4}\b', text):
                    yield dict(type='Mobile', manufacturer='Apple', model=model,
                               product_name=h.text_content().strip(), device_type='スマートフォン', source_url=APPLE)


def chips(path):
    for brand in ['Qualcomm', 'MediaTek']:
        page = brand + ('_Snapdragon' if brand == 'Qualcomm' else '') + '_systems_on_chips'
        doc = html.parse(str(path / page))
        for table in doc.xpath('//table[contains(@class,"wikitable")]'):
            section = table.xpath('preceding::*[self::h2 or self::h3 or self::h4][1]')[0].text_content().strip()
            if not re.match(r'Snapdragon (?:S[1-4]|[24678](?:00 series|s? \())|ARMv[78]$|Helio |Dimensity ', section):
                continue
            remaining = 0
            for row in table.xpath('.//tr'):
                cells = row.xpath('./td|./th')
                if not cells:
                    continue
                label = ' '.join(re.sub(r'\[.*?\]', '', cells[0].text_content()).split())
                match = re.match(r'(?:MSM|APQ|SDM|SM)\d{3,4}[A-Z]*(?:-[A-Z0-9]+)?\b|MT6\d{3}[A-Z]*\b', label)
                if not match and not re.search('renamed|rebrand', label, re.I):
                    match = re.match(r'(?:Helio [APGX]|Dimensity )\d+[A-Z]?(?:\+| Pro| Ultra)?(?=MT|\s|\(|$)', label)
                if not match:
                    continue
                part = dict(type='MobileSoC', manufacturer=brand, model=match.group(),
                               device_type='モバイルSoC', product_series=section, source_url=WIKI+page)
                if brand == 'Qualcomm' and len(cells) > 1:
                    name = ' '.join(re.sub(r'\[.*?\]', '', cells[1].text_content()).split())
                    if name.startswith('Snapdragon'):
                        remaining = int(cells[1].get('rowspan', '1'))
                        marketing = re.sub(r'^Snapdragon\s*', 'Snapdragon ', name.split('(')[0]).strip()
                    if remaining:
                        part['product_name'] = marketing
                        remaining -= 1
                yield part


def main(path):
    catalog = ROOT / 'catalog'
    index = [s for s in read(catalog/'index.json') if s['file'] not in FILES]
    cards = read(ROOT/'data.json')
    for group in read(ROOT/'reference-data.json')['groups']:
        cards.extend(group['products'])
    for source in index:
        cards.extend(read(catalog/source['file']))
    count = len(cards)
    # Conservative global model match also covers OEM aliases and missing brands.
    seen = {norm(v) for part in cards for v in keys(part) if v}
    del cards
    for file in (ROOT/'identifiers/records').glob('*.json'):
        seen.update(norm(row[1]) for row in read(file) if row[1])
    for file in (ROOT/'configurations').glob('*.json'):
        if file.name in ('index.json', 'oem-index.json'):
            continue
        pack = read(file)
        for row in pack['records'] if isinstance(pack, dict) else pack:
            seen.add(row[0].lower() if row[0].isalnum() else norm(row[0]))
    baseline = {k for k in seen if 'snapdragon' in k}
    for filename, build in zip(FILES, [android, iphones, chips]):
        rows = []
        for part in build(path):
            key = norm(part['model'])
            maker = norm(part['manufacturer'])
            aliases = {key, maker+key}
            if key.startswith(maker) and len(key) >= len(maker)+4:
                aliases.add(key[len(maker):])
            if part['type'] == 'MobileSoC' and norm(part.get('product_name', '')) in baseline:
                continue
            if aliases & seen:
                continue
            seen.update(aliases)
            rows.append(part)
        if not rows:
            raise ValueError(filename)
        rows.sort(key=lambda p: (p['manufacturer'], p['model']))
        write(catalog/filename, rows)
        name, kind = FILES[filename]
        index.append(dict(file=filename, name=name, kind=kind, count=len(rows)))
        count += len(rows)
        print(filename, len(rows))
    (catalog/'index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2)+'\n')
    manifest = ROOT/'identifiers/index.json'
    write(manifest, dict(read(manifest), base_count=count))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
