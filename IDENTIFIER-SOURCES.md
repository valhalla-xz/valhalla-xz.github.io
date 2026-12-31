# 製品識別カタログの出典

製品識別カタログは、公開の製品データから取得したメーカー、型番、GTINを参考情報として収録する。収録件数と出典別内訳は `identifiers/index.json` に記録する。出典のスナップショットは過去に収集されたため、現在の販売状況や互換性は別途確認する必要がある。

- Web Data Commons Product Data Corpus v2の英語コーパスを利用した。該当する技術機器カテゴリと品名を照合し、明示されたMPNとブランド、またはチェックデジットが有効なGTINを収録する。詳細に元データのクラスタIDとオファーIDを表示する。[Web Data Commons Product Data Corpus](https://webdatacommons.org/largescaleproductcorpus/v2/)
- McAuley LabのAmazon Reviews 2023から、公開されている製品メタデータを利用した。メーカー・型番またはGTINを収録し、詳細からASINに対応する公開商品ページにリンクする。[Amazon Reviews 2023](https://amazon-reviews-2023.github.io/)

収録対象はPC・PCパーツ、電子機器・周辺機器、モバイル機器・アクセサリー、カメラ・撮影機材、オフィス機器、ゲーム機・周辺機器。製品の識別子が確認できるレコードを選び、出典内の識別番号、ブランドと型番の組、GTINで重複を除外する。既存カタログともメーカーと型番で照合する。出典が異なる表記ゆれをすべて照合できるとは限らない。

## 再生成

`scripts/import_product_identifiers.py` に公開スナップショットのgzip JSONLを渡してSQLiteに取り込む。同じ入力を空の作業データベースに取り込むと同じ結果になる。

```sh
python scripts/import_product_identifiers.py work/wdc.sqlite wdc work/offers_corpus_english_v2.json.gz
python scripts/import_product_identifiers.py work/electronics.sqlite amazon work/meta_Electronics.jsonl.gz
python scripts/import_product_identifiers.py work/mobile.sqlite amazon work/meta_Cell_Phones_and_Accessories.jsonl.gz
python scripts/import_product_identifiers.py work/office.sqlite amazon work/meta_Office_Products.jsonl.gz
python scripts/import_product_identifiers.py work/games.sqlite amazon work/meta_Video_Games.jsonl.gz
python scripts/import_product_identifiers.py work/audio.sqlite amazon work/meta_Musical_Instruments.jsonl.gz
python scripts/build_identifier_index.py work/combined.sqlite work/wdc.sqlite work/electronics.sqlite work/office.sqlite work/games.sqlite work/audio.sqlite work/mobile.sqlite --target 1000000
```

最後のコマンドは、入力順に重複を照合して目標件数までを取り込み、 `identifiers/` に目録、製品データ、索引を書き出す。参照データの検索語は前方一致で照合し、複数語はすべて含まれる場合に一致する。
