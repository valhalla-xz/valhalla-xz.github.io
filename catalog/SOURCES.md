# 追加カタログの出典

既存40,000件に次の60,000件を追加した。収録件数は `index.json` の各出典に対応する。

| 出典 | 追加件数 | 分類 |
| --- | ---: | --- |
| ENERGY STAR | 1,988 | 公式資料 |
| Canonical Ubuntu Certified | 3,148 | 公式資料 |
| Wi-Fi Alliance | 21,199 | 公式資料 |
| USB-IF | 10,480 | 公式資料 |
| PC Part Dataset | 15,779 | 参考データ |
| Best Buy Open Data | 7,406 | 参考データ |

Wi-FiとUSB-IFの掲載項目は登録・認証時点の情報。ENERGY STARとCanonicalのデータは、認証対象となった機種・構成を掲載している。参考データは公開カタログに記載された項目を収録し、メーカー仕様との個別照合は行っていない。Best BuyのSKUは販売店カタログ上の識別番号で、掲載情報は過去のスナップショットに基づく。

メーカー名とモデル識別子の表記を正規化し、地域末尾、認証の再取得、ファームウェア差で別件にならないようにする。PC Part Datasetには容量などが異なる構成が同名で掲載されているため、仕様が異なる場合は個別に収録する。

## 再生成

下記の公開スナップショットをディレクトリに配置して、リポジトリのルートから `python scripts/build_catalog_extension.py <スナップショットのディレクトリ>` を実行する。認証データは更新されるため、取得時期によって結果の内容は変わる。入力が不足する場合は目標件数未達として終了する。

- `energy-pc.out` と `energy-server.out` は公開JSONエクスポート。[ENERGY STAR Certified Computers](https://data.energystar.gov/resource/rxdj-2c88.json?$limit=50000) · [ENERGY STAR Certified Enterprise Servers](https://data.energystar.gov/resource/qifb-fcj2.json?$limit=50000)
- `canonical.out` は公開認証カタログのJSON。[Canonical Certified Configurations](https://certification.canonical.com/api/v2/certified-configurations/?format=json&pagination=limitoffset&limit=10000)
- `wifi-download.out`、`wifi-cert_asc.csv`、`wifi-last.csv` はProduct Finderが提供するCSVを既定順、認証日昇順、ID昇順で取得したもの。[Wi-Fi Alliance Product Finder](https://www.wi-fi.org/product-finder)
- `usb-all.out` はProduct Searchが読み込む公開JSON。[USB-IF Product Search](https://www.usb.org/products) · [公開JSON](https://www.usb.org/vtm-products/v1/all)
- `pcpp/` には固定リビジョンのカテゴリ別JSONLを配置する。仕様の取り込みと重複除外の後、元ファイルの行番号を保持する。[PC Part Dataset](https://github.com/docyx/pc-part-dataset/tree/c52a04ca9465c83997ed335f7767b09a2005dd26/data/jsonl) · [ライセンス](../PC-PART-DATASET-LICENSE.txt)
- `bestbuy-products.out` は固定リビジョンのgzip圧縮JSON。製品名、メーカー、モデル番号、分類、SKUを使用する。[Best Buy Open Data](https://github.com/BestBuyAPIs/open-data-set/tree/007fab14a0d429fb9d550085888015343c61da3d) · [CC0ライセンス](../BEST-BUY-DATA-LICENSE.txt)
