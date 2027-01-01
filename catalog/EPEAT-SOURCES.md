# EPEATのPC・ディスプレイ登録

[EPEAT Product Finder](https://www.epeat.net/product-finder)の「Computers & Displays」から、ActiveとArchivedの公式Excelを取得した。ノートPC、デスクトップ、一体型PC、ワークステーション、シンクライアント、PCモニター、タブレットPCを収録対象とした。既存カタログとの照合後に5,368件を収録した。

EPEATの国・地域別登録はメーカー名とモデル名でまとめる。登録中とアーカイブの資料がある場合は登録中を優先し、等級・登録日はカードがリンクする代表資料の値を表示する。登録掲載地域は同一型番・同一ステータスの国・地域を一覧にする。登録状況はExcel取得時点の値。該当条件の環境登録を表すため、CPUや搭載ストレージなどの仕様は各メーカーの資料で確認できる。

既存製品カード、販売型番別構成、製品識別情報と照合し、メーカー・モデル名、確認できた単一の型番、有効なGTINによる重複を除外する。サイネージ、複数の候補が未確定の登録は収録から除外する。

## 再生成

Product Finderで「Computers & Displays」を選び、ActiveとArchivedを切り替えてそれぞれ「Export results」でExcelを保存する。公開中の登録は更新されるため、出力件数は取得時期によって変動する。Pythonに `lxml` と `openpyxl` を用意して、リポジトリのルートから実行する。

```sh
python scripts/build_epeat_catalog.py /path/to/active.xlsx /path/to/archived.xlsx
```

販売型番別の構成も再生成する場合は、先に完成品PCの構成カタログを更新する。
