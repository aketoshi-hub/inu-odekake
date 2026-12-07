"""ホットペッパーグルメ Webサービス（リクルート公式API）から「ペット可」の飲食店を取る。

Cloudflare Pages のビルドで毎回動かす（環境変数 HOTPEPPER_KEY）。規約で情報は24時間以内に更新する決まりがあるので、
保存はせず、ビルドのたびに取り直す。キーがないときは何もしない。
出力: data/hotpepper.json（コミットしない）
"""
from __future__ import annotations
import json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "hotpepper.json"
API = "https://webservice.recruit.co.jp/hotpepper"


def call(path, **q):
    q["key"] = os.environ["HOTPEPPER_KEY"]
    q["format"] = "json"
    url = f"{API}/{path}/v1/?" + urllib.parse.urlencode(q)
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "inu-odekake/0.1"}), timeout=30) as r:
                return json.load(r)["results"]
        except Exception as ex:
            if i == 3:
                raise
            time.sleep(2 * (i + 1))


def main():
    if not os.environ.get("HOTPEPPER_KEY"):
        print("HOTPEPPER_KEY なし。スキップ")
        OUT.unlink(missing_ok=True)
        return
    areas = [a["code"] for a in call("large_area").get("large_area", [])]
    shops = {}
    for code in areas:
        start = 1
        while True:
            r = call("gourmet", pet=1, large_area=code, count=100, start=start)
            got = r.get("shop", [])
            for s in got:
                shops[s["id"]] = {
                    "id": s["id"], "name": s.get("name", ""), "address": s.get("address", ""), "lat": float(s.get("lat") or 0),
                    "lng": float(s.get("lng") or 0), "genre": (s.get("genre") or {}).get("name", ""), "open": s.get("open", ""),
                    "close": s.get("close", ""), "url": (s.get("urls") or {}).get("pc", ""), "pet": s.get("pet", ""),
                    "parking": s.get("parking", ""), "card": s.get("card", ""), "non_smoking": s.get("non_smoking", ""),
                    "budget": (s.get("budget") or {}).get("name", ""), "station": s.get("station_name", ""),
                    "pref": (s.get("large_service_area") or {}).get("name", ""), "city": (s.get("middle_area") or {}).get("name", ""),
                    "photo": ((s.get("photo") or {}).get("pc") or {}).get("l", ""), "photo_s": ((s.get("photo") or {}).get("pc") or {}).get("m", "")}
            avail = int(r.get("results_available") or 0)
            start += 100
            if start > avail or not got:
                break
    json.dump(list(shops.values()), open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print("hotpepper", len(shops))


if __name__ == "__main__":
    main()
