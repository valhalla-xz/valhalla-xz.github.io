"""Import PC displays, additional OEM PCs and mobile SoCs. See HARDWARE-SOURCES.md."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

from lxml import html

from build_compatibility_catalog import ROOT, keys, read, write
from build_mobile_catalog import norm
from build_portable_catalog import dmi_products

EDID = '9c0c1bffc9c0f1cb2044115149a5ecb1652803f8'
MONITORS = set(('Dell|Acer|HP|AU Optronics|BOE|Lenovo|BenQ|AOC|ViewSonic|LG Display|Iiyama|ASUS|'
                'Chimei Innolux|Eizo|NEC|MSI|Fujitsu Siemens|HannStar|Apple|LG Philips|GIGABYTE|'
                'InfoVision|CPT|CSOT|Pixio|HKC|Philips|Samsung|Goldstar|Sharp|Sony|Toshiba').split('|'))
MIXED = {'Samsung', 'Goldstar', 'Philips', 'Sharp', 'Sony', 'Toshiba'}
EXTRA = set(('Positivo|IBM|PC Specialist|Alienware|Compaq|Shuttle|DEPO Computers|Wortmann AG|'
             'NEC Computers|AZW|CSL-Computer|Timi|Aquarius|Schenker|Irbis|Monster|Digma|'
             'BESSTAR Tech|MECHREVO|DEXP|ASRock|Foxconn|ECS|Pegatron|Lenovo').split('|'))


def displays(path):
    reports = {}
    for part in display_reports(path):
        reports.setdefault(part['edid_code'], []).append(part)
    for group in reports.values():
        if len({norm(p['model']) for p in group}) == 1:
            yield group[0]


def display_reports(path):
    for mode in ['Digital', 'Analog']:
        for line in (path/mode).read_text().splitlines():
            fields = [x.strip() for x in line.split('|')]
            if len(fields) != 9:
                continue
            _, brand, code, name, resolution, inch, _, link, _ = fields
            if brand not in MONITORS or not re.fullmatch('[A-Z]{3}[0-9A-F]{4}', code):
                continue
            if code[3:] in ('0000', 'FFFF') or not re.fullmatch(r'\d+\.\d+', inch):
                continue
            size = float(inch)
            if not 7 <= size <= 40 or (brand in MIXED and size > 32):
                continue
            if not re.fullmatch(r'\d{3,4}x\d{3,4}', resolution):
                continue
            if re.search(r'TV|HDMI|AVR|receiver|projector|sound|dummy|generic|default|unknown|\.\.\.', name, re.I):
                continue
            if not re.search('[A-Za-z]', name) or not re.search('[0-9]', name) or len(norm(name)) < 5:
                continue
            if brand in MIXED and not re.match(r'^(?:SAM|PHL|LGD|LPL|SHP|TOS|SNY)', code):
                continue
            target = re.search(r'<([^>]+)>', link)
            if not target or not target[1].startswith(f'{mode}/{brand}/{code}/'):
                continue
            yield dict(type='Monitor', manufacturer=brand, model=name, edid_code=code,
                       screen_size_in=size, reported_resolution=resolution, device_type='PCモニター・内蔵パネル',
                       source_url=f'https://github.com/linuxhw/EDID/blob/{EDID}/'+quote(target[1]))


def computers(path):
    for part in dmi_products(path/'dmi-directories.nul', EXTRA):
        if not part:
            continue
        if part['manufacturer'] == 'Lenovo':
            tokens = part['model'].upper().split()
            if len(tokens) < 2 or not re.fullmatch(r'(?:[A-Z0-9]{10}|[0-9A-Z]{7})', tokens[-1]):
                continue
            if not re.search(r'\d', tokens[-1]) or 'CTO' in tokens[-1]:
                continue
            part['part_number'] = tokens[-1]
        yield part


def socs(path):
    for page, maker in [('Apple_silicon','Apple'), ('HiSilicon','HiSilicon'), ('Exynos','Samsung')]:
        for table in html.parse(str(path/page)).xpath('//table[contains(@class,"wikitable")]'):
            section = table.xpath('preceding::*[self::h2 or self::h3 or self::h4][1]')[0].text_content()
            if not section.startswith(('Comparison of A-series', 'Kirin ', 'Exynos ', 'Past Exynos')):
                continue
            if 'Auto' in section or 'Wearable' in section:
                continue
            for cell in table.xpath('.//tr/*[self::td or self::th][1]'):
                name = re.split(r'[(/\[]', ' '.join(cell.text_content().split()))[0].strip()
                name = re.sub(r'(\d)Bionic', r'\1 Bionic', name)
                if not re.fullmatch(r'A\d{1,2}[XZ]?(?: Fusion| Bionic| Pro)?|Kirin T?\d+[A-Z0-9]*(?: [45]G)?|Exynos (?:\d (?:Single|Dual|Quad|Hexa|Octa) )?\d{3,4}[A-Za-z]*', name):
                    continue
                if maker == 'Apple':
                    name = 'Apple '+name.replace('A16 Bionic','A16')
                yield dict(type='MobileSoC', manufacturer=maker, model=name,
                           device_type='モバイルSoC', source_url='https://en.wikipedia.org/wiki/'+page)


CPU_LISTS = ('Intel_Pentium Intel_Pentium_II Intel_Pentium_III Intel_Pentium_4 Intel_Celeron '
             'AMD_Athlon AMD_Athlon_64 AMD_Athlon_XP AMD_Athlon_II AMD_Athlon_X2 AMD_Duron AMD_Phenom_II').split()


def cpus(path):
    for page in CPU_LISTS:
        doc = html.parse(str(path/'cpus'/page))
        for unwanted in doc.xpath('//sup|//style'):
            unwanted.drop_tree()
        for table in doc.xpath('//table[contains(@class,"wikitable")]'):
            rows = table.xpath('.//tr')
            headings = [norm(c.text_content()) for c in rows[0].xpath('./th|./td')]
            if not headings or not headings[0].startswith('model'):
                continue
            for row in rows[1:]:
                cells = [' '.join(c.text_content().split()) for c in row.xpath('./th|./td')]
                if len(cells) < 2:
                    continue
                name = re.sub(r' *\([A-Z]\d\)$', '', cells[0])
                if not re.fullmatch(r'(?:Mobile |Low-power )?(?:Pentium|Celeron|Athlon|Duron|Phenom)[ .+A-Za-z0-9-]{2,38}', name):
                    continue
                if name == 'Pentium 50' or not re.search(r'\d', name):
                    continue
                clock = None
                for i, value in enumerate(cells[1:5], 1):
                    freq = re.fullmatch(r'(\d+(?:\.\d+)?) *(GHz|MHz)', value)
                    if freq:
                        clock = float(freq[1]) / (1000 if freq[2] == 'MHz' else 1)
                        break
                    if i < len(headings) and headings[i] in ('clockghz', 'freqghz') and re.fullmatch(r'\d\.\d+', value):
                        clock = float(value)
                        break
                if not clock or not 0.04 <= clock <= 5:
                    continue
                yield dict(type='CPU', manufacturer=page.split('_')[0], model=name, base_clock_ghz=clock,
                           source_url='https://en.wikipedia.org/wiki/List_of_'+page+'_processors')


def controllers(path):
    vendor = None
    for line in (path/'pci').read_text().splitlines():
        if line.startswith('C '):
            break
        if match := re.fullmatch(r'([0-9a-f]{4})  (.+)', line):
            vendor, maker = match.groups()
            if re.search('wrong|unknown|virtual|qemu|vmware', maker, re.I):
                vendor = None
            continue
        device = re.fullmatch(r'\t([0-9a-f]{4})  (.+)', line)
        if not vendor or not device:
            continue
        code, name = device.groups()
        if re.search(r'virtual|function|emulated|unknown|\bVF\b|\btest\b|\bFPGA\b|development|\?', name, re.I):
            continue
        if not re.search(r'(?i)\b(?:[A-Z]{1,8}[- ]?\d{3,}|\d{4,}[A-Z])', name):
            continue
        if re.search(r'Ethernet|Wireless|Wi-Fi|802\.11', name, re.I):
            kind = 'ネットワーク'
        elif re.search(r'RAID|SATA|AHCI|NVMe|SCSI|SAS Controller', name, re.I):
            kind = 'ストレージ'
        elif re.search(r'USB .*Controller|Audio Controller|Thunderbolt', name, re.I):
            kind = '入出力'
        else:
            continue
        yield dict(type='PCIDevice', manufacturer=maker, model=name, device_type=kind,
                   pci_device_ids=[vendor+':'+code],
                   source_url=f'https://pci-ids.ucw.cz/read/PC/{vendor}/{code}')


def aliases(part):
    maker = norm(part.get('manufacturer',''))
    for pci_id in part.get('pci_device_ids', []):
        yield 'pci:' + norm(pci_id)
    for value in [*keys(part), part.get('edid_code')]:
        if not value:
            continue
        model = norm(value)
        yield model
        if maker and model.startswith(maker) and len(model)-len(maker) >= 4:
            yield model[len(maker):]


def main(path):
    catalog = ROOT/'catalog'
    sources = {'pci-devices.json': ('PCI ID Repository', controllers),
               'legacy-processors.json': ('Wikipedia – Intel / AMD', cpus),
               'edid-monitors.json': ('Linux Hardware Project EDID', displays),
               'dmi-extra.json': ('Linux Hardware Project DMI', computers),
               'additional-socs.json': ('Wikipedia – Apple / HiSilicon / Samsung', socs)}
    index = [s for s in read(catalog/'index.json') if s['file'] not in sources]
    seen = set()
    count = 0

    def check(rows):
        nonlocal count
        count += len(rows)
        for part in rows:
            seen.update(aliases(part))

    check(read(ROOT/'data.json'))
    for group in read(ROOT/'reference-data.json')['groups']:
        check(group['products'])
    for s in index:
        check(read(catalog/s['file']))
    for file in (ROOT/'identifiers/records').glob('*.json'):
        for brand, model, *_ in read(file):
            if model:
                seen.update(aliases(dict(manufacturer=brand, model=model)))
    for file in (ROOT/'configurations').glob('*.json'):
        if file.name in ('index.json','oem-index.json'):
            continue
        pack = read(file)
        seen.update(norm(row[0]) for row in (pack['records'] if isinstance(pack, dict) else pack))
    for filename, (label, generator) in sources.items():
        rows = []
        for part in generator(path):
            codes = set(aliases(part))
            if not codes or codes & seen:
                continue
            seen.update(codes)
            rows.append(part)
        if not rows:
            raise ValueError(filename)
        count += len(rows)
        write(catalog/filename, rows)
        index.append(dict(file=filename, name=label, kind='reference', count=len(rows)))
        print(filename, len(rows))
    (catalog/'index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2)+'\n')
    manifest = ROOT/'identifiers/index.json'
    write(manifest, dict(read(manifest), base_count=count))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
