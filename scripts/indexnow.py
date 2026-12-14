#!/usr/bin/env python3
"""🔍 IndexNow — 새 URL만 하루 1회 알린다(같은 URL 반복 핑은 하지 않는다).

키 파일: <key>.txt (저장소 루트) · 키는 IndexNow 규격의 8~128자 hex.
실패해도 회차는 계속된다(색인은 다음 기회에).
"""
import datetime as dt
import json
import os
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "e4988b26e0c8310d119d08e21c6706d6"
HOST = "wewinjps.github.io"
URLS = [
    "https://wewinjps.github.io/global-cleaner/",
    "https://wewinjps.github.io/global-cleaner/home.html",
]
STATE = os.path.join(HERE, "data", "seo-last-ping.json")
KST = dt.timezone(dt.timedelta(hours=9))


def main():
    today = dt.datetime.now(KST).strftime("%Y-%m-%d")
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}
    if state.get("date") == today:
        print("· 오늘은 이미 알렸습니다 — 건너뜀")
        return 0
    body = json.dumps({
        "host": HOST,
        "key": KEY,
        "keyLocation": f"https://{HOST}/global-cleaner/{KEY}.txt",
        "urlList": URLS,
    }).encode("utf-8")
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            code = r.status
    except Exception as e:
        code = getattr(e, "code", 0)
        print(f"· IndexNow 응답 없음({code}) — 다음 회차에 다시")
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"date": today, "code": code, "urls": URLS}, f, ensure_ascii=False, indent=1)
    print(f"✅ IndexNow {code} · {len(URLS)}개 URL")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
