"""山梨県公式観光情報（富士の国やまなし観光ネット）の「ペット同伴」ページから事実情報を集める。

/kankou/{eat,spot,stay,shopping,experience}/pet_N.html を順に見る（robots.txt なし、2秒おき）。
取るのは 名前・住所・位置・営業時間・定休日・電話・カテゴリだけ。紹介文と写真は取らない。
出力: data/yamanashi.json
"""
from __future__ import annotations
import datetime as dt, html, re, sys, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from net import get, load, dump  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "yamanashi.json"
BASE = "https://www.yamanashi-kankou.jp"


def strip(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br[^>]*>", " ", s)))).strip()


def main():
    old = {x["url"]: x for x in load(OUT, [])}
    today = dt.date.today().isoformat()
    for cat in ("eat", "spot", "stay", "shopping", "experience"):
        miss = 0
        for n in range(1, 400):
            url = f"{BASE}/kankou/{cat}/pet_{n}.html"
            if url in old:
                miss = 0
                continue
            try:
                h = get(url, delay=2, tries=2).decode("utf-8", "replace")
            except urllib.error.HTTPError:
                miss += 1
                if miss > 60:
                    break
                continue
            except Exception as ex:
                print("ERR", url, ex, flush=True)
                continue
            miss = 0
            m = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
            name = re.sub(r"（[^）]*）$", "", strip(m.group(1))) if m else ""
            rec = {"url": url, "cat": cat, "name": name, "fetched": today, "info": {}}
            for th, td in re.findall(r"<(?:th|dt)[^>]*>(.*?)</(?:th|dt)>\s*<(?:td|dd)[^>]*>(.*?)</(?:td|dd)>", h, re.S):
                k = strip(th)
                if k in ("住所", "営業/開館時間", "定休日/休業日", "電話番号", "料金", "駐車場", "郵便番号", "ホームページ", "URL"):
                    v = strip(td)
                    w = re.search(r'href="(https?://[^"]+)"', td)
                    if k in ("ホームページ", "URL") and w:
                        v = w.group(1)
                    rec["info"][k] = v[:200]
            c = re.search(r"カテゴリ[：:]\s*(.*?)<", h)
            if c:
                rec["info"]["カテゴリ"] = strip(c.group(1))
            g = re.search(r"maps\.google\.com/maps\?q=(3\d\.\d+),(1[2-4]\d\.\d+)", h)
            if g:
                rec["lat"], rec["lng"] = float(g.group(1)), float(g.group(2))
            old[url] = rec
            print(cat, n, name, flush=True)
    dump(OUT, list(old.values()))
    print("done", len(old))


if __name__ == "__main__":
    main()
