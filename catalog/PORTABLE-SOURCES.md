# タブレットPC・ハンドヘルドPCと実機報告モデル

## メーカー資料

`portable-pcs.json` は、タブレットPC169件とハンドヘルドPC15件を収録する。iPadOS、Android、Windows、SteamOSを搭載する対象機器を含む。メーカーが示す型番や製品名単位のカードで、容量はその型番向けに示されている選択肢をまとめて表示する。

- AppleのiPadは、公式の識別表に掲載されたモデル番号を使用する。資料に技術仕様へのリンクがある場合はカードにも載せる。 [AppleのiPadモデル識別表](https://support.apple.com/en-us/108043)
- Microsoft Surfaceは、公式のSystem SKUと端末名を使用する。System SKUはファームウェアなどで使う識別子で、メモリ・ストレージの販売構成を区別しない場合がある。 [Surface System SKUリファレンス](https://learn.microsoft.com/en-us/surface/surface-system-sku-reference)
- SamsungのGalaxy Tabは、地域別の公式製品ページで確認できる製品番号を使う。ASUSのROG Allyはメーカー仕様ページのSKU別の行を使う。 [Samsungのタブレット一覧](https://www.samsung.com/jp/tablets/) · [ROG Allyの仕様](https://rog.asus.com/gaming-handhelds/rog-ally/rog-ally-x-2024/spec/)
- Acer、Dell、Valve、MSI、GPD、AYANEO、ONEXPLAYERは、該当機種を明示したメーカー資料を使用する。 [Steam Deck](https://www.steamdeck.com/en/tech) · [MSI ClawのSKU別仕様](https://storage-asset.msi.com/specSheet/us/hh/Claw%208%20AI%2B%20A2VM-001US.pdf) · [Acer Nitro Blaze 7](https://news.acer.com/acer-debuts-its-first-handheld-gaming-pc-the-nitro-blaze-7)

LenovoのタブレットはPSREFの販売型番を22,010件追加した。表の製品列がTBまたはYTで始まる規制上のモデル番号の場合も、該当ファミリーの公式エクスポートで確認した構成を掲載する。電子ペーパーのSmart Paperは対象外。既存のLegion Goおよび一部の着脱式PCも構成ページで分類した。 [PSREFのエクスポート仕様](https://psref.lenovo.com/FAQ/?id=FC65089F-1251-48B9-B9B2-13123877512A)

## Linux Hardware Projectの実機報告

`dmi-computers.json` は、公開DMI資料のディレクトリに現れるメーカー名とモデル名を参考データとして収録する。報告されたモデル単位で重複を照合し、既知のメーカーの製品名を選ぶ。ファームウェアの既定値、仮想機器、モデル名として使えない値を省く。CPU、RAM、ストレージやメーカーの出荷構成は、この資料から割り当てていない。

[Linux Hardware Project DMIの固定スナップショット](https://github.com/linuxhw/DMI/tree/57b21bc6fdd863380e99c228c22aafcd1509528c)を [CC BY 4.0](LINUX-HARDWARE-LICENSE.txt) の下で利用している。個別の端末報告ファイルや端末固有のIDを取り込まず、モデル階層の名前を正規化して提供する。

## 再生成

Pythonに `lxml` と `openpyxl` を用意して実行する。Lenovoのタブレットだけを追加取得する場合は次のコマンドを使う。

```sh
python scripts/fetch_psref_catalog.py /path/to/snapshots --tablets
python scripts/build_compatibility_catalog.py /path/to/snapshots --only configurations
```

メーカー資料の取り込みには、Appleの識別表を `apple.html`、MicrosoftのSKU表を `surface.html` として保存する。ASUSは各製品仕様ページを `asus.html`（Ally X）、`asus-ally.html`、`asus-xbox.html`、`asus-xbox-x.html`、`asus-flow.html` として用意する。Samsungの各HTMLを `samsung-pages/` に保存し、公式製品URLとファイル名のペアを `samsung-manifest.json` に記録する。

Linux Hardware Projectのリポジトリを、上記のコミットでメタデータだけ参照できる状態にし、次のコマンドでディレクトリ一覧を取得する。

```sh
git -C /path/to/dmi ls-tree -drz --name-only 57b21bc6fdd863380e99c228c22aafcd1509528c > /path/to/snapshots/dmi-directories.nul
python scripts/build_portable_catalog.py /path/to/snapshots
```
