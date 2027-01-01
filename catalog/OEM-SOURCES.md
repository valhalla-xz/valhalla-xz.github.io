# 完成品PCのメーカー別構成

7メーカーの公式資料から、販売型番、搭載CPU、標準メモリ容量、内蔵ストレージ容量を取得した。

| メーカー | 構成数 | 主な資料 |
| --- | ---: | --- |
| Acer | 153 | [公式ストア 日本](https://store.acer.com/ja-jp/laptops)、[英国](https://store.acer.com/en-gb/laptops)、[米国](https://store.acer.com/en-us/laptops)などの仕様表 |
| ASUS | 12 | [ASUS Store India](https://in.store.asus.com/laptops.html)、[ASUS eShop Italy](https://estore.asus.com/it/asus-vivobook-14-x1407qa-ly163w-copilot-pc.html)、[ASUS eShop Serbia](https://estore.asus.com/rs-en/90nb13y1-m01jb0-asus-vivobook-15-x1504.html) |
| HP | 11 | [日本HPの製品ページ](https://jp.ext.hp.com/notebooks/business/hp_250r_g9/)の販売モデルと仕様 |
| NEC | 36 | [NECの過去製品一覧](https://www.nec-lavie.jp/products/archives/)と[LAVIE仕様表](https://www.nec-lavie.jp/navigate/products2/pc/241q/01/lavie/n16/spec/index.html) |
| 富士通 | 223 | [FMVの過去製品一覧](https://www.fmworld.net/product/former/index_p.html)と[型名別の仕様表](https://www.fmworld.net/fmv/ah/2410/spec/) |
| パナソニック | 105 | [レッツノートの生産終了品一覧](https://panasonic.jp/cns/pc/support/products/) |
| Dynabook | 105 | [公式製品情報検索](https://dynabook.com/assistpc/check/index_j.htm)と[Dynabook Directの型番別仕様表](https://dynabook.com/direct/pc/catalog/2026-fall-winter/grza/spec.html) |

合計645件。各カードからメーカーの原資料を開ける。CPU名と容量は検索向けに表記をそろえた。同じ販売型番で構成を選ぶ製品は、公式資料から割り当てを確定できる型番だけを収録する。色や販売チャネルが異なり、独立した販売型番がある場合は個別に掲載する。日本以外の販売地域は対象の公式ストアに基づく。

既存の製品カードと製品識別データを、メーカー名と販売型番、および取得できたGTINで照合する。CPU・メモリ・ストレージのいずれかを確認できない型番は集計から省く。

## 再生成

Pythonに `lxml` と `openpyxl` を用意し、リポジトリのルートで実行する。公開資料の一覧は [oem-source-pages.json](oem-source-pages.json) を参照。

```sh
python scripts/build_oem_configurations.py /path/to/snapshots --download
```

保存済みの資料で再生成する場合は `--download` を省略する。新規に収集したスナップショットから採用ページを記録する場合は `--record-sources` を指定する。上流のページ更新や販売終了により、取得結果は変動する。
