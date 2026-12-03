"""ウォーカープラスの「ペット同伴可」スポット一覧から、事実情報を集める（GitHub Actions 上で動かす）。

取るのは 名前・住所・電話・営業時間・定休日・カテゴリ・ペット同伴の有無・公式サイトのURL だけ。
紹介文・写真は取らない。robots.txt（ClaudeBot は Crawl-delay 3）に合わせて3秒おきに読む。途中で止まっても続きから。
位置は国土地理院の住所検索で住所から求める。

出力: data/walker.json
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
OUT = ROOT / "data" / "walker.json"
LIST = ROOT / "data" / "walker_list.json"
BASE = "https://www.walkerplus.com"
KEEP = ("住所", "営業期間", "営業時間", "定休日", "料金", "電話番号（メイン）", "カテゴリ・タグ", "ペットの同伴", "駐車場", "予約", "公式サイト")


def strip(s):
    s = re.sub(r"<br[^>]*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def geocode(addr):
    q = re.sub(r"\[地図\]", "", addr).strip().split(" ")[0]
    j = json.loads(get("https://msearch.gsi.go.jp/address-search/AddressSearch?q=" + urllib.parse.quote(q), delay=0.5))
    if not j:
        return None
    lng, lat = j[0]["geometry"]["coordinates"]
    return round(lat, 6), round(lng, 6)


def main():
    t0 = time.time()
    lst = load(LIST, {})
    if not lst.get("done"):
        urls = lst.get("urls", [])
        page = lst.get("page", 1)
        while time.time() - t0 < 60 * 60:
            u = BASE + ("/spot_list/ss1007/" if page == 1 else f"/spot_list/ss1007/{page}.html")
            try:
                h = get(u, delay=3, ua="ClaudeBot-compatible inu-odekake/0.1 (+https://inu-odekake.pages.dev)").decode("utf-8", "replace")
            except Exception as ex:
                print("list end", page, ex, flush=True)
                lst["done"] = True
                break
            got = re.findall(r'href="(/spot/ar\d+s\d+/)"', h)
            new = [g for g in dict.fromkeys(got) if g not in urls]
            if not got:
                lst["done"] = True
                break
            urls += new
            page += 1
            lst.update(urls=urls, page=page)
            if page % 20 == 0:
                dump(LIST, lst)
                print("page", page, len(urls), flush=True)
        dump(LIST, lst)
    data = {x["url"]: x for x in load(OUT, [])}
    today = dt.date.today().isoformat()
    for n, path in enumerate(lst.get("urls", [])):
        url = BASE + path
        if url in data and data[url].get("fetched"):
            continue
        if time.time() - t0 > 320 * 60:
            break
        try:
            h = get(url + "data.html", delay=3, ua="ClaudeBot-compatible inu-odekake/0.1 (+https://inu-odekake.pages.dev)").decode("utf-8", "replace")
            m = re.search(r"<title>(.*?)\((.*?)\)の詳細データ", h)
            rec = {"url": url, "name": html.unescape(m.group(1)).strip() if m else "", "fetched": today, "info": {}}
            for dt_, dd in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", h, re.S):
                k = strip(dt_)
                if k not in KEEP:
                    continue
                if k == "公式サイト":
                    w = re.search(r'href="(https?://(?!www\.walkerplus)[^"]+)"', dd)
                    if w:
                        rec["info"][k] = w.group(1)
                    continue
                rec["info"][k] = strip(dd).replace("[地図]", "").strip()[:200]
            a = rec["info"].get("住所")
            if a:
                g = geocode(a)
                if g:
                    rec["lat"], rec["lng"] = g
            data[url] = rec
        except Exception as ex:
            print("ERR", url, ex, flush=True)
        if n % 50 == 0:
            dump(OUT, list(data.values()))
            print(n, flush=True)
    dump(OUT, list(data.values()))
    print("done", len(data))


if __name__ == "__main__":
    main()
