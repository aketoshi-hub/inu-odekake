"""集めたデータを1つにまとめて data/spots.json を作る（ネット不要）。

  python3 scripts/merge.py

種類
- dogrun : ドッグラン
- cafe   : 犬連れOKのカフェ・レストラン、ドッグカフェ
- play   : 犬と遊べる・歩ける場所（犬OKの公園・海岸・施設・テーマパーク）
- stay   : 犬と泊まれる場所（ペット可の宿・キャンプ場・RVパーク）
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from net import load, dump  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
PREFS = ["北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県",
         "東京都", "神奈川県", "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県", "静岡県", "愛知県", "三重県",
         "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県",
         "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"]

NOTDOG = re.compile(r"(ホットドッグ|hot ?dog|ブルドッグ|bull ?dog|犬山|犬吠|犬鳴|犬丸|犬田|犬継|犬の馬場|犬伏|犬飼|犬塚|犬島|犬目|犬養|犬上|"
                    r"犬落|犬寄|犬頭|犬切|犬戻|犬挟|犬返|犬走|いぬい|イヌシデ|petit|petite|peter|petro|petal|petis|petticoat|carpet|crumpet|"
                    r"trumpet|puppet|サーティワン|わんぱく|ワンパク|corn ?dog|チリドッグ|dogenzaka|道玄坂|dogan|dogg|underdog|dogwood|"
                    r"ペットボトル|警察犬|八犬伝|ラーメンワンちゃん|麦犬|shake ?& ?dog|dogout|dog ?tail|わんこそば|わんこ蕎麦|いぬわし|わんこいん|カーペット|プレーリードッグ|メリーゴーランド|犬岩|犬都|ハチ公|ドッグフード|ドッグイヤー|corndog|ホットドック|パペット|トヨペット|マペット|アイスドッグ|dog ?stand|delidog)", re.I)
RUNWORD = re.compile(r"(ドッグラン|ﾄﾞｯｸﾞﾗﾝ|dog ?run|dog ?park|ドッグパーク|ドッグガーデン|dog ?garden|ドッグフィールド|ドッグ広場|"
                     r"わんわん広場|ワンワン広場|わんこ広場|犬の広場|いぬの広場|ドッグエリア|わんぱーく|ワンパーク|dog ?field)", re.I)
CAFEWORD = re.compile(r"(ドッグカフェ|dog ?cafe|犬カフェ|いぬカフェ|ペットカフェ|pet ?cafe|わんこ|ワンコ|わんちゃん|ワンちゃん|わんわん|ワンワン|"
                      r"with ?dog|dog|ドッグ|ペット)", re.I)
PLAYWORD = re.compile(r"(わんわん|ワンワン|ドッグ|dog|ペット|わんこ|ワンコ|犬の)", re.I)
DOGOK = {"yes", "leashed", "unleashed", "designated", "outside", "permissive", "可", "yes;leashed", "leashed;yes"}
CHAINS = re.compile(r"(スターバックス|starbucks|タリーズ|tully|ドトール|コメダ|マクドナルド|モスバーガー|ケンタッキー|サイゼリヤ|ガスト|デニーズ|"
                    r"ロイヤルホスト|すき家|吉野家|松屋|ミスタードーナツ)", re.I)


def km(a, b, c, d):
    p = math.pi / 180
    x = (d - b) * p * math.cos((a + c) / 2 * p)
    y = (c - a) * p
    return 6371 * math.hypot(x, y)


class Grid:
    def __init__(self, rows, cell=0.1):
        self.cell = cell
        self.g = defaultdict(list)
        for r in rows:
            self.g[(int(r["lat"] / cell), int(r["lng"] / cell))].append(r)

    def near(self, lat, lng, rkm):
        n = int(rkm / 9 / self.cell) + 1
        ci, cj = int(lat / self.cell), int(lng / self.cell)
        out = []
        for i in range(ci - n, ci + n + 1):
            for j in range(cj - n, cj + n + 1):
                for r in self.g.get((i, j), ()):
                    k = km(lat, lng, r["lat"], r["lng"])
                    if k <= rkm:
                        out.append((k, r))
        out.sort(key=lambda x: x[0])
        return out


def nm(t):
    return (t.get("name:ja") or t.get("name") or "").strip()


def text(t):
    return " ".join(t.get(k, "") for k in ("name", "name:ja", "name:en", "alt_name", "description", "description:ja"))


def clean(t):
    return NOTDOG.sub("", text(t))


def dogval(t):
    for k in ("dog", "pets", "pets_allowed"):
        if t.get(k):
            return t[k].strip().lower()
    return ""


def classify(t):
    a, le, to, na, hw = (t.get(k, "") for k in ("amenity", "leisure", "tourism", "natural", "highway"))
    dv = dogval(t)
    ok = dv in DOGOK or dv.startswith(("yes", "leashed"))
    if dv == "no":
        return None
    c = clean(t)
    if le == "dog_park" or t.get("dog_park") == "yes" or (RUNWORD.search(c) and not a and to not in ("hotel", "guest_house")):
        return "dogrun"
    if a in ("cafe", "restaurant", "fast_food", "ice_cream"):
        if ok or CAFEWORD.search(c):
            return "cafe"
        return None
    if to in ("hotel", "guest_house", "motel", "camp_site", "caravan_site", "chalet"):
        if ok or (to in ("hotel", "guest_house", "motel", "chalet") and PLAYWORD.search(c)):
            return "stay"
        return None
    if a in ("veterinary", "animal_boarding", "animal_training", "animal_shelter") or t.get("shop") in ("pet", "pet_grooming"):
        return None
    if hw:
        return None
    if ok and nm(t) and (le in ("park", "garden", "nature_reserve", "beach_resort", "playground", "pitch", "common") or na == "beach"
                         or to in ("attraction", "theme_park", "zoo", "viewpoint", "museum", "picnic_site") or a in ("marketplace",)):
        return "play"
    if nm(t) and (to in ("attraction", "theme_park") or le in ("park", "garden")) and PLAYWORD.search(c):
        return "play"
    return None


def num(s):
    m = re.search(r"\d+(\.\d+)?", str(s or ""))
    return float(m.group()) if m else None


def size_info(t):
    s = text(t) + " " + " ".join(f"{k}={v}" for k, v in t.items() if k.startswith(("dog", "dog_park")))
    out = []
    if re.search(r"小型犬(専用|のみ|限定)", s):
        out.append("小型犬専用")
    elif re.search(r"小型犬", s):
        out.append("小型犬エリアあり")
    if re.search(r"(中型|大型)犬", s):
        out.append("中・大型犬エリアあり" if "中型" in s else "大型犬エリアあり")
    if re.search(r"全犬種|全犬|フリー", s):
        out.append("全犬種エリアあり")
    for k in ("dog:size", "dog_park:size", "dog:max_weight"):
        if t.get(k):
            out.append(f"{k.split(':')[-1]}={t[k]}")
    return out


def ext_size(info):
    s = " ".join(f"{k} {v}" for k, v in info.items() if re.search(r"(犬種|サイズ|大きさ|エリア|ドッグラン)", k))
    out = []
    if re.search(r"全犬種", s):
        out.append("全犬種OK")
    elif re.search(r"大型犬", s) and not re.search(r"大型犬(不可|NG|は不可)", s):
        out.append("大型犬OKの表示あり")
    if re.search(r"小型犬(のみ|専用|限定)", s):
        out.append("小型犬専用")
    elif "小型犬" in s:
        out.append("小型犬エリアあり")
    return out


def addr_of(t):
    parts = [t.get(k, "") for k in ("addr:province", "addr:city", "addr:quarter", "addr:neighbourhood", "addr:block_number", "addr:housenumber")]
    a = t.get("addr:full") or "".join(parts)
    return a if len(a) > 4 else ""


def web_of(t):
    for k in ("website", "contact:website", "url", "contact:instagram", "contact:facebook"):
        w = (t.get(k) or "").split(";")[0].strip()
        if w:
            if k == "contact:instagram" and not w.startswith("http"):
                w = "https://www.instagram.com/" + w.lstrip("@")
            if w.startswith("http"):
                return w
    return ""


KEEP = ["opening_hours", "fee", "charge", "phone", "contact:phone", "indoor", "outdoor_seating", "lit", "surface", "barrier", "fence",
        "drinking_water", "toilets", "operator", "description", "description:ja", "cuisine", "dog", "pets", "pets_allowed", "access",
        "wheelchair", "parking", "capacity", "wikidata", "wikipedia", "image", "check_in", "check_out", "stars", "takeaway",
        "_area", "smoking", "reservation", "payment:cash", "brand"]


def main():
    raw = []
    for p in sorted((D / "raw" / "osm").glob("r-*.json.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            raw.extend(json.load(f))
    print("raw", len(raw))
    imp = load(D / "import_michi.json", [])
    addr = load(D / "addr.json", {})
    pref_pts = [x for x in imp if x.get("pref")]
    PG = Grid(pref_pts, 0.2)

    vets = [r for r in raw if r.get("amenity") == "veterinary" and nm(r)]
    shops = [r for r in raw if r.get("shop") in ("pet", "pet_grooming") and nm(r)]
    hotels = [r for r in raw if r.get("amenity") in ("animal_boarding",) and nm(r)]
    beaches = [r for r in raw if (r.get("natural") == "beach" or r.get("leisure") == "beach_resort") and nm(r) and dogval(r) != "no"]
    sapa = [r for r in raw if r.get("highway") in ("services", "rest_area") and nm(r)]
    michi = [x for x in imp if x["kind"] == "michi"]
    VG, SG, HG, BG, SAG, MG = (Grid(x) for x in (vets, shops, hotels, beaches, sapa, michi))

    def nearby_of(lat, lng):
        nb = {}
        v = VG.near(lat, lng, 10)[:4]
        if v:
            nb["vet"] = [{"name": nm(x), "km": round(d, 1), "lat": x["lat"], "lng": x["lng"], "phone": x.get("phone") or x.get("contact:phone", ""),
                          "opening_hours": x.get("opening_hours", ""), "website": web_of(x)} for d, x in v]
        v = SG.near(lat, lng, 5)[:4]
        if v:
            nb["shop"] = [{"name": nm(x), "km": round(d, 1), "lat": x["lat"], "lng": x["lng"], "opening_hours": x.get("opening_hours", ""),
                           "website": web_of(x)} for d, x in v]
        return nb

    spots = []
    for r in raw:
        k = classify(r)
        if not k:
            continue
        # 12/7 店名の一部（dog・ワン等）だけで拾った店・宿・公園は載せない。犬の可否タグがある所だけ
        if k in ("cafe", "stay", "play") and dogval(r) not in DOGOK and not dogval(r).startswith(("yes", "leashed")):
            continue
        name = nm(r)
        spots.append({"sid": r["osm"], "kind": k, "name": name, "lat": r["lat"], "lng": r["lng"], "t": {x: r[x] for x in KEEP if x in r},
                      "web": web_of(r), "address": addr_of(r), "src": "osm", "_raw": r})
    # ドッグランの重複（同じ場所の小型犬エリア・大型犬エリアなど）をまとめる
    runs = [s for s in spots if s["kind"] == "dogrun"]
    G = Grid(runs, 0.02)
    drop = set()
    for s in sorted(runs, key=lambda s: (-(s["t"].get("_area") or 0), not s["name"])):
        if s["sid"] in drop:
            continue
        for d, o in G.near(s["lat"], s["lng"], 0.12):
            if o is s or o["sid"] in drop:
                continue
            drop.add(o["sid"])
            s.setdefault("parts", []).append(o["name"] or "エリア")
            for kk, vv in o["t"].items():
                s["t"].setdefault(kk, vv)
            if not s["web"]:
                s["web"] = o["web"]
            s["t"]["_area"] = (s["t"].get("_area") or 0) + (o["t"].get("_area") or 0)
    spots = [s for s in spots if s["sid"] not in drop]
    # 同じ名前・ほぼ同じ場所の重複
    seen = {}
    out = []
    for s in spots:
        key = (s["kind"], s["name"], round(s["lat"], 3), round(s["lng"], 3))
        if s["name"] and key in seen:
            continue
        seen[key] = 1
        out.append(s)
    spots = out

    for s in spots:
        r = s.pop("_raw")
        lat, lng = s["lat"], s["lng"]
        a = addr.get(f"{lat:.5f},{lng:.5f}")
        if a and a[0]:
            s["pref"], s["city"] = a[0], a[1]
            if not s["address"]:
                s["address"] = a[0] + a[1] + a[2]
                s["addr_approx"] = True
        else:
            pr = r.get("addr:province") if r.get("addr:province") in PREFS else ""
            if not pr:
                nn = PG.near(lat, lng, 40)
                pr = nn[0][1]["pref"] if nn else ""
            s["pref"] = pr
            s["city"] = r.get("addr:city", "")
        # 名前がない場所に名前をつける
        if not s["name"]:
            m = MG.near(lat, lng, 0.4)
            sa = SAG.near(lat, lng, 0.4)
            if s["kind"] == "dogrun":
                if m:
                    s["name"] = f'{m[0][1]["name"]}のドッグラン'
                elif sa:
                    s["name"] = f'{sa[0][1]["name"].strip()}のドッグラン'
                else:
                    s["name"] = f'{s.get("city") or s.get("pref") or ""}のドッグラン'.lstrip("の")
                s["noname"] = True
            else:
                s["name"] = {"cafe": "犬連れOKの店", "play": "犬と歩ける場所", "stay": "犬と泊まれる宿"}[s["kind"]]
                s["noname"] = True
        # 併設
        m = MG.near(lat, lng, 0.35)
        if m:
            s["in_michi"] = {"sid": m[0][1]["sid"], "name": m[0][1]["name"]}
        sa = SAG.near(lat, lng, 0.35)
        if sa and r.get("highway") is None:
            sname = sa[0][1]["name"].strip()
            if re.search(r"(SA|PA|サービスエリア|パーキングエリア|ハイウェイオアシス|ハイウェイ)", sname) or sa[0][1].get("highway") == "services":
                s["in_sapa"] = sname
        s["size"] = size_info(r)
        # まわり
        nb = {}
        v = VG.near(lat, lng, 10)[:4]
        if v:
            nb["vet"] = [{"name": nm(x), "km": round(d, 1), "lat": x["lat"], "lng": x["lng"], "phone": x.get("phone") or x.get("contact:phone", ""),
                          "opening_hours": x.get("opening_hours", ""), "website": web_of(x)} for d, x in v]
        v = SG.near(lat, lng, 5)[:4]
        if v:
            nb["shop"] = [{"name": nm(x), "km": round(d, 1), "lat": x["lat"], "lng": x["lng"], "opening_hours": x.get("opening_hours", ""),
                           "website": web_of(x)} for d, x in v]
        v = BG.near(lat, lng, 8)[:3]
        if v and s["kind"] != "play":
            nb["beach"] = [{"name": nm(x), "km": round(d, 1), "lat": x["lat"], "lng": x["lng"], "dog": dogval(x)} for d, x in v]
        s["nearby"] = nb

    # 道の駅のドッグラン（公式の設備に「ドッグラン」とある駅で、地図データにまだない場合）
    have = Grid([s for s in spots if s["kind"] == "dogrun"], 0.05)
    for m in michi:
        if "ドッグラン" in (m.get("facilities") or []) and not have.near(m["lat"], m["lng"], 0.5):
            spots.append({"sid": "m" + m["sid"].lstrip("m"), "kind": "dogrun", "name": f'{m["name"]}のドッグラン', "lat": m["lat"], "lng": m["lng"],
                          "t": {"opening_hours_text": m.get("hours", "")}, "web": (m.get("web") or [""])[0], "address": m.get("address", ""),
                          "pref": m.get("pref", ""), "city": m.get("city", ""), "src": "michi", "src_url": m.get("src"), "fetched": m.get("fetched"),
                          "in_michi": {"sid": m["sid"], "name": m["name"]}, "size": [], "nearby": {}, "tel": m.get("tel", "")})
    # RVパーク等（ペット可）
    for x in imp:
        if x["kind"] != "rv":
            continue
        spots.append({"sid": "r" + x["sid"].lstrip("r"), "kind": "stay", "stay_kind": "rv", "name": x["name"], "lat": x["lat"], "lng": x["lng"],
                      "t": {}, "web": "", "address": x.get("address", ""), "pref": x.get("pref", ""), "city": x.get("city", ""),
                      "src": x.get("srcname") or "kurumatabi", "src_url": x.get("src"), "fetched": x.get("fetched"), "rv": x["rv"],
                      "kind_ja2": x.get("kind_ja", ""), "tel": x.get("tel", ""), "size": [], "nearby": {}})

    # ペット情報サイト（Honda Dog・ウォーカープラス）。地図データと同じ場所なら情報を足し、なければ新しく載せる
    def pref_of(a):
        for p in PREFS:
            if (a or "").startswith(p):
                return p
        return ""

    def norm(n):
        return re.sub(r"[\s　・\-－（）()「」『』&＆!！]", "", (n or "").lower())

    ext = []
    HCAT = {"cafe": "cafe", "shop": "cafe", "dogrun": "dogrun", "complex": "play", "hotel": "stay"}
    for x in load(D / "hondadog.json", []):
        if not x.get("lat") or x.get("cat") not in HCAT:
            continue
        sid = "hd-" + x["url"].rstrip("/").split("/")[-1]
        info = x.get("info", {})
        ext.append({"sid": sid, "kind": HCAT[x["cat"]], "name": x["name"], "lat": x["lat"], "lng": x["lng"], "address": x.get("address", ""),
                    "tel": x.get("tel", ""), "web": info.get("ホームページ", "") if info.get("ホームページ", "").startswith("http") else "",
                    "ext": {"site": "Honda Dog", "url": x["url"], "fetched": x.get("fetched"), "info": info}, "shop_kind": x["cat"]})
    for x in load(D / "walker.json", []):
        if not x.get("lat") or not x.get("name"):
            continue
        info = x.get("info", {})
        pet = info.get("ペットの同伴", "")
        if not pet:  # 同伴の記載がない所は載せない
            continue
        if re.search(r"(不可|なし|NG)", pet) and not re.search(r"(一部|可)", pet.replace("不可", "")):
            continue
        cat = info.get("カテゴリ・タグ", "")
        kind = ("cafe" if re.search(r"(カフェ|レストラン|グルメ|食堂|ランチ|スイーツ|パン|そば|うどん|ラーメン|居酒屋|バー|料理)", cat) else
                "stay" if re.search(r"(ホテル|旅館|民宿|ペンション|宿|キャンプ|グランピング|コテージ)", cat) else "play")
        sid = x["url"].rstrip("/").split("/")[-1]
        ext.append({"sid": sid, "kind": kind, "name": x["name"], "lat": x["lat"], "lng": x["lng"], "address": info.get("住所", ""),
                    "tel": info.get("電話番号（メイン）", ""), "web": info.get("公式サイト", ""),
                    "ext": {"site": "ウォーカープラス", "url": x["url"], "fetched": x.get("fetched"), "info": info}})
    YK = {"eat": "cafe", "shopping": "cafe", "stay": "stay"}
    for x in load(D / "yamanashi.json", []):
        if not x.get("lat") or not x.get("name"):
            continue
        info = x.get("info", {})
        ext.append({"sid": "yk-" + x["cat"] + x["url"].split("pet_")[-1].split(".")[0], "kind": YK.get(x["cat"], "play"), "name": x["name"],
                    "lat": x["lat"], "lng": x["lng"], "address": ("山梨県" + info.get("住所", "")) if info.get("住所") and not info["住所"].startswith("山梨") else info.get("住所", ""),
                    "tel": info.get("電話番号", ""), "web": info.get("ホームページ", "") or info.get("URL", ""),
                    "ext": {"site": "山梨県公式観光情報（ペット同伴）", "url": x["url"], "fetched": x.get("fetched"), "info": info}})
    for x in load(D / "manual.json", []):
        ext.append({"sid": x["sid"], "kind": x["kind"], "name": x["name"], "lat": x["lat"], "lng": x["lng"], "address": x.get("address", ""),
                    "tel": x.get("tel", ""), "web": x.get("web", ""), "approx": x.get("approx"),
                    "ext": {"site": x.get("src_name", "公式サイト"), "url": x.get("src_url", x.get("web", "")), "fetched": x.get("fetched"), "info": x.get("info", {})}})
    EG = Grid([s for s in spots], 0.02)
    for x in ext:
        hit = None
        for d, o in EG.near(x["lat"], x["lng"], 0.25):
            a, b = norm(o["name"]), norm(x["name"])
            if a and b and (a in b or b in a or (len(a) >= 5 and a[:5] == b[:5])):
                hit = o
                break
        if hit:
            hit.setdefault("exts", []).append(x["ext"])
            if not hit.get("web") and x["web"]:
                hit["web"] = x["web"]
            if not hit.get("tel") and x["tel"]:
                hit["tel"] = x["tel"]
            if x["address"] and (not hit.get("address") or hit.get("addr_approx")):
                hit["address"], hit["addr_approx"] = x["address"], False
            if hit.get("noname"):
                hit["name"], hit["noname"] = x["name"], False
            continue
        a = addr.get(f'{x["lat"]:.5f},{x["lng"]:.5f}')
        spots.append({"sid": x["sid"], "kind": x["kind"], "name": x["name"], "lat": x["lat"], "lng": x["lng"], "t": {}, "web": x["web"],
                      "address": x["address"], "tel": x["tel"], "pref": (a[0] if a and a[0] else pref_of(x["address"])),
                      "city": (a[1] if a and a[0] else ""), "src": "ext", "exts": [x["ext"]], "size": ext_size(x["ext"]["info"]),
                      "nearby": nearby_of(x["lat"], x["lng"])})
    for s in spots:
        for x in s.get("exts", []):
            for z in ext_size(x["info"]):
                if z not in s.get("size", []):
                    s.setdefault("size", []).append(z)
    # まわりの犬スポット（ほかの種類）
    for s in spots:
        if s["src"] not in ("osm", "ext"):
            lat, lng = s["lat"], s["lng"]
            v = VG.near(lat, lng, 10)[:4]
            if v:
                s["nearby"]["vet"] = [{"name": nm(x), "km": round(d, 1), "lat": x["lat"], "lng": x["lng"], "phone": x.get("phone", ""),
                                       "opening_hours": x.get("opening_hours", ""), "website": web_of(x)} for d, x in v]
    CITY = re.compile(r"^(東京都|北海道|(?:京都|大阪)府|.{2,3}県)?\s*((?:.{1,6}?郡)?.{1,6}?[市町村](?:.{1,4}?区)?|.{1,4}?区)")
    for s in spots:
        if not s.get("city") and s.get("address"):
            m = CITY.match(s["address"].replace(" ", ""))
            if m:
                s["city"] = re.sub(r"^.{1,6}?郡", "", m.group(2))
                if not s.get("pref") and m.group(1):
                    s["pref"] = m.group(1)
        s["city"] = s.get("city") or ""
        s["pref"] = s.get("pref") or ""
    AG = Grid(spots, 0.1)
    for s in spots:
        rel = defaultdict(list)
        for d, o in AG.near(s["lat"], s["lng"], 25):
            if o is s:
                continue
            lim = {"dogrun": 15, "cafe": 10, "play": 10, "stay": 25}[o["kind"]]
            if d <= lim and len(rel[o["kind"]]) < 6:
                rel[o["kind"]].append({"sid": o["sid"], "name": o["name"], "km": round(d, 1), "lat": o["lat"], "lng": o["lng"]})
        s["rel"] = dict(rel)
        # 情報の多さ（並べ替え用）
        t = s["t"]
        sc = 1.0
        sc += 1.0 if s.get("web") else 0
        sc += 0.6 if t.get("opening_hours") or t.get("opening_hours_text") else 0
        sc += 0.4 if t.get("phone") or t.get("contact:phone") or s.get("tel") else 0
        sc += 0.5 if s.get("size") else 0
        sc += 0.3 if t.get("fee") else 0
        sc += 0.6 if not s.get("noname") else 0
        sc += 0.4 if s.get("in_michi") or s.get("in_sapa") else 0
        sc += 1.0 if s.get("exts") else 0
        sc += 0.3 if t.get("_area", 0) and t["_area"] > 800 else 0
        # 犬OKの根拠が地図データ（OSM）のタグだけの店・宿・公園は「未確認」扱い
        s["weak"] = s["src"] == "osm" and s["kind"] != "dogrun" and not s.get("exts")
        if s["weak"]:
            sc -= 1.5
        s["score"] = round(max(min(sc, 5), 0.5), 1)
    spots.sort(key=lambda s: (PREFS.index(s["pref"]) if s.get("pref") in PREFS else 99, s["kind"], s["name"]))
    dump(D / "spots.json", spots)
    from collections import Counter
    print("spots", len(spots), Counter(s["kind"] for s in spots), "no pref", sum(1 for s in spots if not s.get("pref")))


if __name__ == "__main__":
    main()
