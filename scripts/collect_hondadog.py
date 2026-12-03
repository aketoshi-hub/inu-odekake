"""Honda Dog（Honda公式）の「おでかけ情報」から、犬連れで行ける施設の事実情報を集める（GitHub Actions 上で動かす）。

取るのは 名前・住所・電話・種類と、各ページの「基本情報」表の事実（営業時間、定休日、入店できる犬種、
犬が入れるエリア、料金など）だけ。紹介文・写真は取らない。robots.txt で禁止されていない範囲を、3秒おきに読む。
位置は国土地理院の住所検索で住所から求める。

出力: data/hondadog.json
"""
from __future__ import annotations
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from net import get, load, dump  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "hondadog.json"
BASE = "https://www.honda.co.jp"
SKIP_TH = ("クレジットカード", "食事内容", "アクセス方法")


def strip(s):
    s = re.sub(r"<br[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n\s*\n+", "\n", s)).strip()


def geocode(addr):
    q = re.sub(r"\s.*$", "", addr.replace("　", " ").strip())
    j = json.loads(get("https://msearch.gsi.go.jp/address-search/AddressSearch?q=" + urllib.parse.quote(q), delay=0.5))
    if not j:
        return None
    lng, lat = j[0]["geometry"]["coordinates"]
    return round(lat, 6), round(lng, 6), j[0]["properties"].get("title", "")


def main():
    old = {x["url"]: x for x in load(OUT, [])}
    items = json.loads(get(BASE + "/dog/travel/json/facility.json", delay=3))["items"]
    print("items", len(items), flush=True)
    out = []
    t0 = time.time()
    today = dt.date.today().isoformat()
    for n, it in enumerate(items):
        url = BASE + it["詳細リンク"]
        rec = old.get(url)
        if rec and rec.get("fetched") and time.time() - t0 < 200 * 60:
            out.append(rec)
            continue
        rec = {"url": url, "cat": it.get("カテゴリー"), "pref_id": it.get("都道府県ID"), "name": strip(it.get("タイトル", "")),
               "address": strip(it.get("住所", "")), "tel": strip(it.get("電話番号", ""))}
        if time.time() - t0 > 200 * 60:
            out.append(rec)
            continue
        try:
            h = get(url, delay=3).decode("utf-8", "replace")
            info = {}
            for th, td in re.findall(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", h, re.S):
                k = strip(th)
                if not k or k.startswith(SKIP_TH):
                    continue
                v = strip(td)
                if k == "ホームページ":
                    m = re.search(r'href="(https?://[^"]+)"', td)
                    v = m.group(1) if m else v
                if v and len(v) <= 300:
                    info[k] = v
            rec["info"] = info
            rec["fetched"] = today
        except Exception as ex:
            print("ERR", url, ex, flush=True)
        try:
            if rec.get("address") and "lat" not in rec:
                g = geocode(rec["address"])
                if g:
                    rec["lat"], rec["lng"], rec["geo_hit"] = g
        except Exception as ex:
            print("GEO ERR", rec["address"], ex, flush=True)
        out.append(rec)
        if n % 50 == 0:
            dump(OUT, out + [x for u, x in old.items() if u not in {o["url"] for o in out}])
            print(n, rec["name"], flush=True)
    dump(OUT, out)
    print("done", len(out), sum(1 for x in out if x.get("info")), sum(1 for x in out if x.get("lat")))


if __name__ == "__main__":
    main()
