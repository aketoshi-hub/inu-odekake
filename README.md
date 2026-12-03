# inu-odekake（仮：犬とおでかけ全国マップ）

ドッグラン、犬と遊べる場所、犬連れOKのカフェ・店、犬と泊まれる場所の全国サイト。

- データ集め：GitHub Actions（scripts/osm_dog.py、addr.py、photos.py）
- まとめ：python3 scripts/merge.py → data/spots.json
- サイト：python3 scripts/build.py → public/（Cloudflare Pages）
- 出典：© OpenStreetMap contributors（ODbL）、道の駅公式ホームページ、RV-Park.jp（日本RV協会）、国土地理院、Wikimedia Commons（写真ごとに撮影者・ライセンス表記）
