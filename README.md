# UNKO:

**Universal Nexus of Knowledge & Objects**

PCハードウェアの仕様・互換性情報を整理する静的サイトの初期版。

## ファイル構成

- `index.html` — ページ構造
- `style.css` — シンプルな表示スタイル
- `app.js` — 検索、絞り込み、並び替え、詳細表示
- `data.json` — メーカー・認証機関の公式資料に基づく製品データ
- `reference-data.json` — 出典の行番号付き参考データ
- `catalog/` — 出典ごとに分割した追加カタログと読み込み目録

## GitHub Pagesで公開する

1. GitHubで新しいリポジトリを作成する。
2. このフォルダー内のファイルをリポジトリのルートにアップロードする。
3. リポジトリの **Settings → Pages** を開く。
4. 公開元として `Deploy from a branch` を選択する。
5. `main` ブランチの `/ (root)` を選んで保存する。

## ローカルで確認する

データはHTTP経由で読み込む。Pythonが入っている場合は、このフォルダーで次を実行して `http://localhost:8000` を開く。

```sh
python -m http.server 8000
```

## データ追加時の注意

`data.json` に同じ形式のオブジェクトを追加する。電力値は数値の `power_w` と、定義を示す `power_type` に分ける。TDP、PBP、MTP、PPT、TBP、TGPなどは意味が同一ではないため、同じ基準の数値として扱わないこと。

各製品の公式出典URLを確認し、未確認データを確定情報として公開しない。互換性情報は、規格上の対応と実機検証済みの情報を区別する。

## 収録範囲

10万件を収録する。CPU、GPU、マザーボード、メモリ、ストレージなどのPCパーツに加え、PC本体、サーバー、周辺機器、ネットワーク機器などを検索できる。出典の絞り込みで公式資料と参考データを選べる。

`source_url` にはメーカーの製品ページ、公式カタログ、GPU識別資料、または認証機関の公開資料を記載する。出典で確認できない項目は省略する。一部のGPUには、OS上で製品を照合するためのPCIデバイスIDを記載する。複数のIDが同じ製品名に対応する場合は1件にまとめる。

モニターの仕様は、ENERGY STARの認証データまたはVESA AdaptiveSyncの認証一覧を出典とする。ENERGY STARの電力値はオンモードでの値を示す。VESAのリフレッシュレートは認証上の最大値を示す。

## 参考データの出典

PCPartPicker由来の [PC Part Dataset](https://github.com/docyx/pc-part-dataset/tree/c52a04ca9465c83997ed335f7767b09a2005dd26) から製品名と仕様を取り込み、元ファイルの該当行へリンクする。メーカー仕様との個別照合は未実施。仕様が一致する同名製品は1件にまとめ、仕様が異なる構成は個別に掲載する。電源の定格出力は製品詳細に掲載する。

`python scripts/build_reference_catalog.py` で固定したリビジョンから再生成できる。取得済みのJSONLを使う場合は `--upstream-directory` でディレクトリを指定する。上流のライセンス表示は [PC-PART-DATASET-LICENSE.txt](PC-PART-DATASET-LICENSE.txt) を参照。

追加6万件の出典、収録条件、再生成に必要なファイルは [追加カタログの出典](catalog/SOURCES.md) を参照。
