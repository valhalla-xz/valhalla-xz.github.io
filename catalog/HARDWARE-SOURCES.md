# 旧世代CPU、モバイルSoC、PC実機報告、PCI機器

全件を参考情報として分類する。メーカー出荷仕様を保証するものではない。

- [Linux Hardware Project EDID](https://github.com/linuxhw/EDID/tree/9c0c1bffc9c0f1cb2044115149a5ecb1652803f8) と [DMI](PORTABLE-SOURCES.md) は [CC BY 4.0](LINUX-HARDWARE-LICENSE.txt)。PC用ディスプレイ・内蔵パネルの候補をメーカー、寸法、製品名で絞った。EDIDコードに複数の異なる製品名が残った場合は除外し、同一製品の複数報告から代表例を掲載する。解像度やサイズは実機報告に基づく。DMI はモデル階層だけを使用し、Lenovo は末尾の7桁または10桁の型番も販売構成と比較する。
- [PCI ID Repository](https://pci-ids.ucw.cz/) の pci.ids 2027.01.01 からネットワーク、ストレージ、入出力機器の識別情報を抽出。[BSD 3条項](PCI-LICENSE.txt)。サブシステムや仮想機能は追加しない。
- Wikipedia contributors の英語版 CPU 一覧と [Apple silicon](https://en.wikipedia.org/wiki/Apple_silicon)、[Exynos](https://en.wikipedia.org/wiki/Exynos)、[HiSilicon](https://en.wikipedia.org/wiki/HiSilicon) から型番などを抽出し、CPU周波数をGHzに統一した。出典は各カードに掲載。これらの抽出データは [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。
- 既存のカード、識別情報、販売構成と新規候補の型番を正規化して比較する。異なるメーカーで同じ型番があると除外される場合がある。異なる識別子で報告された同一製品、OEM別名や機器種別の推定には誤りが残り得る。

## 再生成

Python 3、lxml、openpyxl、PyYAML を使用。PORTABLE-SOURCES.md の手順で作成した dmi-directories.nul を作業ディレクトリに置く。上流資料の更新で差分が発生し得る。

```sh
dir=/path/to/snapshots
mkdir -p "$dir/cpus"
for mode in Digital Analog; do
  curl -fsSL "https://raw.githubusercontent.com/linuxhw/EDID/9c0c1bffc9c0f1cb2044115149a5ecb1652803f8/${mode}Display.md" -o "$dir/$mode"
done
curl -fsSL https://raw.githubusercontent.com/pciutils/pciids/master/pci.ids -o "$dir/pci"
for page in Apple_silicon Exynos HiSilicon; do
  curl -fsSL "https://en.wikipedia.org/wiki/$page" -o "$dir/$page"
done
for page in $(PYTHONPATH=scripts python -c 'from build_hardware_additions import CPU_LISTS; print(*CPU_LISTS)'); do
  curl -fsSL "https://en.wikipedia.org/wiki/List_of_${page}_processors" -o "$dir/cpus/$page"
done
python scripts/build_hardware_additions.py "$dir"
```
