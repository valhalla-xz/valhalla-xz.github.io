# 互換性資料と完成品PCの販売型番

## マザーボード

既存の製品カード219件に、公式資料に掲載されている互換性情報を追加した。

| 項目 | 対象マザーボード | 掲載行数 |
| --- | ---: | ---: |
| 対応CPU、基板リビジョン、対応開始BIOS | 100 | 7,441 |
| メモリQVL | 129 | 2,561 |
| M.2とSATAの排他条件 | 76 | 98 |

表の対象には重複がある。各表の行は互換性情報として扱い、製品の総件数には加算しない。

ASUSのCPUサポート表では、メーカーが示すPCBとBIOSの条件をそのまま表示する。CPU末尾の型番やステッピングが異なる場合は、メーカー表で別行として扱われる。メモリQVLは公式ページに初期表示されるCPUグループの掲載分で、メモリ型番と併せて検証対象のCPUグループを記録する。M.2とSATAの排他条件は、ASUSとMSIの製品仕様に記載された条件を対応するカードに表示する。取得できた資料のうち、既存カードとページの製品名が一致した項目を掲載する。

各カードの詳細にメーカーへのリンクがある。資料例は [ASUSの対応CPU表](https://www.asus.com/motherboards-components/motherboards/tuf-gaming/tuf-gaming-b550-plus-wifi-ii/helpdesk_cpu/) 、[ASUSのメモリQVL](https://www.asus.com/motherboards-components/motherboards/expedition/ex-b850m-v7/helpdesk_qvl_memory/) 、[MSIのストレージ仕様](https://www.msi.com/Motherboard/MPG-Z490-GAMING-CARBON-WIFI/Specification)。

## 完成品PC

Lenovo PSREFのモデル表を製品ファミリーごとにエクスポートした。販売型番（MTM）とファミリー名を照合し、CPU、メモリ容量、ストレージ容量が揃った183,441件を54製品ファミリーから収録した。ファミリー絞り込みなしで検索する場合は、MTMの先頭4文字から担当ファイルを特定する。製品ファミリーを選ぶとCPU、メモリ、ストレージ、販売地域でも絞り込める。

ThinkPad、ThinkCentre、ThinkStation、Legion、Yogaを対象とし、構成が未確定のCTOモデルは省略した。既存のLenovoカードや製品識別データと、同一の型番または取得できたGTINで照合する。販売地域はPSREFモデル表の `Country/Region` を表示する。各MTMのリンク先は [Lenovo PSREFのモデル詳細](https://psref.lenovo.com/Detail/ThinkPad_T14_Gen_5_Intel?M=21ML00EXGR)。

## 再生成

Pythonに `lxml` と `openpyxl` を用意し、リポジトリのルートから実行する。公開資料の内容や取得可否によって件数は変動する。

```sh
python scripts/fetch_compatibility_snapshots.py /path/to/snapshots
python scripts/build_compatibility_catalog.py /path/to/snapshots
```

両コマンドの `--only boards` または `--only configurations` で範囲を指定できる。取得済みのスナップショットを更新する場合は、新しい保存先を指定する。ファミリーを増やすには同じ保存先に `--only configurations --family 製品キー` でエクスポートを追加し、再生成する。モデル表は `models/<製品キー>.xlsx`、マザーボードは `docs/` とメーカーURLの対応表 `requests.json` を参照する。
