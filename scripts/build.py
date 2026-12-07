"""data/spots.json から静的サイトを public/ に作る。

  python3 scripts/build.py            # 一般公開
  python3 scripts/build.py --private  # 検索エンジンに載せない試作
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public"
DATA = ROOT / "data"
SITE_URL = "https://inu-odekake.pages.dev"
SITE_NAME = "犬とおでかけ全国マップ"
TAGLINE = "ドッグラン・犬OKカフェ・犬と泊まれる場所"
PUBLIC = "--private" not in sys.argv

PREFS = ["北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県",
         "東京都", "神奈川県", "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県", "静岡県", "愛知県", "三重県",
         "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県",
         "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"]
AREAS = [("北海道", ["北海道"]),
         ("東北", ["青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県"]),
         ("関東", ["茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県"]),
         ("甲信越・北陸", ["山梨県", "長野県", "新潟県", "富山県", "石川県", "福井県"]),
         ("東海", ["静岡県", "愛知県", "岐阜県", "三重県"]),
         ("近畿", ["滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県"]),
         ("中国", ["鳥取県", "島根県", "岡山県", "広島県", "山口県"]),
         ("四国", ["徳島県", "香川県", "愛媛県", "高知県"]),
         ("九州・沖縄", ["福岡県", "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"])]
KIND = {  # 表示名, 色, 絵文字, URL名（並び順＝一覧で上に出す順）
    "cafe": ("犬OKカフェ・店", "#ff6b3d", "☕", "cafe"),
    "dogrun": ("ドッグラン", "#0ca678", "🐕", "dogrun"),
    "play": ("犬と遊べる・歩ける", "#2f80ed", "🌳", "play"),
    "stay": ("犬と泊まれる", "#8e6cd8", "🏕", "stay"),
}
def e(x):
    return "" if x is None else html.escape(str(x))


def pref_no(p):
    return PREFS.index(p) + 1 if p in PREFS else 0


def gq(name, lat, lng):
    return f"https://www.google.com/maps/search/{urllib.parse.quote(name)}/@{lat},{lng},17z"


def gdir(lat, lng):
    return f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}"


DAYS = {"Mo": "月", "Tu": "火", "We": "水", "Th": "木", "Fr": "金", "Sa": "土", "Su": "日", "PH": "祝"}


def oh_ja(s):
    if not s:
        return ""
    if s.strip() == "24/7":
        return "24時間"
    t = s
    for k, v in DAYS.items():
        t = re.sub(rf"\b{k}\b", v, t)
    t = t.replace(" off", " 休み").replace("off", "休み").replace("; ", " ／ ").replace(";", " ／ ").replace(",", "・")
    t = re.sub(r"(\D)-(\D)", r"\1〜\2", t)
    t = t.replace("closed", "休み").replace("sunrise", "日の出").replace("sunset", "日没")
    month = {"Jan": "1月", "Feb": "2月", "Mar": "3月", "Apr": "4月", "May": "5月", "Jun": "6月", "Jul": "7月", "Aug": "8月", "Sep": "9月",
             "Oct": "10月", "Nov": "11月", "Dec": "12月"}
    for k, v in month.items():
        t = re.sub(rf"\b{k}\b", v, t)
    return t


def km_txt(k):
    return f"{int(k * 1000)}m" if k < 1 else f"{k:.1f}km"


def tel_of(s):
    t = s.get("t", {})
    return s.get("tel") or t.get("phone") or t.get("contact:phone") or ""


DOGTXT = {"yes": "犬OK", "leashed": "リードをつければOK", "unleashed": "ノーリードOK", "designated": "犬のための場所", "outside": "屋外（テラス）ならOK",
          "permissive": "犬OK（黙認）", "可": "犬OK"}


def dog_rule(s):
    t = s.get("t", {})
    v = (t.get("dog") or t.get("pets") or t.get("pets_allowed") or "").lower()
    if s.get("rv"):
        return s["rv"].get("pet", "")
    r = DOGTXT.get(v.split(";")[0], v)
    if not r:
        for x in s.get("exts", []):
            for k, val in x.get("info", {}).items():
                if re.search(r"(犬の同伴|ペットの同伴|わんこ利用可能エリア|入店可能犬種)", k):
                    return val[:40]
    return r


def fee_txt(t):
    f = t.get("fee", "")
    if f == "no":
        return "無料"
    if f == "yes":
        return "有料" + (f'（{t["charge"]}）' if t.get("charge") else "")
    return f or (t.get("charge") or "")


def indoor(s):
    t = s.get("t", {})
    if t.get("indoor") == "yes":
        return "室内"
    if (t.get("dog") or "") == "outside":
        return "テラス席など屋外のみ"
    if s["kind"] == "dogrun":
        return "屋内" if t.get("indoor") == "yes" or "屋内" in s["name"] or "室内" in s["name"] else ""
    if t.get("outdoor_seating") == "yes":
        return "テラス席あり"
    return ""


def badges(s, photos=None):
    t = s.get("t", {})
    out = []
    if s.get("weak"):
        out.append(("w", "犬OK未確認"))
    if s.get("kind") == "cafe" and s.get("web"):
        out.append(("", "公式サイトあり"))
    for z in s.get("size", [])[:2]:
        if "=" not in z:
            out.append(("g", z))
    f = fee_txt(t)
    if f == "無料":
        out.append(("g", "無料"))
    ind = indoor(s)
    if ind:
        out.append(("o", ind))
    if t.get("lit") == "yes":
        out.append(("", "夜間照明"))
    if s.get("in_michi"):
        out.append(("", "道の駅"))
    if s.get("in_sapa"):
        out.append(("", "高速SA・PA"))
    if s.get("stay_kind") == "rv":
        out.append(("o", "車中泊OK"))
    dr = dog_rule(s)
    if dr and s["kind"] != "dogrun" and len(dr) < 14:
        out.append(("g", dr))
    if (s.get("t", {}).get("_area") or 0) >= 1500 and s["kind"] == "dogrun":
        out.append(("g", "広い"))
    return out


def index_row(s, photos):
    ph = photos.get(s["sid"], [])
    nb = s.get("nearby", {})
    t = s.get("t", {})
    sz = " ".join(s.get("size", []))
    return {
        "i": s["sid"], "n": s["name"], "k": s["kind"], "p": pref_no(s.get("pref")), "c": s.get("city", ""),
        "la": round(s["lat"], 5), "lo": round(s["lng"], 5), "sc": s.get("score", 0),
        "ph": ph[0]["thumb"] if ph else "", "ic": [x[1] for x in badges(s)][:4],
        "f": "".join([
            "w" if s.get("web") else "",
            "h" if t.get("opening_hours") or t.get("opening_hours_text") else "",
            "0" if t.get("fee") == "no" else "",
            "i" if t.get("indoor") == "yes" else "",
            "L" if ("大型" in sz or "全犬種" in sz) else "",
            "S" if "小型" in sz else "",
            "m" if s.get("in_michi") or s.get("in_sapa") else "",
            "n" if t.get("lit") == "yes" else "",
            "v" if nb.get("vet") and nb["vet"][0]["km"] <= 3 else "",
            "c" if s.get("stay_kind") == "rv" else "",
        ]),
    }


CSS = """
:root{color-scheme:light;--bg:#fff;--bg2:#f3f8f1;--ink:#1d2a2a;--ink2:#5b6a6a;--line:#e3ebe3;--card:#fff;--green:#0ca678;--orange:#ff6b3d;
--blue:#2f80ed;--purple:#8e6cd8;--yellow:#ffc933;--pop:linear-gradient(90deg,#0ca678,#ffc933 35%,#ff6b3d 65%,#8e6cd8)}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Noto Sans JP",system-ui,-apple-system,sans-serif;line-height:1.75;font-size:16px;overflow-x:hidden}
a{color:var(--blue)}
header.site{position:sticky;top:0;z-index:50;background:rgba(255,255,255,.95);backdrop-filter:blur(6px);box-shadow:0 2px 10px rgba(29,42,42,.06)}
header.site:after{content:"";display:block;height:4px;background:var(--pop)}
header.site .in{max-width:1100px;margin:0 auto;padding:8px 16px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.logo{font-weight:900;font-size:19px;color:var(--green);text-decoration:none;letter-spacing:.03em;line-height:1.2}
.logo small{display:block;font-size:10px;font-weight:400;color:var(--ink2);letter-spacing:.06em}
nav.main{display:flex;gap:2px;margin-left:auto;flex-wrap:wrap}
nav.main a{color:var(--ink);text-decoration:none;font-size:14px;padding:6px 10px;border-radius:999px;font-weight:700}nav.main a:hover{background:#fff3c4}
main{max-width:1100px;margin:0 auto;padding:0 16px 64px;overflow-wrap:anywhere}
.hero{margin:18px -4px 6px;padding:26px 20px 18px;border-radius:24px;background:radial-gradient(circle at 92% 14%,#ffe066 0 54px,transparent 55px),linear-gradient(135deg,#e3fbe9 0%,#fff4cc 50%,#ffe3ec 100%)}
.hero h1{font-size:clamp(25px,6vw,40px);line-height:1.35;margin:0 0 10px}
.hero p{color:#3d4b4b;margin:0 0 6px;max-width:720px}
.stats{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}
.stats a{background:#fff;box-shadow:0 2px 8px rgba(29,42,42,.08);border-radius:14px;padding:8px 12px;font-size:13px;color:var(--ink2);text-decoration:none}
.stats b{display:block;font-size:22px;color:var(--c)}
.search{margin:16px 0 8px}
.search input{width:100%;font-size:17px;padding:14px 16px;border-radius:14px;border:3px solid var(--green);box-shadow:0 4px 14px rgba(12,166,120,.15);background:#fff;color:var(--ink);font-family:inherit}
.panel{background:var(--bg2);border-radius:16px;padding:12px 14px;margin:10px 0 16px}
.lab{font-size:12px;color:var(--ink2);font-weight:700;margin:6px 0 2px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:4px 0 6px}
.chip{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:999px;padding:6px 12px;font-size:13px;cursor:pointer;font-family:inherit;text-decoration:none;line-height:1.3}
.chip.on{background:var(--green);color:#fff;border-color:var(--green);font-weight:700}
.count{font-size:14px;color:var(--ink2);margin:6px 0 10px}.count b{font-size:20px;color:var(--ink)}
.list{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.card{display:flex;gap:12px;background:#fff;border:1px solid var(--line);box-shadow:0 2px 8px rgba(29,42,42,.05);transition:transform .15s,box-shadow .15s;border-left:5px solid var(--c);border-radius:14px;padding:10px 12px;text-decoration:none;color:var(--ink)}
.card:hover{transform:translateY(-2px);box-shadow:0 8px 18px rgba(29,42,42,.12)}
.card .ph{flex:0 0 76px;height:76px;border-radius:10px;background:var(--bg2) center/cover no-repeat;display:flex;align-items:center;justify-content:center;font-size:30px}
.card .nm{font-weight:700;line-height:1.4}
.card .sub{font-size:12px;color:var(--ink2)}
.card .ic{display:flex;gap:4px;flex-wrap:wrap;margin-top:4px}
.ic span{font-size:11px;border-radius:5px;padding:1px 6px;background:var(--bg2);color:var(--ink2)}
.ic span.g{background:#e0f6ee;color:#087f5b}.ic span.o{background:#fff0e8;color:#d9480f}.ic span.w{background:#fff3cd;color:#7a5a00;border:1px solid #f0c36d}
.kb{display:inline-block;font-size:11px;font-weight:700;color:#fff;background:var(--c);border-radius:4px;padding:0 6px;margin-right:4px}
.more{display:block;margin:16px auto;padding:12px 28px;border-radius:999px;border:0;background:var(--orange);color:#fff;font-weight:700;box-shadow:0 4px 12px rgba(255,107,61,.3);font-size:15px;cursor:pointer;font-family:inherit}
.area-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;margin:12px 0 24px}
.area{background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.area h3{margin:0 0 6px;font-size:16px}.area a{display:inline-block;margin:2px 8px 2px 0;font-size:14px}
h2.sec{font-size:21px;margin:30px 0 8px}h2.sec:after{content:"";display:block;width:56px;height:5px;border-radius:3px;background:var(--pop);margin-top:4px}
.sp-head{padding:20px 0 6px}.sp-head h1{font-size:clamp(23px,5.5vw,34px);margin:4px 0;line-height:1.35}
.sp-head .where{color:var(--ink2);font-size:14px}
.gallery{display:flex;gap:8px;overflow-x:auto;scroll-snap-type:x mandatory;margin:10px -16px;padding:0 16px}
.gallery figure{margin:0;flex:0 0 min(86%,520px);scroll-snap-align:start}
.gallery img{width:100%;aspect-ratio:3/2;object-fit:cover;border-radius:12px;background:var(--bg2)}
.gallery figcaption{font-size:10px;color:var(--ink2);line-height:1.4;margin-top:2px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin:14px 0}
.tile{background:var(--bg2);border-radius:12px;padding:8px 10px}
.tile .k{font-size:11px;color:var(--ink2)}.tile .v{font-weight:700;line-height:1.4}.tile .v small{font-weight:400;font-size:12px;color:var(--ink2)}
.btns{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin:12px 0}
.btn{display:flex;justify-content:center;align-items:center;padding:12px;border-radius:12px;border:1px solid var(--ink);color:var(--ink);background:#fff;text-decoration:none;font-weight:700;font-size:15px;text-align:center}
.btn.pri{background:var(--green);border-color:var(--green);color:#fff;box-shadow:0 4px 12px rgba(12,166,120,.3)}
.note{font-size:13px;border-radius:12px;padding:10px 12px;margin:10px 0;background:#fff6ef;border:1px solid #ffd2b8}
.note.ok{background:#ecfaf3;border-color:#b2ead3}
.note.warn{background:#fff3cd;border-color:#f0c36d}
.caution{background:#fff3cd;border-bottom:1px solid #f0c36d;font-size:13px;line-height:1.6;padding:8px 16px;text-align:center}
.caution b{font-weight:700}
.weakmark{display:inline-block;font-size:11px;background:#fff3cd;border:1px solid #f0c36d;border-radius:8px;padding:0 6px;margin-left:4px;color:#7a5a00}
section.blk{margin:26px 0}
section.blk h2{font-size:19px;margin:0 0 8px;padding:2px 0 4px 12px;border-left:6px solid var(--yellow);border-bottom:2px dashed var(--line)}
section.blk h2 small{font-size:12px;font-weight:400;color:var(--ink2);margin-left:6px}
table.info{width:100%;border-collapse:collapse;font-size:14px}
table.info th{text-align:left;white-space:nowrap;color:var(--ink2);font-weight:400;padding:6px 10px 6px 0;vertical-align:top;width:7.5em}
table.info td{padding:6px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere;word-break:break-word}
ul.pois{list-style:none;margin:0;padding:0}
ul.pois li{padding:8px 0;border-bottom:1px dashed var(--line);font-size:14px}
ul.pois .n{font-weight:700}ul.pois .d{color:var(--ink2);font-size:12px;margin-left:6px}
ul.pois .h{display:block;color:var(--ink2);font-size:12px}ul.pois a.m{font-size:12px;margin-left:6px;white-space:nowrap}
iframe.gmap{width:100%;height:320px;border:0;border-radius:12px}
.src{font-size:12px;color:var(--ink2)}
.disc{font-size:11px;line-height:1.6;color:var(--ink2);margin:-4px 0 8px}
.mm{height:320px;border-radius:14px;border:1px solid var(--line);z-index:0}
.mm-leg{display:flex;gap:6px;flex-wrap:wrap;margin:4px 0 8px}
.mm-b{font-family:inherit;font-size:12px;border-radius:999px;padding:4px 10px;border:2px solid var(--c);background:#fff;color:var(--c);font-weight:700;cursor:pointer}
.mm-b.on{background:var(--c);color:#fff}
.mm-pin,.mm-me{background:none;border:0}
.mm-pin span{display:flex;width:26px;height:26px;border-radius:50%;align-items:center;justify-content:center;color:#fff;font-size:13px;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.3)}
.mm-pin b,.mm-me b{position:absolute;left:28px;top:4px;white-space:nowrap;font-size:11px;font-weight:700;color:#1d2a2a;text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff}
.mm-me span{display:flex;width:34px;height:34px;border-radius:50%;align-items:center;justify-content:center;background:#1d2a2a;color:#ffc933;font-size:18px;border:3px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.35)}
.mm-me b{left:38px;top:7px;font-size:13px}
.affbox{background:#fffbea;border-radius:14px;padding:12px 14px}.affbox h2{border-left-color:var(--orange)!important}
.pr{font-size:11px;font-weight:700;color:#fff;background:#999;border-radius:4px;padding:0 5px;margin-left:8px;vertical-align:2px}
ul.aff{list-style:none;padding:0;margin:4px 0 8px;display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:6px}
ul.aff a{display:flex;flex-direction:column;background:#fff;border:1px solid var(--line);border-radius:10px;padding:8px 10px;text-decoration:none;color:var(--ink)}
ul.aff img{max-width:100%;border-radius:6px}ul.aff .n{font-weight:700;font-size:14px}ul.aff .d{font-size:12px;color:var(--ink2)}ul.aff .px{display:none}
footer{border-top:4px solid transparent;border-image:var(--pop) 1;background:var(--bg2);padding:24px 16px;color:var(--ink2);font-size:12px;text-align:center}
footer .op{font-weight:700;color:var(--ink);margin-bottom:6px}
#map{height:calc(100vh - 150px);min-height:420px;border-radius:12px;border:1px solid var(--line)}
.crumb{font-size:12px;color:var(--ink2);margin-top:12px}.crumb a{color:var(--ink2)}
.tips{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px;margin:10px 0}
.tips div{background:var(--bg2);border-radius:14px;padding:12px 14px;font-size:14px}.tips b{display:block;margin-bottom:4px}
"""


def page(title, body, desc="", path="/", extra_head=""):
    robots = "" if PUBLIC else '<meta name="robots" content="noindex,nofollow">'
    full = f"{title}｜{SITE_NAME}" if title != SITE_NAME else f"{SITE_NAME}｜{TAGLINE}"
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(full)}</title><meta name="description" content="{e(desc or TAGLINE)}">{robots}
<link rel="canonical" href="{SITE_URL}{path}"><link rel="alternate" type="application/rss+xml" title="{SITE_NAME}" href="{SITE_URL}/feed.xml">
<meta property="og:title" content="{e(full)}"><meta property="og:description" content="{e(desc or TAGLINE)}"><meta property="og:type" content="website"><meta property="og:url" content="{SITE_URL}{path}">
<link rel="icon" href="data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><text y=%22.9em%22 font-size=%2290%22>🐕</text></svg>">
<link rel="stylesheet" href="/style.css">{extra_head}</head><body>
<header class="site"><div class="in"><a class="logo" href="/">{SITE_NAME}<small>{TAGLINE}</small></a>
<nav class="main"><a href="/">さがす</a><a href="/map/">地図</a><a href="/area/">地域別</a><a href="/about/">このサイトについて</a></nav></div></header>
<div class="caution">掲載情報は変更されていたり、古くなっていたり、間違っていることがあります。犬を連れて行けるか、営業時間・料金・ルールは、出かける前に必ず施設に直接確かめてください。このサイトは参考情報で、掲載内容による損害などの責任は負いません。</div>
<main>{body}</main>
<footer><div class="op">運営：未来エージェンシー株式会社</div>{SITE_NAME}　地図データ：© OpenStreetMap contributors（ODbL）／道の駅：道の駅公式ホームページ（全国「道の駅」連絡会）／車中泊施設：くるま旅クラブ・RV-Park.jp（日本RV協会）の掲載情報／犬連れ情報の一部：Honda Dog・ウォーカープラスの掲載情報／住所：国土地理院／写真：Wikimedia Commons（写真ごとに撮影者とライセンスを表示）<br>掲載情報は取得した時点のもので、変更されていたり古かったり、間違っている場合があります。犬を連れて行けるか、営業時間・料金・ルールは、出かける前に必ず施設の公式情報や電話で確かめてください。当サイトは参考情報の提供のみを目的としており、掲載内容の正確さを保証せず、掲載内容の利用によって生じた損害について責任を負いません。
<div style="margin-top:8px"><a href="http://webservice.recruit.co.jp/"><img src="http://webservice.recruit.co.jp/banner/hotpepper-s.gif" alt="ホットペッパーグルメ Webサービス" width="135" height="17" border="0" title="ホットペッパーグルメ Webサービス"></a> 飲食店の写真の一部：【画像提供：ホットペッパー グルメ】</div></footer>
<script>document.addEventListener('click',function(ev){{var a=ev.target.closest&&ev.target.closest('a[href]');if(!a)return;var h=a.getAttribute('href');if(/^https?:/.test(h)&&a.host!==location.host){{a.target='_blank';a.rel=(a.rel?a.rel+' ':'')+'noopener'}}}},true)</script>
</body></html>"""


AFF = {"groups": []}


def aff_section(s):
    out = ""
    for g in AFF.get("groups", []):
        if g.get("only") and s["kind"] not in g["only"]:
            continue
        items = [x for x in g.get("items", []) if x.get("url")]
        if not items:
            continue
        lis = "".join(
            f'<li><a href="{e(x["url"])}" target="_blank" rel="sponsored noopener">'
            + (f'<img src="{e(x["img"])}" alt="" loading="lazy">' if x.get("img") else "")
            + f'<span class="n">{e(x["name"])}</span>' + (f'<span class="d">{e(x["desc"])}</span>' if x.get("desc") else "")
            + '</a>' + (f'<img class="px" src="{e(x["px"])}" width="1" height="1" alt="">' if x.get("px") else "") + '</li>' for x in items)
        out += f'<h3>{e(g["title"])}</h3><ul class="aff">{lis}</ul>'
    if not out:
        return ""
    return (f'<section class="blk affbox"><h2>犬とのおでかけ準備<span class="pr">PR</span></h2>{out}'
            '<p class="src">この枠には広告（アフィリエイトリンク）が入っています。リンク先での申し込みや購入により、運営者が紹介料を受け取ることがあります。</p></section>')


def stance(s):
    k = s["kind"]
    src = s.get("src")
    if s.get("stay_kind") == "rv":
        return ('<div class="note ok">車中泊を受け入れている有料施設（RVパーク・くるま旅パークなど）で、掲載元にペット同伴可とある場所です。'
                'ペットのルール（ケージ、サイズ、頭数、追加料金など）は施設ごとに違うので、予約のときに確かめてください。</div>')
    if src == "ext" or s.get("exts"):
        site = "・".join(dict.fromkeys(x["site"] for x in s.get("exts", [])))
        lead = (f"{e(site)}で、犬連れで利用できると案内している場所です。" if "公式" in site else
                f"ペット情報サイト（{e(site)}）に、犬連れで利用できる施設として載っている場所です。")
        return (f'<div class="note ok">{lead}'
                '犬が入れる範囲（店内・テラス・一部エリア）、犬の大きさ、料金は変わることがあるので、行く前に施設に確かめてください。</div>')
    if src == "michi":
        return '<div class="note ok">道の駅の公式情報で、設備に「ドッグラン」とある駅です。場所・利用時間・利用条件は駅に確かめてください。</div>'
    if k == "dogrun":
        return ('<div class="note ok">地図データ（OpenStreetMap）にドッグランとして登録されている場所です。'
                '利用登録やワクチン証明が要るドッグランも多いので、行く前に公式情報で確かめてください。</div>')
    if k in ("cafe", "play", "stay"):
        what = {"cafe": "お店", "play": "場所", "stay": "宿・キャンプ場"}[k]
        return (f'<div class="note warn">犬OK未確認：この{what}は、だれでも書き込める地図データ（OpenStreetMap）に「犬OK」と登録されているだけで、'
                '施設の公式情報やペット情報サイトでは確かめられていません。変わっていることもあります。'
                '出かける前に、必ず電話や公式サイトで犬を連れて行けるか確かめてください。</div>')
    return ('<div class="note">地図データでペット同伴OKと登録されている宿・キャンプ場です。泊まれる犬の大きさや数、部屋の条件は予約のときに確かめてください。</div>')


MM_CAT = [("dogrun", "ドッグラン", "🐕", "#0ca678"), ("cafe", "犬OKの店", "☕", "#ff6b3d"), ("play", "遊べる", "🌳", "#2f80ed"),
          ("stay", "泊まれる", "🏕", "#8e6cd8"), ("vet", "動物病院", "✚", "#e03131"), ("shop", "ペット用品", "🛍", "#f59f00")]


def minimap(s):
    pts = []
    for k, items in s.get("rel", {}).items():
        for p in items:
            pts.append([k, p["name"], p["lat"], p["lng"], p["km"], f'/s/{p["sid"]}/'])
    for k in ("vet", "shop"):
        for p in s.get("nearby", {}).get(k, []):
            pts.append([k, p["name"], p["lat"], p["lng"], p["km"], gq(p["name"], p["lat"], p["lng"])])
    if not pts:
        return ""
    cnt = {}
    for x in sorted(pts, key=lambda x: x[4]):
        cnt[x[0]] = cnt.get(x[0], 0) + 1
        x.append(1 if cnt[x[0]] <= 2 else 0)
    data = json.dumps({"c": [s["lat"], s["lng"], s["name"], KIND[s["kind"]][2]], "p": pts, "k": {k: [l, em, c] for k, l, em, c in MM_CAT}},
                      ensure_ascii=False).replace("</", "<\\/")
    leg = "".join(f'<button class="mm-b on" data-k="{k}" style="--c:{c}">{em} {l}</button>' for k, l, em, c in MM_CAT if any(x[0] == k for x in pts))
    return (f'<section class="blk"><h2>まわりの犬スポット地図<small>だいたいの位置関係</small></h2>'
            f'<div class="mm-leg">{leg}</div><div id="mm" class="mm"></div>'
            f'<p class="src">印をタップすると名前と距離が出ます。位置は地図データによる目安です。</p>'
            f'<script id="mmd" type="application/json">{data}</script></section>')


MM_JS = """(function(){var el=document.getElementById('mm');if(!el)return;var D=JSON.parse(document.getElementById('mmd').textContent);
function init(){var m=L.map(el,{scrollWheelZoom:false,tap:true});
L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png',{maxZoom:18,attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank">国土地理院</a>'}).addTo(m);
L.marker(D.c,{icon:L.divIcon({className:'mm-me',html:'<span>'+D.c[3]+'</span><b>'+D.c[2]+'</b>',iconSize:[34,34],iconAnchor:[17,17]}),zIndexOffset:1000}).addTo(m);
var G={},near=[D.c];
D.p.forEach(function(p){var k=D.k[p[0]];G[p[0]]=G[p[0]]||L.layerGroup().addTo(m);
var nm=p[1].length>9?p[1].slice(0,9)+'…':p[1];
var mk=L.marker([p[2],p[3]],{icon:L.divIcon({className:'mm-pin',html:'<span style="background:'+k[2]+'">'+k[1]+'</span>'+(p[6]?'<b>'+nm+'</b>':''),iconSize:[26,26],iconAnchor:[13,13]})});
var km=p[4]<1?Math.round(p[4]*1000)+'m':p[4].toFixed(1)+'km';
mk.bindPopup('<b>'+p[1]+'</b><br>'+k[0]+'・'+km+'<br><a href="'+p[5]+'">'+(p[5].charAt(0)=='/'?'詳しく見る':'Googleマップで見る')+'</a>');
mk.addTo(G[p[0]]);if(p[4]<=4)near.push([p[2],p[3]])});
if(near.length<5){D.p.slice().sort(function(a,b){return a[4]-b[4]}).slice(0,6).forEach(function(p){near.push([p[2],p[3]])})}
m.fitBounds(L.latLngBounds(near).pad(0.15),{maxZoom:16});
document.querySelectorAll('.mm-b').forEach(function(b){b.onclick=function(){var g=G[b.dataset.k];if(!g)return;
if(b.classList.toggle('on'))g.addTo(m);else m.removeLayer(g)}})}
if('IntersectionObserver' in window){var io=new IntersectionObserver(function(es){if(es[0].isIntersecting){io.disconnect();init()}},{rootMargin:'300px'});io.observe(el)}else init()})();"""


def poi_list(items, hours=True):
    lis = []
    for p in items:
        h = f'<span class="h">営業時間（地図データ・未確認）：{e(oh_ja(p["opening_hours"]))}</span>' if hours and p.get("opening_hours") else ""
        w = (p.get("website") or "").strip()
        wl = f'<a class="m" href="{e(w)}">公式サイト</a>' if w.startswith("http") else ""
        ph = f'<a class="m" href="tel:{re.sub(r"[^0-9+]", "", p["phone"])}">電話</a>' if p.get("phone") else ""
        lis.append(f'<li><span class="n">{e(p["name"])}</span><span class="d">{km_txt(p["km"])}</span>'
                   f'<a class="m" href="{gq(p["name"], p["lat"], p["lng"])}">地図</a>{wl}{ph}{h}</li>')
    return '<ul class="pois">' + "".join(lis) + "</ul>"


def spot_ld(s, ph):
    url = f'{SITE_URL}/s/{s["sid"]}/'
    typ = {"dogrun": "DogPark" if False else "Park", "cafe": "CafeOrCoffeeShop", "play": "TouristAttraction", "stay": "LodgingBusiness"}[s["kind"]]
    if s["kind"] == "stay" and s.get("stay_kind") == "rv":
        typ = "Campground"
    place = {"@context": "https://schema.org", "@type": typ, "name": s["name"], "url": url,
             "address": {"@type": "PostalAddress", "addressCountry": "JP", "addressRegion": s.get("pref", ""), "addressLocality": s.get("city", ""),
                         "streetAddress": s.get("address", "")},
             "geo": {"@type": "GeoCoordinates", "latitude": s["lat"], "longitude": s["lng"]}}
    if s["kind"] in ("cafe", "stay"):
        place["petsAllowed"] = True
    if tel_of(s):
        place["telephone"] = tel_of(s)
    if s.get("web"):
        place["sameAs"] = s["web"]
    og = ""
    if ph:
        place["image"] = [p["thumb"] for p in ph[:3]]
        og = f'<meta property="og:image" content="{e(ph[0]["thumb"])}"><meta name="twitter:card" content="summary_large_image">'
    items = [{"@type": "ListItem", "position": 1, "name": SITE_NAME, "item": f"{SITE_URL}/"}]
    pn = pref_no(s.get("pref"))
    if pn:
        items.append({"@type": "ListItem", "position": 2, "name": s["pref"], "item": f"{SITE_URL}/area/{pn:02d}/"})
        items.append({"@type": "ListItem", "position": 3, "name": f'{s["pref"]}の{KIND[s["kind"]][0]}', "item": f'{SITE_URL}/area/{pn:02d}/{KIND[s["kind"]][3]}/'})
    items.append({"@type": "ListItem", "position": len(items) + 1, "name": s["name"], "item": url})
    crumb = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}
    return og + "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False).replace("</", "<\\/")}</script>' for x in (place, crumb))


def src_line(s):
    f = e(s.get("fetched") or "")
    if s.get("src") == "michi":
        return f'<a href="{e(s.get("src_url") or "https://www.michi-no-eki.jp/")}">道の駅公式ホームページ（全国「道の駅」連絡会）</a>の掲載情報（{f}に取得）'
    if s.get("src") == "rvpark":
        return f'<a href="{e(s.get("src_url"))}">RV-Park.jp（日本RV協会）</a>の掲載情報（{f}に取得）'
    if s.get("src") == "kurumatabi":
        return f'<a href="{e(s.get("src_url"))}">くるま旅クラブ（日本RV協会）</a>の掲載情報（{f}に取得）'
    if s.get("src") == "ext":
        x = s["exts"][0]
        return f'<a href="{e(x["url"])}">{e(x["site"])}</a>の掲載情報（{e(x.get("fetched") or "")}に取得）'
    o = s["sid"]
    typ = {"n": "node", "w": "way", "r": "relation"}.get(o[0], "node")
    return f'<a href="https://www.openstreetmap.org/{typ}/{o[1:]}">© OpenStreetMap contributors</a>（地図データ。施設に確かめた情報ではありません）'


def clean_info(info):
    """紹介文に近い長い文は載せず、事実だけを短く。"""
    out = []
    for k, v in info.items():
        if k in ("住所", "郵便番号") or re.search(r"(注意点|備考|オフ会|食事内容|その他)", k):
            continue
        v = re.sub(r"\n?メニュー例[：:].*", "", str(v)).strip()
        v = re.sub(r"\n+", " ／ ", v)
        if v and len(v) <= 160:
            out.append((k, v))
    return out


def spot_page(s, photos):
    k = s["kind"]
    lab, col, emo, slug = KIND[k]
    t = s.get("t", {})
    nb = s.get("nearby", {})
    ph = photos.get(s["sid"], [])
    gal = ""
    if ph:
        figs = "".join(
            f'<figure><a href="{e(p["page"])}"><img loading="lazy" src="{e(p["thumb"])}" alt="{e(s["name"])}の写真"></a>'
            + (f'<figcaption>【画像提供：ホットペッパー グルメ】</figcaption></figure>' if p.get("via") == "hp" else
             f'<figcaption>写真：{e(p.get("author") or "不明")}／{e(p.get("license") or "")}／Wikimedia Commons</figcaption></figure>') for p in ph[:6])
        gal = f'<div class="gallery">{figs}</div>'
    where = " ".join(x for x in (s.get("pref", ""), s.get("city", "")) if x)
    tiles = []

    def tile(kk, v, sub=""):
        if v:
            tiles.append(f'<div class="tile"><div class="k">{kk}</div><div class="v">{v}{f" <small>{sub}</small>" if sub else ""}</div></div>')

    tile("種類", lab, e(s.get("kind_ja2", "")))
    dr = dog_rule(s)
    if k != "dogrun":
        tile("犬の同伴", e(dr) if dr else "要確認", "掲載元の情報" if dr else "")
    sz = [z for z in s.get("size", []) if "=" not in z]
    tile("犬の大きさ", "・".join(e(z) for z in sz) if sz else ("要確認" if k == "dogrun" else ""))
    tile("料金", e(fee_txt(t)) or ("要確認" if k == "dogrun" else ""))
    tile("屋内・屋外", e(indoor(s)))
    if t.get("_area") and k == "dogrun" and t["_area"] >= 50:
        tile("広さの目安", f'約{t["_area"]:,}㎡', "地図の形から計算")
    if t.get("lit") == "yes":
        tile("照明", "あり", "夜も使える場合あり")
    surf = {"grass": "芝生", "artificial_turf": "人工芝", "dirt": "土", "gravel": "砂利", "sand": "砂", "ground": "土", "woodchips": "ウッドチップ",
            "wood": "ウッドチップ"}.get(t.get("surface", ""), t.get("surface", ""))
    tile("地面", e(surf))
    if t.get("opening_hours"):
        tile("営業時間", e(oh_ja(t["opening_hours"]))[:40], "地図データ")
    if s.get("in_michi"):
        tile("場所", "道の駅", e(s["in_michi"]["name"])[:20])
    if s.get("in_sapa"):
        tile("場所", "高速SA・PA", e(s["in_sapa"])[:20])
    v = nb.get("vet")
    if v:
        tile("近くの動物病院", km_txt(v[0]["km"]), e(v[0]["name"])[:18])

    lat, lng = s["lat"], s["lng"]
    tel = tel_of(s)
    btns = (f'<div class="btns"><a class="btn pri" href="{gdir(lat, lng)}">ここへのルート</a>'
            f'<a class="btn" href="{gq(s["name"] if not s.get("noname") else (s.get("address") or s["name"]), lat, lng)}">Googleマップで見る（口コミ・写真）</a>'
            + (f'<a class="btn" href="{e(s["web"])}">公式サイト</a>' if s.get("web") else
               f'<a class="btn" href="https://www.google.com/search?q={urllib.parse.quote(s["name"] + " " + s.get("city", "") + " 犬")}">ネットで調べる</a>')
            + (f'<a class="btn" href="tel:{re.sub(r"[^0-9+]", "", tel)}">電話する</a>' if tel else "") + "</div>")

    rows = []

    def row(kk, vv):
        if vv:
            rows.append(f"<tr><th>{kk}</th><td>{vv}</td></tr>")

    row("住所", e(s.get("address", "")) + ('<br><span class="src">地図上の位置から割り出したおおよその住所</span>' if s.get("addr_approx") else ""))
    row("電話", e(tel))
    row("営業時間", e(oh_ja(t.get("opening_hours", "")) or t.get("opening_hours_text", "")))
    row("料金", e(fee_txt(t)))
    row("犬の同伴", e(dr))
    if s.get("parts"):
        row("エリア", "、".join(e(x) for x in s["parts"][:6]))
    row("説明", e(t.get("description:ja") or t.get("description") or ""))
    row("運営", e(t.get("operator", "")))
    row("料理", e(t.get("cuisine", "").replace(";", "・")) if k == "cafe" else "")
    row("駐車場", "あり" if t.get("parking") in ("yes", "surface") else "")
    row("トイレ", "あり" if t.get("toilets") == "yes" else "")
    row("水飲み場", "あり" if t.get("drinking_water") == "yes" else "")
    row("車いす", {"yes": "使いやすい", "limited": "一部"}.get(t.get("wheelchair", ""), ""))
    if s.get("rv"):
        rv = s["rv"]
        row("ペット", e(rv.get("pet", "")))
        row("ドッグラン", e(rv.get("dogrun", "")))
        row("料金", e(rv.get("price", "")).replace("\n", "<br>"))
        row("受付", e(rv.get("checkin", "")))
        row("営業期間", e(rv.get("season", "")))
        row("利用条件", e(rv.get("cond", "")))
        row("予約", e(rv.get("reserve", "")))
        row("電源", e(rv.get("power", "")))
        row("お風呂", "施設内にあり" if rv.get("bath_in") else ("近くにあり" if rv.get("bath_near") else ""))
        if rv.get("book"):
            row("空き・予約", f'<a href="{e(rv["book"])}">RV-Park.jp（日本RV協会の予約サイト）で見る</a>')
    if s.get("in_michi"):
        row("道の駅", f'{e(s["in_michi"]["name"])}（<a href="https://michi-camp.pages.dev/s/{e(s["in_michi"]["sid"])}/">道の駅の詳しい情報</a>）')
    if s.get("web"):
        row("公式サイト", f'<a href="{e(s["web"])}">{e(s["web"][:80])}</a>')
    info = (f'<section class="blk"><h2>基本情報</h2><table class="info">{"".join(rows)}</table>'
            f'<p class="src">出典：{src_line(s)}。変わることがあるので、行く前に確かめてください。</p></section>')

    secs = []
    for x in s.get("exts", []):
        trs = "".join(f"<tr><th>{e(k)}</th><td>{e(v) if not str(v).startswith('http') else f'<a href={chr(34)}{e(v)}{chr(34)}>{e(v[:60])}</a>'}</td></tr>"
                      for k, v in clean_info(x.get("info", {})))
        if trs:
            secs.append(f'<section class="blk"><h2>犬連れの条件・利用情報<small>{e(x["site"])}の掲載情報</small></h2><table class="info">{trs}</table>'
                        f'<p class="src">出典：<a href="{e(x["url"])}">{e(x["site"])}</a>（{e(x.get("fetched") or "")}に取得）。紹介記事は掲載元で読めます。</p>'
                        + (f'<p class="src">{HP_CREDIT} ホットペッパーグルメの情報は毎日取り直しています。</p>' if x["site"] == "ホットペッパーグルメ" else "") + '</section>')
    mm = minimap(s)
    if mm:
        secs.append(mm)
    rel = s.get("rel", {})
    for kk in ("cafe", "dogrun", "play", "stay"):
        if kk == k and not rel.get(kk):
            continue
        items = rel.get(kk)
        if not items:
            continue
        lis = "".join(f'<li><a class="n" href="/s/{x["sid"]}/">{e(x["name"])}</a><span class="d">{km_txt(x["km"])}</span></li>' for x in items)
        lim = {"dogrun": 15, "cafe": 10, "play": 10, "stay": 25}[kk]
        secs.append(f'<section class="blk"><h2>近くの{KIND[kk][0]}<small>{lim}km以内・近い順</small></h2><ul class="pois">{lis}</ul></section>')
    if nb.get("vet"):
        secs.append(f'<section class="blk"><h2>近くの動物病院<small>もしものときに</small></h2>{poi_list(nb["vet"])}'
                    '<p class="src">診療時間は地図データの登録内容です。急ぐときは電話で確かめてから向かってください。</p></section>')
    if nb.get("shop"):
        secs.append(f'<section class="blk"><h2>近くのペットショップ・トリミング</h2>{poi_list(nb["shop"])}</section>')
    if nb.get("beach"):
        secs.append(f'<section class="blk"><h2>近くの海岸・浜</h2>{poi_list(nb["beach"], False)}'
                    '<p class="src">浜の犬のルールは場所と季節で違います（海水浴シーズンは犬NGの浜も多い）。現地の看板に従ってください。</p></section>')
    aff = aff_section(s)
    if aff:
        secs.append(aff)
    secs.append(f'<section class="blk"><h2>地図</h2><iframe class="gmap" loading="lazy" referrerpolicy="no-referrer-when-downgrade" '
                f'src="https://maps.google.com/maps?q={lat},{lng}&z=16&output=embed" title="{e(s["name"])}の地図"></iframe></section>')

    pn = pref_no(s.get("pref"))
    crumb = (f'<div class="crumb"><a href="/">トップ</a> › <a href="/area/{pn:02d}/">{e(s.get("pref", ""))}</a> › '
             f'<a href="/area/{pn:02d}/{slug}/">{lab}</a> › {e(s["name"])}</div>') if pn else ""
    body = (f'{crumb}<div class="sp-head"><span class="kb" style="background:{col}">{emo} {lab}</span>'
            f'<h1>{e(s["name"])}</h1><div class="where">{e(where)}</div></div>{gal}{stance(s)}'
            f'<p class="disc">掲載情報は取得した時点のもので、古い場合があります。犬を連れて行けるか、営業日・料金・ルールは、出かける前に必ず施設に確かめてください。</p>'
            f'<div class="tiles">{"".join(tiles)}</div>{btns}{info}{"".join(secs)}')
    bits = [x[1] for x in badges(s) if x[0] != "w"][:4]
    desc = f'{s["name"]}（{where}）の{lab}情報。' + ("、".join(bits) + "。" if bits else "") + "近くのドッグラン、犬OKの店、動物病院まで。"
    head = spot_ld(s, ph)
    if mm:
        body += f'<script src="/leaflet/leaflet.js"></script><script>{MM_JS}</script>'
        head += '<link rel="stylesheet" href="/leaflet/leaflet.css">'
    title = f'{s["name"]}（{s.get("city") or s.get("pref", "")}）' if s.get("city") or s.get("pref") else s["name"]
    return page(title, body, desc, f'/s/{s["sid"]}/', head)


JS_INDEX = r"""
const AREAS=__AREAS__,PREFS=__PREFS__,KIND=__KIND__;
let DATA=[],shown=60,me=null;const st={q:'',area:'',pref:0,kind:'',f:new Set()};
const $=s=>document.querySelector(s);
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function dist(d){if(!me)return 0;const p=Math.PI/180,x=(d.lo-me[1])*p*Math.cos((d.la+me[0])/2*p),y=(d.la-me[0])*p;return 6371*Math.hypot(x,y)}
function match(d){
 if(st.pref&&d.p!==st.pref)return false;
 if(st.area&&!AREAS[st.area].includes(d.p))return false;
 if(st.kind&&d.k!==st.kind)return false;
 for(const f of st.f){if(!d.f.includes(f))return false}
 if(st.q){const q=st.q.toLowerCase();if(!(d.n+' '+(PREFS[d.p-1]||'')+' '+d.c+' '+KIND[d.k][0]+' '+d.ic.join(' ')).toLowerCase().includes(q))return false}
 return true}
function card(d){const K=KIND[d.k],km=me?dist(d):null;
 return `<a class="card" style="--c:${K[1]}" href="/s/${d.i}/"><div class="ph" style="${d.ph?`background-image:url('${esc(d.ph)}')`:''}">${d.ph?'':K[2]}</div><div><div class="nm"><span class="kb" style="background:${K[1]}">${K[0]}</span>${esc(d.n)}</div><div class="sub">${esc(PREFS[d.p-1]||'')} ${esc(d.c)}${km!==null?`　ここから${km<1?Math.round(km*1000)+'m':km.toFixed(1)+'km'}`:''}</div><div class="ic">${d.ic.map(x=>`<span class="${/未確認/.test(x)?'w':/OK|無料|犬|広い|エリア/.test(x)?'g':/室内|テラス|屋外|車中泊/.test(x)?'o':''}">${esc(x)}</span>`).join('')}</div></div></a>`}
function render(){const r=DATA.filter(match);
 const KO=Object.keys(KIND);if(me)r.sort((a,b)=>dist(a)-dist(b));else r.sort((a,b)=>KO.indexOf(a.k)-KO.indexOf(b.k)||b.sc-a.sc||(b.ph?1:0)-(a.ph?1:0));
 $('#count').innerHTML=`<b>${r.length.toLocaleString()}</b> 件${me?'（近い順）':''}`;
 $('#list').innerHTML=r.slice(0,shown).map(card).join('');
 $('#more').style.display=r.length>shown?'block':'none';
 $('#prefs').innerHTML=st.area?AREAS[st.area].map(p=>`<button class="chip ${st.pref===p?'on':''}" data-p="${p}">${PREFS[p-1]}</button>`).join(''):'';
 document.querySelectorAll('[data-a]').forEach(b=>b.classList.toggle('on',b.dataset.a===st.area));
 document.querySelectorAll('[data-k]').forEach(b=>b.classList.toggle('on',b.dataset.k===st.kind));
 document.querySelectorAll('[data-f]').forEach(b=>b.classList.toggle('on',st.f.has(b.dataset.f)));
 $('#near').classList.toggle('on',!!me)}
document.addEventListener('click',ev=>{const b=ev.target.closest('button');if(!b)return;
 if(b.dataset.a!==undefined){st.area=st.area===b.dataset.a?'':b.dataset.a;st.pref=0}
 else if(b.dataset.p){const p=+b.dataset.p;st.pref=st.pref===p?0:p}
 else if(b.dataset.k!==undefined){st.kind=st.kind===b.dataset.k?'':b.dataset.k}
 else if(b.dataset.f){st.f.has(b.dataset.f)?st.f.delete(b.dataset.f):st.f.add(b.dataset.f)}
 else if(b.id==='near'){if(me){me=null}else{b.textContent='現在地を確認中…';navigator.geolocation.getCurrentPosition(p=>{me=[p.coords.latitude,p.coords.longitude];st.area='';st.pref=0;b.textContent='📍 近い順';render()},()=>{b.textContent='📍 近い順';alert('現在地を取得できませんでした')});return}}
 else if(b.id==='more'){shown+=60}else return;
 if(b.id!=='more')shown=60;render()});
$('#q').addEventListener('input',ev=>{st.q=ev.target.value.trim();shown=60;render()});
const u=new URLSearchParams(location.search);if(u.get('k'))st.kind=u.get('k');
fetch('/index.json').then(r=>r.json()).then(d=>{DATA=d;render()});
"""

JS_MAP = r"""
const KIND=__KIND__,PREFS=__PREFS__;
const map=L.map('map',{preferCanvas:true}).setView([35.6,138.6],7);
L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png',{maxZoom:18,attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank">国土地理院</a>'}).addTo(map);
const layers={};const on=new Set(Object.keys(KIND));
fetch('/index.json').then(r=>r.json()).then(D=>{
 for(const k in KIND)layers[k]=L.layerGroup().addTo(map);
 D.forEach(d=>{const c=KIND[d.k][1];
  L.circleMarker([d.la,d.lo],{radius:d.k==='stay'?4:6,color:'#fff',weight:1,fillColor:c,fillOpacity:.9})
   .bindPopup(`<b>${d.n}</b><br>${KIND[d.k][0]}　${PREFS[d.p-1]||''} ${d.c}<br>${d.ic.join('・')}<br><a href="/s/${d.i}/">詳しく見る</a>`).addTo(layers[d.k])});
});
document.querySelectorAll('[data-k]').forEach(b=>b.addEventListener('click',()=>{const k=b.dataset.k;
 if(on.has(k)){on.delete(k);map.removeLayer(layers[k]);b.classList.remove('on')}else{on.add(k);map.addLayer(layers[k]);b.classList.add('on')}}));
document.getElementById('loc').addEventListener('click',()=>map.locate({setView:true,maxZoom:12}));
"""


def card_html(s, photos):
    lab, col, emo, _ = KIND[s["kind"]]
    ph = photos.get(s["sid"], [])
    st = f'background-image:url({e(ph[0]["thumb"])})' if ph else ""
    ic = "".join(f'<span class="{c}">{e(t)}</span>' for c, t in badges(s)[:4])
    return (f'<a class="card" style="--c:{col}" href="/s/{s["sid"]}/"><div class="ph" style="{st}">{"" if ph else emo}</div>'
            f'<div><div class="nm">{e(s["name"])}</div><div class="sub">{e(s.get("city", ""))}</div><div class="ic">{ic}</div></div></a>')


def feed(spots, photos):
    from email.utils import formatdate
    xs = sorted([s for s in spots if not s.get("noname")], key=lambda s: (-(1 if photos.get(s["sid"]) else 0), -s.get("score", 0)))[:100]
    items = []
    for s in xs:
        u = f'{SITE_URL}/s/{s["sid"]}/'
        lab = KIND[s["kind"]][0]
        where = " ".join(x for x in (s.get("pref", ""), s.get("city", "")) if x)
        desc = f'{s["name"]}（{where}）の{lab}情報。' + "、".join(x[1] for x in badges(s) if x[0] != "w")
        img = ""
        ph = photos.get(s["sid"])
        if ph:
            img = f'<enclosure url="{e(ph[0]["thumb"])}" type="image/jpeg" length="0"/><media:content url="{e(ph[0]["thumb"])}" medium="image"/>'
        items.append(f'<item><title>{e(s["name"])}｜{e(s.get("pref", ""))}の{lab}</title><link>{u}</link><guid isPermaLink="true">{u}</guid>'
                     f'<pubDate>{formatdate()}</pubDate><description>{e(desc)}</description>{img}</item>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>'
            f'<title>{SITE_NAME}</title><link>{SITE_URL}/</link><description>{e(TAGLINE)}</description><language>ja</language>'
            + "".join(items) + "</channel></rss>\n")


CITY_RE = re.compile(r"^(東京都|北海道|(?:京都|大阪)府|.{2,3}県)\s*((?:.{1,6}?郡)?.{1,6}?[市町村](?:.{1,4}?区)?|.{1,4}?区)")
HP_CREDIT = ('<a href="http://webservice.recruit.co.jp/"><img src="http://webservice.recruit.co.jp/banner/hotpepper-s.gif" alt="ホットペッパーグルメ Webサービス" '
             'width="135" height="17" border="0" title="ホットペッパーグルメ Webサービス"></a>')


def add_hotpepper(spots, photos):
    """ビルドのたびに取り直したホットペッパーの「ペット可」の店を足す（保存しない）。"""
    try:
        hp = json.load(open(DATA / "hotpepper.json", encoding="utf-8"))
    except FileNotFoundError:
        return 0
    import datetime as dt
    today = dt.date.today().isoformat()
    grid = defaultdict(list)
    for s in spots:
        grid[(round(s["lat"], 2), round(s["lng"], 2))].append(s)
    norm = lambda n: re.sub(r"[\s　・\-（）()&＆]", "", (n or "").lower())
    n = 0
    for h in hp:
        if not h.get("lat"):
            continue
        pet = h.get("pet", "")
        if not pet or ("不可" in pet and "一部" not in pet):
            continue
        ph = h.get("photo") or ""
        hp_ph = [{"thumb": ph, "page": h["url"], "via": "hp"}] if ph.startswith("http") and "noimage" not in ph else []
        dup = None
        for o in grid.get((round(h["lat"], 2), round(h["lng"], 2)), []):
            a, b = norm(o["name"]), norm(h["name"])
            if a and b and (a in b or b in a):
                dup = o
                break
        info = {"ジャンル": h.get("genre", ""), "ペット": h.get("pet", ""), "営業時間": h.get("open", ""), "定休日": h.get("close", ""),
                "予算": h.get("budget", ""), "駐車場": h.get("parking", ""), "禁煙席": h.get("non_smoking", ""), "カード": h.get("card", ""),
                "最寄り駅": h.get("station", "")}
        ext = {"site": "ホットペッパーグルメ", "url": h["url"], "fetched": today, "info": {k: v for k, v in info.items() if v}}
        if dup:
            dup.setdefault("exts", []).append(ext)
            if hp_ph and not photos.get(dup["sid"]):
                photos[dup["sid"]] = hp_ph
            continue
        if hp_ph:
            photos["hp-" + h["id"]] = hp_ph
        m = CITY_RE.match(h.get("address", "").replace(" ", ""))
        spots.append({"sid": "hp-" + h["id"], "kind": "cafe", "name": h["name"], "lat": h["lat"], "lng": h["lng"], "t": {}, "web": "",
                      "address": h.get("address", ""), "pref": m.group(1) if m else "", "city": re.sub(r"^.{1,6}?郡", "", m.group(2)) if m else "",
                      "src": "ext", "exts": [ext], "size": [], "nearby": {}, "rel": {}, "score": 1.5, "hp": True})
        n += 1
    return n


def main():
    import os
    if os.environ.get("HOTPEPPER_KEY"):
        sys.path.insert(0, str(Path(__file__).parent))
        try:
            import hotpepper
            hotpepper.main()
        except Exception as ex:
            print("hotpepper 取得失敗", ex)
    spots = json.load(open(DATA / "spots.json", encoding="utf-8"))
    try:
        photos = json.load(open(DATA / "photos.json", encoding="utf-8"))
    except FileNotFoundError:
        photos = {}
    print("hotpepper added", add_hotpepper(spots, photos))
    try:
        AFF.update(json.load(open(DATA / "affiliates.json", encoding="utf-8")))
    except FileNotFoundError:
        pass
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    (OUT / "style.css").write_text(CSS, encoding="utf-8")
    shutil.copytree(ROOT / "site" / "static", OUT, dirs_exist_ok=True)
    idx = [index_row(s, photos) for s in spots]
    (OUT / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for s in spots:
        d = OUT / "s" / s["sid"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(spot_page(s, photos), encoding="utf-8")

    cnt = Counter(s["kind"] for s in spots)
    areas_js = {a: [pref_no(p) for p in ps] for a, ps in AREAS}
    kind_js = {k: list(v) for k, v in KIND.items()}
    js = (JS_INDEX.replace("__AREAS__", json.dumps(areas_js, ensure_ascii=False)).replace("__PREFS__", json.dumps(PREFS, ensure_ascii=False))
          .replace("__KIND__", json.dumps(kind_js, ensure_ascii=False)))
    area_chips = "".join(f'<button class="chip" data-a="{a}">{a}</button>' for a, _ in AREAS)
    kind_chips = "".join(f'<button class="chip" data-k="{k}">{v[2]} {v[0]}</button>' for k, v in KIND.items())
    f_chips = "".join(f'<button class="chip" data-f="{f}">{t}</button>' for f, t in (
        ("L", "大型犬OKの表示あり"), ("S", "小型犬エリアあり"), ("i", "室内"), ("0", "無料"), ("m", "道の駅・SA・PA"), ("n", "夜間照明"),
        ("w", "公式サイトあり"), ("h", "営業時間あり"), ("v", "動物病院3km以内"), ("c", "車中泊OK")))
    stats = "".join(f'<a href="/?k={k}" style="--c:{v[1]}"><b>{cnt[k]:,}</b>{v[0]}</a>' for k, v in KIND.items())
    body = f"""<div class="hero"><h1>今日は、どこで走らせる？<br>犬と行ける場所を、全国から。</h1>
<p>犬連れで入れるカフェやお店、ドッグラン、リードをつけて歩ける公園や浜、犬と泊まれる宿やRVパーク。地図データと公式情報から集めて、近くの動物病院まで並べています。</p>
<div class="stats">{stats}</div></div>
<div class="search"><input id="q" type="search" placeholder="地名・施設名で探す（例：那須、湘南、ドッグカフェ）" autocomplete="off"></div>
<div class="panel"><div class="chips"><button class="chip" id="near">📍 近い順</button></div>
<div class="lab">地域</div><div class="chips">{area_chips}</div><div class="chips" id="prefs"></div>
<div class="lab">種類</div><div class="chips">{kind_chips}</div><div class="lab">条件</div><div class="chips">{f_chips}</div></div>
<div class="count" id="count"></div><div class="list" id="list"></div><button class="more" id="more">もっと見る</button>
<h2 class="sec">犬とのおでかけ、出る前に</h2><div class="tips">
<div><b>ドッグランは登録制が多い</b>狂犬病予防注射と混合ワクチンの証明書を求めるところがほとんど。スマホに写真を入れておくと受付が早い。</div>
<div><b>カフェは「店内」か「テラス」か</b>犬OKでもテラス席だけの店は多い。大型犬は不可の店もある。電話一本で当日の空振りがなくなる。</div>
<div><b>夏の浜と芝生は熱い</b>真夏の昼のアスファルトは60度近くになる。朝と夕方に行く。</div>
<div><b>もしもの動物病院</b>各スポットのページに、近くの動物病院を載せています。旅先では先に場所だけ見ておく。</div></div>
<script>{js}</script>"""
    (OUT / "index.html").write_text(page(SITE_NAME, body, "全国のドッグラン、犬連れOKのカフェ・店、犬と歩ける公園や浜、犬と泊まれる宿・RVパークを地図と条件でさがせるサイト。近くの動物病院つき。", "/"), encoding="utf-8")

    mjs = JS_MAP.replace("__KIND__", json.dumps(kind_js, ensure_ascii=False)).replace("__PREFS__", json.dumps(PREFS, ensure_ascii=False))
    legend = "".join(f'<button class="chip on" data-k="{k}"><i style="display:inline-block;width:9px;height:9px;border-radius:50%;background:{v[1]};margin-right:4px"></i>{v[0]}</button>'
                     for k, v in KIND.items())
    mbody = (f'<h1 style="font-size:22px;margin:14px 0 4px">地図でさがす</h1><div class="chips">{legend}<button class="chip" id="loc">📍 現在地</button></div>'
             f'<div id="map"></div><script src="/leaflet/leaflet.js"></script><script>{mjs}</script>')
    (OUT / "map").mkdir()
    (OUT / "map" / "index.html").write_text(page("地図", mbody, "全国のドッグラン・犬OKカフェ・犬と泊まれる場所の地図", "/map/", '<link rel="stylesheet" href="/leaflet/leaflet.css">'), encoding="utf-8")

    by_pref = defaultdict(list)
    for s in spots:
        by_pref[s.get("pref")].append(s)
    blocks = []
    for a, ps in AREAS:
        links = "".join(f'<a href="/area/{pref_no(p):02d}/">{p}（{len(by_pref[p])}）</a>' for p in ps)
        blocks.append(f'<div class="area"><h3>{a}</h3>{links}</div>')
    (OUT / "area").mkdir()
    (OUT / "area" / "index.html").write_text(page("地域別", f'<h1 style="font-size:24px;margin:16px 0 0">地域別</h1><div class="area-grid">{"".join(blocks)}</div>',
                                                  "都道府県別のドッグラン・犬OKカフェ・犬と泊まれる場所", "/area/"), encoding="utf-8")
    urls = ["/", "/map/", "/area/", "/about/"]
    for p in PREFS:
        pn = pref_no(p)
        ss = sorted(by_pref.get(p, []), key=lambda s: -s.get("score", 0))
        secs = []
        kl = []
        for k, (lab, col, emo, slug) in KIND.items():
            xs = [s for s in ss if s["kind"] == k]
            if not xs:
                continue
            kl.append(f'<a class="chip" href="/area/{pn:02d}/{slug}/">{emo} {lab}（{len(xs)}）</a>')
            secs.append(f'<h2 class="sec">{lab}（{len(xs)}）</h2><div class="list">{"".join(card_html(s, photos) for s in xs[:24])}</div>'
                        + (f'<p><a href="/area/{pn:02d}/{slug}/">{p}の{lab}をすべて見る（{len(xs)}件）</a></p>' if len(xs) > 24 else ""))
            d = OUT / "area" / f"{pn:02d}" / slug
            d.mkdir(parents=True)
            cities = Counter(s.get("city") for s in xs if s.get("city"))
            ctxt = "、".join(c for c, _ in cities.most_common(6))
            d.joinpath("index.html").write_text(page(
                f"{p}の{lab}（{len(xs)}件）",
                f'<div class="crumb"><a href="/">トップ</a> › <a href="/area/{pn:02d}/">{p}</a> › {lab}</div><h1 style="font-size:24px;margin:8px 0">{p}の{lab} {len(xs)}件</h1>'
                f'<p class="src">{e(ctxt)}など。写真、営業時間、犬の大きさ、近くの動物病院まで各ページに。</p><div class="list">{"".join(card_html(s, photos) for s in xs)}</div>',
                f"{p}の{lab}{len(xs)}件。{ctxt}など。料金・犬の大きさ・営業時間・近くの動物病院つき。", f"/area/{pn:02d}/{slug}/"), encoding="utf-8")
            urls.append(f"/area/{pn:02d}/{slug}/")
        d = OUT / "area" / f"{pn:02d}"
        d.mkdir(exist_ok=True)
        d.joinpath("index.html").write_text(page(
            f"{p}の犬とおでかけスポット", f'<div class="crumb"><a href="/">トップ</a> › <a href="/area/">地域別</a> › {p}</div><h1 style="font-size:24px;margin:8px 0">{p}の犬とおでかけスポット</h1>'
            f'<div class="chips">{"".join(kl)}</div>{"".join(secs)}',
            f"{p}のドッグラン、犬OKカフェ、犬と歩ける公園、犬と泊まれる宿。", f"/area/{pn:02d}/"), encoding="utf-8")
        urls.append(f"/area/{pn:02d}/")

    about = """<h1 style="font-size:24px;margin:16px 0 4px">このサイトについて</h1>
<section class="blk"><h2>載せている場所</h2><p>ドッグラン、犬連れOKのカフェ・レストラン、ドッグカフェ、犬の散歩や同伴ができる公園・浜・施設、ペット同伴で泊まれる宿・キャンプ場・RVパークです。犬を連れて行けるかどうかは、地図データの登録や掲載元の情報によるもので、このサイトが施設に確かめたものではありません。出かける前に必ず施設に確かめてください。</p></section>
<section class="blk"><h2>情報の出どころ</h2><ul>
<li>ドッグラン・カフェ・公園・宿・動物病院など：<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>（ODbL）。営業時間や犬の可否はボランティアが登録した内容です。</li>
<li>道の駅のドッグラン：<a href="https://www.michi-no-eki.jp/">道の駅公式ホームページ</a>（全国「道の駅」連絡会）の設備情報。</li>
<li>犬と泊まれるRVパーク・くるま旅パーク：<a href="https://www.kurumatabi.com/">くるま旅クラブ</a>と<a href="https://rv-park.jp/">RV-Park.jp</a>（どちらも日本RV協会）の掲載内容から、ペット可否・料金などの事実情報を取り出しています。</li>
<li>住所：国土地理院の逆ジオコーダで、地図上の位置から割り出したおおよその住所を補っています。</li>
<li>犬連れOKの店・宿・施設の一部：<a href="https://www.honda.co.jp/dog/travel/">Honda Dog おでかけ情報</a>（本田技研工業）と<a href="https://www.walkerplus.com/spot_list/ss1007/">ウォーカープラス</a>（KADOKAWA）の掲載内容から、名前・住所・電話・営業時間・犬の条件などの事実情報だけを取り出しています。紹介文や写真は載せていません。くわしい記事は各ページのリンク先で読めます。</li>
<li>ペット可の飲食店の一部：<a href="http://webservice.recruit.co.jp/">ホットペッパーグルメ Webサービス</a>（リクルート）から毎日取得しています。</li>
<li>写真：Wikimedia Commons。撮影者とライセンスを写真ごとに表示し、非営利限定のものは使っていません。お店のサイトやGoogleマップの写真は載せていません。</li>
<li>地図：国土地理院の地理院タイル、Googleマップ。</li></ul></section>
<section class="blk"><h2>広告について</h2><p>このサイトには、ペット用品、ペットと泊まれる宿の予約などの広告（アフィリエイトリンク）が入ることがあります。広告の枠には「PR」と表示しています。リンク先での申し込みや購入により、運営者が紹介料を受け取ることがあります。スポットの掲載や内容は、広告とは関係なく決めています。</p></section>
<section class="blk"><h2>運営</h2><p>未来エージェンシー株式会社</p><p>営業時間・料金・ルールは変わります。間違いや閉店、新しい場所を見つけたら教えてください。</p></section>"""
    (OUT / "about").mkdir()
    (OUT / "about" / "index.html").write_text(page("このサイトについて", about, "", "/about/"), encoding="utf-8")

    (OUT / "feed.xml").write_text(feed(spots, photos), encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n" if PUBLIC else "User-agent: *\nDisallow: /\n", encoding="utf-8")
    urls += [f'/s/{s["sid"]}/' for s in spots]
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                     + "".join(f"<url><loc>{SITE_URL}{u}</loc></url>" for u in urls) + "</urlset>", encoding="utf-8")
    print("built", len(spots), "spots", len(urls), "urls")


if __name__ == "__main__":
    main()
