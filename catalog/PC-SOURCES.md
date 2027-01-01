# PC追加カタログ

PC本体、内蔵パーツ、モニター、キーボード、マウス、ウェブカメラ、キャプチャーカードを対象とする。製品カードはメーカー型番または製品名で検索できる。

| ファイル | 出典 | 件数 |
| --- | --- | ---: |
| `pc-lenovo.json` | [Lenovo PSREF 製品ツリー](https://psref.lenovo.com/api/ph/ProductCategoryTree) | 1,098 |
| `pc-dell.json` | [Dell Driver Pack Catalog](https://www.dell.com/support/kbdoc/en-ed/000122176/driver-pack-catalog) と [Dell PC Catalog](https://downloads.dell.com/catalog/CatalogPC.cab) | 281 |
| `pc-opendb-components.json` | [BuildCores OpenDB](https://github.com/buildcores/buildcores-open-db/tree/ef7e601b78875a931a4ad9fa1ccce7000f3e5ecf) | 17,327 |
| `pc-opendb-peripherals.json` | [BuildCores OpenDB](https://github.com/buildcores/buildcores-open-db/tree/ef7e601b78875a931a4ad9fa1ccce7000f3e5ecf) | 5,718 |
| `pc-smart.json` | [Linux Hardware Project SMART](https://github.com/linuxhw/SMART/tree/cd6494d06b41f16820ff4268cb9edbb77565190e) | 706 |

Lenovo PSREFのカードは製品ファミリー単位で、各ファミリーに地域別構成が含まれる場合がある。Dellはドライバーカタログに記載された機種名とシステムIDを掲載する。同じ機種の複数パッケージはまとめる。Linux Hardware ProjectのカードはHDD・SSDの型番別表から、機器が報告した型番と容量を掲載する。

BuildCores OpenDBのカードは掲載項目を選択し、カテゴリ・フィールド名・単位表記をこのサイトに合わせて変換した参考データ。PCIeスロットの参考構成は出典の世代・レーン値・個数を表示する。物理コネクターの長さ、電気的な接続、共有レーンの条件が区別できる場合はメーカー資料で確認できる。空欄と上流の未入力値は省略する。

新規登録時は正規化したメーカー名と製品名、出典に記載された型番の一致を使い、既存の製品カードと型番・GTINカタログを照合する。別名、OEMブランド名、掲載名の異なる同一型番などは、対応関係を個別に確認する必要がある。

## ライセンスと表示

Contains information from [BuildCores OpenDB](https://github.com/buildcores/buildcores-open-db/tree/ef7e601b78875a931a4ad9fa1ccce7000f3e5ecf), which is made available under the [ODC Attribution License 1.0](BUILDCORES-LICENSE.txt). The two derived OpenDB JSON shards are provided under the same database license.

The drive records are adapted from [Linux Hardware Project SMART](https://github.com/linuxhw/SMART/tree/cd6494d06b41f16820ff4268cb9edbb77565190e), available under [CC BY 4.0](LINUX-HARDWARE-LICENSE.txt). The import selects model and capacity fields and converts the reported capacity to decimal GB.

## 再生成

次のファイルを同じディレクトリに用意する。メーカーのカタログは更新されるため、取得時点で内容と件数が変わる。

| 入力ファイル | 取得先 |
| --- | --- |
| `lenovo.out` | [Lenovo PSREF 製品ツリー JSON](https://psref.lenovo.com/api/ph/ProductCategoryTree) |
| `dell.xml` | [DriverPackCatalog.cab](https://downloads.dell.com/catalog/DriverPackCatalog.cab) 内の XML |
| `dell-pc.xml` | [CatalogPC.cab](https://downloads.dell.com/catalog/CatalogPC.cab) 内の XML |
| `buildcores.tar.gz` | [BuildCores OpenDB 固定アーカイブ](https://codeload.github.com/buildcores/buildcores-open-db/tar.gz/ef7e601b78875a931a4ad9fa1ccce7000f3e5ecf) |
| `smart-pinned.md` | [SMART 固定リビジョンの README](https://raw.githubusercontent.com/linuxhw/SMART/cd6494d06b41f16820ff4268cb9edbb77565190e/README.md) |

リポジトリのルートから実行する。追加カード、カタログ目録、サイト全体の集計に使う基準件数を更新する。

```sh
python scripts/build_pc_catalog.py /path/to/snapshots
```

## 追加後の仕様カバー率

各カテゴリの製品カードのうち、該当する項目に値があるカードを数えた。型番・GTINカタログは集計対象外。

| 項目 | 追加前 | 追加後 |
| --- | ---: | ---: |
| CPUのソケット | 1,145 / 2,824 | 1,343 / 3,022 |
| GPUの電力値 | 608 / 5,754 | 2,337 / 7,485 |
| マザーボードのPCIeスロット構成（参考値を含む） | 17 / 6,241 | 459 / 6,689 |
| マザーボードのM.2スロット数 | 228 / 6,241 | 574 / 6,689 |
| PC本体の搭載プロセッサ | 1,555 / 4,290 | 1,555 / 5,693 |
| PCケースのGPU搭載可能長 | 0 / 4,553 | 1,925 / 6,539 |

マザーボードはメーカーの機種・基板リビジョン別CPUサポート表、最低対応BIOS、メモリQVL、M.2とSATAの排他条件が今後の対象。PC本体は構成別のCPU、RAM、ストレージを確認するには機種ごとのメーカー仕様表が必要。
