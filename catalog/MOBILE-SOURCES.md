# スマートフォンとモバイルSoC

Android は Google Play の対応機種に Matomo Device Detector のメーカー別モデル規則を適用し、型番が完全一致し smartphone と判定できる行を抽出する。端末種別は推定のため参考情報として掲載する。Google のリンク先は UTF-16 CSV。iPhone は Apple の機種識別資料に掲載された A 番号を使用する。地域や通信事業者で型番が異なる場合は別カードとし、同じ番号の容量・色違いは分割しない。

SoC は英語版 Wikipedia のスマートフォン向けの表から抽出した参考情報。Qualcomm はチップ型番を優先し、表で対応する販売名も検索対象にする。MediaTek は旧型の MT 番号または Helio / Dimensity の販売名を使用し、改称の明記された行を除く。搭載端末ごとのカード複製は行わない。

既存カードのモデル・部品番号、製品識別情報のモデル、販売構成の型番、今回追加する型番を NFKC 正規化して比較する。大文字小文字や区切り記号の差を吸収し、メーカー名付き表記も比較する。異なるメーカーの同一型番を除外することがある。別コードで販売された同一設計品の識別や過去データ同士の統合は行わない。

## 再生成

Python 3 と lxml、openpyxl、PyYAML を用意し、リポジトリ直下で実行する。上流の更新に伴い件数が変わるため差分を確認する。

```sh
dir=$(mktemp -d)
curl -fLsS https://storage.googleapis.com/play_public/supported_devices.csv -o "$dir/google.csv"
curl -fLsS https://raw.githubusercontent.com/matomo-org/device-detector/master/regexes/device/mobiles.yml -o "$dir/mobile"
curl -fLsS https://support.apple.com/en-us/108044 -o "$dir/iphone"
for page in Qualcomm_Snapdragon_systems_on_chips MediaTek_systems_on_chips; do
  curl -fLsS "https://en.wikipedia.org/wiki/List_of_$page" -o "$dir/$page"
done
python scripts/build_mobile_catalog.py "$dir"
```

分類規則は [Matomo Device Detector](https://github.com/matomo-org/device-detector)（LGPL v3 以降）を外部入力として利用。SoC の資料は Wikipedia contributors による [Qualcomm](https://en.wikipedia.org/wiki/List_of_Qualcomm_Snapdragon_systems_on_chips) と [MediaTek](https://en.wikipedia.org/wiki/List_of_MediaTek_systems_on_chips)（[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)）。表から型番とシリーズ名を抽出し表記を整理した。
