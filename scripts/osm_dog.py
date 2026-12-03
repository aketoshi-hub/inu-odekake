"""Geofabrik の地域別OSMデータから、犬に関係する場所を抜き出す。

  python3 scripts/osm_dog.py kanto   → data/raw/osm/r-kanto.json.gz

抜き出すもの
- ドッグラン（leisure=dog_park）
- 犬の可否タグ（dog=* / pets=* / pets_allowed=*）が付いた場所すべて
- 名前に「ドッグラン」「ドッグカフェ」「ペット」「わんこ」などを含む店・施設
- 動物病院・ペットショップ・トリミング・ペットホテル（まわりの情報として）
- 海岸、SA・PA（まわりの情報・ドッグラン併設の判定用）
データは © OpenStreetMap contributors（ODbL）。
"""
from __future__ import annotations
import gzip, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "osm"
FILTERS = [
    "nwr/leisure=dog_park",
    "nwr/dog", "nwr/pets", "nwr/pets_allowed", "nwr/dog_park",
    "nwr/amenity=cafe,restaurant,fast_food,ice_cream,veterinary,animal_boarding,animal_training,animal_shelter",
    "nwr/shop=pet,pet_grooming",
    "nwr/tourism=hotel,guest_house,motel,camp_site,caravan_site,attraction,theme_park,zoo,chalet",
    "nwr/leisure=park,garden,nature_reserve,beach_resort",
    "nwr/natural=beach",
    "nwr/highway=services,rest_area",
]

DOGWORD = re.compile(r"(ドッグ|ﾄﾞｯｸﾞ|dog|ペット|わんこ|ワンコ|わんちゃん|ワンちゃん|わんわん|ワンワン|わんにゃん|犬|いぬ|イヌ|pet)", re.I)
NOTDOG = re.compile(r"(ホットドッグ|hot ?dog|ブルドッグ|bull ?dog|犬山|犬吠|犬鳴|犬丸|犬田|犬継|犬の馬場|犬伏|犬飼|犬塚|犬島|犬目|"
                    r"犬養|犬上|犬落|犬寄|犬頭|犬切|犬戻|犬挟|犬返|犬走|petit|petite|peter|petro|carpet|trumpet|competition|"
                    r"puppet|サーティワン|わんぱく|ワンパク|corn ?dog|チリドッグ|ドッグイヤー|watchdog|dogg|underdog|dogwood|"
                    r"ゴールデンドッグ|sun ?dog|ペットボトル|ペットボトル)", re.I)
DOGTAGS = ("dog", "pets", "pets_allowed")
DROP_PREFIX = ("name:", "alt_name:", "old_name:", "source", "note", "fixme", "FIXME", "tiger:", "is_in", "ref:", "official_name:",
               "short_name:", "brand:", "operator:")


def wanted(t: dict) -> bool:
    name = t.get("name") or t.get("name:ja")
    a, le, to, sh, na, hw = (t.get(k, "") for k in ("amenity", "leisure", "tourism", "shop", "natural", "highway"))
    if le == "dog_park" or "dog_park" in t:
        return True
    if any(k in t for k in DOGTAGS):
        return True
    if a in ("veterinary", "animal_boarding", "animal_training", "animal_shelter") or sh in ("pet", "pet_grooming"):
        return True
    if hw in ("services", "rest_area"):
        return bool(name)
    if na == "beach" or le == "beach_resort":
        return bool(name)
    if not name:
        return False
    return bool(DOGWORD.search(NOTDOG.sub("", " ".join(t.get(k, "") for k in ("name", "name:ja", "name:en", "alt_name")))))


def centroid(g):
    pts = []

    def walk(c):
        if isinstance(c[0], (int, float)):
            pts.append(c)
        else:
            for x in c:
                walk(x)
    walk(g["coordinates"])
    if not pts:
        return None
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def main():
    region = sys.argv[1]
    pbf = Path(f"/tmp/{region}.osm.pbf")
    if not pbf.exists():
        url = f"https://download.geofabrik.de/asia/japan/{region}-latest.osm.pbf"
        print("download", url, flush=True)
        for _ in range(6):
            r = subprocess.run(["curl", "-fL", "--retry", "8", "--retry-all-errors", "-C", "-", "-o", str(pbf), url])
            if r.returncode == 0:
                break
    subprocess.run(["osmium", "tags-filter", "-O", "-o", f"/tmp/{region}-f.osm.pbf", str(pbf), *FILTERS], check=True)
    subprocess.run(["osmium", "export", "-O", "-f", "geojsonseq", "--add-unique-id=type_id", "-o", f"/tmp/{region}.geojsonseq",
                    f"/tmp/{region}-f.osm.pbf"], check=True)
    uniq = {}
    with open(f"/tmp/{region}.geojsonseq", encoding="utf-8") as f:
        for line in f:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            ft = json.loads(line)
            t = ft.get("properties") or {}
            uid = ft.get("id") or ""
            if not uid or not wanted(t):
                continue
            c = centroid(ft["geometry"])
            if not c:
                continue
            if uid[0] == "a":
                num = int(uid[1:])
                uid = ("w" if num % 2 == 0 else "r") + str(num // 2)
            if uid in uniq:
                continue
            tags = {k: v for k, v in t.items() if not k.startswith(DROP_PREFIX) or k == "name:ja" or k == "name:en"}
            # 面の大きさ（ドッグランの広さの目安）
            if ft["geometry"]["type"] in ("Polygon", "MultiPolygon"):
                ring = ft["geometry"]["coordinates"][0] if ft["geometry"]["type"] == "Polygon" else ft["geometry"]["coordinates"][0][0]
                import math
                lat0 = math.radians(c[0])
                s = 0.0
                for i in range(len(ring) - 1):
                    x1, y1 = ring[i][0] * 111320 * math.cos(lat0), ring[i][1] * 110540
                    x2, y2 = ring[i + 1][0] * 111320 * math.cos(lat0), ring[i + 1][1] * 110540
                    s += x1 * y2 - x2 * y1
                tags["_area"] = round(abs(s) / 2)
            uniq[uid] = {"osm": uid, "lat": round(c[0], 6), "lng": round(c[1], 6), **tags}
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT / f"r-{region}.json.gz", "wt", encoding="utf-8") as f:
        json.dump(list(uniq.values()), f, ensure_ascii=False)
    print(region, len(uniq))


if __name__ == "__main__":
    main()
