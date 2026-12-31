#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🌍 세계 K2 — 도서 판매처·입점 전담 파이프 (book distribution pipeline, 표준 라이브러리만 · pip 0건).

3분업 구조
  · 제미나이   — 책 제작 (원고·번역·PDF/EPUB·표지·오디오북 → 인테이크 JSON 전달)
  · 피클       — 전 세계 판매처 계속 연결·개통·신규 발굴 (84곳 DB 갱신, 1회 인증 안내, 신규 거래처 7항목 검증)
  · 세계 K2 앱 — 각 사이트 업로드 실행·큐 관리·결과 추적 (이 스크립트 + upload_dispatcher.py + books.html)

명령
  --verify                  하드게이트 전수 검사 (금지 브랜드·유료 채널·PII·1,000원 하한·플래그·스키마·샤딩)
  --price-check             장수×퀄리티 차등가 + 플랫폼별 실수령 검산 (1,000원 미달 시 자동 상향)
  --ingest <book.json>      제미나이 신규 책 1권을 카탈로그·업로드 큐·리스팅에 자동 등록
  --build-listings          책별·판매처별 복붙용 마크다운 리스팅 초안 생성
  --build-shards            catalog/index.json + catalog/batch_XX.json 샤딩 재생성 (10,000권+ 확장)
  --build-queue             upload-queue.json 재계산 (실제 확보 책 기준)
  --add-store <store.json>  신규 거래처 7항목 검증 → 통과 시 LIVE_READY/NEEDS_1TIME_ACTION, 실패 시 자동 차단
  --stats                   summary.json 갱신

하드 룰
  · 0원·무료 · 기존 타 앱/서버 영향 0% · 공개 저장소에 secrets/평문 키/개인정보 0건
  · 금지 브랜드(B&N Press·Kobo W.L. PD·D2D·audiobook.jp·StreetLib·ACX 직접·Voices by INaudio[PD금지])는
    업로드 큐에 절대 못 들어오게 코드 레벨 하드게이트로 차단
  · 실수령 1,000원 미만이면 자동 상향. 허위 실적 0건 (live_url·platform_product_id 없으면 uploaded 아님)
  · 미확인 상한·수수료는 지어내지 않고 null + '검증 필요'로 둔다
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(HERE, "data", "book-distribution")
STORES_FILE = os.path.join(DIST, "stores.json")
CATALOG_FILE = os.path.join(DIST, "catalog.json")
QUEUE_FILE = os.path.join(DIST, "upload-queue.json")
DISCOVERY_FILE = os.path.join(DIST, "storefront-discovery-log.json")
SUMMARY_FILE = os.path.join(DIST, "summary.json")
PRICE_CHECK_FILE = os.path.join(DIST, "price-check.json")
VERIFY_FILE = os.path.join(DIST, "verify-report.json")
AUDIT_FILE = os.path.join(DIST, "merge-192-audit.json")
LISTINGS_DIR = os.path.join(DIST, "listings")
CATALOG_DIR = os.path.join(DIST, "catalog")
ACQUIRED_DIR = os.path.join(DIST, "acquired")
BOOKS_HTML = os.path.join(HERE, "books.html")
README_DIST = os.path.join(DIST, "README.md")

KST = dt.timezone(dt.timedelta(hours=9))
USD_KRW = 1400
MIN_NET_KRW = 1000
KBASE = "https://wewinjps.github.io/global-cleaner/"

# ── 상태·모드 열거 ─────────────────────────────────────────────────────────
STORE_STATUSES = ("live_ready", "needs_1time_action", "original_only", "blocked_or_paid",
                  "forbidden", "via_aggregator", "not_started", "needs_verification")
# 공개 상품 업로드 API 구분 — 제미나이 api_or_csv_batch 라벨 대신 실측 기준 (2026-12-29)
API_KINDS = ("ebook_upload_api", "pod_order_api", "no_public_product_api")
API_SPECIAL_STORES = {"gumroad": "ebook_upload_api", "fourthwall": "ebook_upload_api", "lulu": "pod_order_api"}
POD_ORDER_API_STORES = ("mixam-pod", "gelato", "printify", "bookvault", "peecho", "lulu")
UPLOAD_MODES = ("api_ready", "browser_queue", "needs_1time_auth", "blocked")
QUEUE_STATES = ("ready_for_api", "ready_for_next_day", "queued_browser", "needs_1time_auth", "waiting_asset",
                "needs_review_fix", "uploaded", "submitted_review", "failed", "blocked")
# 2026-12-29 제미나이 제출 9권 실측 검수 고정값 (vol002~vol010)
NEW_ACQUIRED_20261229 = {
    "vol002-poe": {"pages": 136, "review_status": "passed", "krw": 4900, "usd": 3.99,
                   "pdf_bytes": 2480842, "pdf_sha256": "320309556a80b5a01a208b0dc829f57a44e4b3a2bac23d2dcefb3d7a93d2f9e4"},
    "vol003-sherlock": {"pages": 176, "review_status": "passed", "krw": 6900, "usd": 4.99,
                        "pdf_bytes": 2251340, "pdf_sha256": "b659b8540fc3f28aa073fb979a5e71babdacb8895802d6308f481e3be010a97d"},
    "vol004-maupassant": {"pages": 163, "review_status": "passed", "krw": 6900, "usd": 4.99,
                          "pdf_bytes": 4371167, "pdf_sha256": "a4ef194d0a2c20042d59cb91e87e833d575e7679bf8edb2096fcd65442f9c5e3"},
    "vol005-kafka": {"pages": 118, "review_status": "passed", "krw": 4900, "usd": 3.99,
                     "pdf_bytes": 2248162, "pdf_sha256": "8dbd6efddf921f72657d6b230e8f110c37cfd065b8283b12596b2e5a667e6b47"},
    "vol006-chekhov": {"pages": 104, "review_status": "passed", "krw": 4900, "usd": 3.99,
                       "pdf_bytes": 4843172, "pdf_sha256": "24001cce2705f535f07a88276b84b97ba696ee8371c0b1a5692a0e543d025f5e"},
    "vol007-wilde": {"pages": 124, "review_status": "passed", "krw": 4900, "usd": 3.99,
                     "pdf_bytes": 2473332, "pdf_sha256": "e5120a16ec608875c29c3d4dfac3cceb2b641b90e91fdf4e0904f017f25afd85"},
    "vol008-jack-london": {"pages": 106, "review_status": "passed", "krw": 4900, "usd": 3.99,
                           "pdf_bytes": 2028312, "pdf_sha256": "eb9bc9ac403b07df4afbff3614d59d7c0a708536fa26926e7286c80d82d2002a"},
    "vol009-tolstoy": {"pages": 133, "review_status": "passed", "krw": 4900, "usd": 3.99,
                       "pdf_bytes": 3059174, "pdf_sha256": "41f02d0dd5e0bc3165eca540ef4e51314419799fb413b860d083b095ff527f53"},
    "vol010-kim-yujeong": {"pages": 14, "review_status": "fix_needed", "krw": 2900, "usd": 2.99,
                            "pdf_bytes": 1135317, "pdf_sha256": "12159e6bef3d44cf11bf49ebbf24b2ee2282e0cd800d6995b73925edfd757043"},
}
BULK_RISKS = ("low", "medium", "high", "forbidden")
CHECKLIST_KEYS = ("cost_zero", "pd_allowed", "ai_allowed", "lang_kr_or_en", "payout_kr",
                  "tax_w8ben", "account_ban_risk")
ALLOWED_BRANDS = ("해봄", "Haebom")

# 사이트별 기발행 중복 방지 — 큐 notes 에 남기는 주의 문구
# 대조 명단: deliverables/classics-100/live_store_dedup_2026-12-30.md · muse_ai_102_dedup_list.md
DEDUP_CAUTIONS = {
    ("vol003-sherlock", "gumroad"): "⚠ Gumroad 기발행 동일 선집(셜록 홈즈 선집)·뮤즈 102권 5편 중 3편 겹침 → Gumroad 자동발행 건너뛰기 대상(live_store_dedup_2026-12-30.md)",
    ("vol014-stevenson", "gumroad"): "⚠ Gumroad 기발행 부분 중복 주의 — 지킬 박사와 하이드(60쪽) 기발행(live_store_dedup_2026-12-30.md)",
}

EXPECTED_LIVE = {"gumroad", "payhip", "kofi", "jakkawa", "bookk", "ctee", "booth",
                 "xinxii", "systeme-io", "portaly", "postype", "lulu",
                 "authors-republic", "stuvia"}
EXPECTED_FORBIDDEN = {"bn-press", "audiobook-jp", "acx-audible", "streetlib-one", "streetlib-it",
                      "lemon-squeezy", "okadabooks"}
EXPECTED_ORIGINAL_ONLY = {"voices-by-inaudio"}
EXPECTED_NEEDS_ACCOUNTS = {"upaper", "amazon-kdp", "apple-books", "spotify-for-authors"}
API_CAPABLE_STORES = {"gumroad"}

# 금지 브랜드 — 업로드 큐·리스팅·페이로드에 절대 등장하면 안 된다 (하드게이트)
FORBIDDEN_BRAND_TERMS = (
    "Barnes & Noble", "Barnes and Noble", "B&N Press", "audiobook.jp", "StreetLib",
    "ACX", "Kobo Writing Life", "Draft2Digital", "D2D", "Voices by INaudio",
    "Google Play Books", "INaudio",
)

# ── PII / 비밀값 스캔 (생성 데이터·공개 화면 전용) ──────────────────────────
PII_PATTERNS = [
    r"장\s*평\s*세", r"평\s*세", r"Pyoung\s*Se", r"JANG\s*PYEONG",
    r"그린마트", r"진주면사무소", r"위즈덤", r"온달맛집",
    r"010[-\s]?9101", r"349[-\s]?0206", r"7000[-\s]?1858",
    r"100458", r"10047777",
    r"@nate\.com", r"@gmail\.com",
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}",
    r"주민등록번호\s*[:：]?\s*\d{6}", r"\b\d{6}[-\s]?\d{7}\b",
]
SECRET_PATTERNS = [
    r"sk-[A-Za-z0-9]{20,}", r"ghp_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}",
    r"AIza[0-9A-Za-z_\-]{20,}", r"AKIA[0-9A-Z]{12,}",
    r"Bearer\s+[A-Za-z0-9\-\._]{20,}",
    r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
    r"(?:access_token|api_key|apikey|secret_key)\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{16,}",
]
PII_COMPILED = [re.compile(p, re.I) for p in PII_PATTERNS]
SECRET_COMPILED = [re.compile(p) for p in SECRET_PATTERNS]

TIERS = [
    {"tier": "light", "label": "경량 (30~99쪽 · 기본 편집)", "pages_min": 30, "pages_max": 99,
     "krw": 2900, "usd": 2.99, "bundle_krw": 4900, "bundle_usd": 4.99},
    {"tier": "standard", "label": "표준 (100~159쪽 · 주석·해설 완비)", "pages_min": 100, "pages_max": 159,
     "krw": 4900, "usd": 3.99, "bundle_krw": 6900, "bundle_usd": 5.99},
    {"tier": "featured", "label": "장편·고급 (160~239쪽 · 심화 주석·삽화·부록)", "pages_min": 160, "pages_max": 239,
     "krw": 6900, "usd": 4.99, "bundle_krw": 8900, "bundle_usd": 6.99},
    {"tier": "premium", "label": "특대·프리미엄 (240쪽+ 또는 전자책+오디오북 완전체)", "pages_min": 240, "pages_max": 9999,
     "krw": 7900, "usd": 6.99, "bundle_krw": 9900, "bundle_usd": 8.99},
]


# ── 기본 IO ────────────────────────────────────────────────────────────────
def now_kst():
    return dt.datetime.now(KST)


def now_iso():
    return now_kst().isoformat(timespec="seconds")


def today_kst():
    return now_kst().strftime("%Y-%m-%d")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def write_json_stable(path, obj, volatile=("generated_at",)):
    """generated_at 같은 시각 필드만 다르면 파일을 다시 쓰지 않는다 (불필요한 일일 커밋 방지)."""
    if os.path.exists(path):
        try:
            old = load_json(path)
            if isinstance(old, dict) and isinstance(obj, dict):
                a = {k: v for k, v in old.items() if k not in volatile}
                b = {k: v for k, v in obj.items() if k not in volatile}
                if a == b:
                    return False
        except Exception:
            pass
    write_json(path, obj)
    return True


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ── 스캔 ───────────────────────────────────────────────────────────────────
def scan_pii(text, label="", limit=20):
    hits = []
    for pat in PII_COMPILED:
        for m in pat.finditer(text):
            s = max(0, m.start() - 18)
            hits.append({"kind": "pii", "label": label, "match": m.group(0)[:40],
                         "context": text[s:m.end() + 18].replace("\n", " ")[:120]})
            if len(hits) >= limit:
                return hits
    for pat in SECRET_COMPILED:
        for m in pat.finditer(text):
            hits.append({"kind": "secret", "label": label, "match": m.group(0)[:20] + "…",
                         "context": "(redacted)"})
            if len(hits) >= limit:
                return hits
    return hits


def scan_forbidden_terms(text, label=""):
    hits = []
    # SHA-256 hex digest 안에 우연히 들어가는 'd2d' 같은 문자열은 브랜드가 아니므로 제외
    text = re.sub(r"\b[0-9a-f]{64}\b", "sha256", text)
    low = text.lower()
    for term in FORBIDDEN_BRAND_TERMS:
        if term.lower() in low:
            idx = low.find(term.lower())
            hits.append({"kind": "forbidden_brand", "label": label, "match": term,
                         "context": text[max(0, idx - 20):idx + len(term) + 20].replace("\n", " ")[:120]})
    return hits


# ── 가격·실수령 ────────────────────────────────────────────────────────────
def tier_for_pages(pages):
    for t in TIERS:
        if t["pages_min"] <= int(pages) <= t["pages_max"]:
            return t
    return TIERS[0]


def default_price(pages):
    t = tier_for_pages(pages)
    return {"tier": t["tier"], "tier_label": t["label"], "krw": t["krw"], "usd": t["usd"],
            "bundle_krw": t["bundle_krw"], "bundle_usd": t["bundle_usd"]}


def file_mb_of(book):
    """대표 본문(전자책) 파일 크기(MiB) — KDP 전송비 검산용."""
    for f in book.get("files", []):
        if f.get("kind") in ("pdf", "epub") and f.get("bytes"):
            return round(f["bytes"] / 1048576.0, 2)
    return 1.0


def charge_currency(store):
    fee = store.get("fee_model") or {}
    return "KRW" if fee.get("type") == "krw" else "USD"


def list_price(book_price, store):
    if charge_currency(store) == "KRW":
        return {"currency": "KRW", "amount": int(book_price["krw"])}
    return {"currency": "USD", "amount": round(float(book_price["usd"]), 2)}


def net_scenarios(fee, usd, krw, file_mb):
    """플랫폼별 예상 실수령 검산. gate_net_krw = 보수 시나리오 중 최저."""
    scenarios = []
    if not fee:
        return {"scenarios": [], "gate_net_krw": None, "passes_min_net": None}
    t = fee.get("type")
    if t == "krw":
        pcts = [("standard", fee["pct"])]
        if fee.get("alt_pct") is not None:
            pcts.append(("alt", fee["alt_pct"]))
        for name, pct in pcts:
            net_krw = int(round(krw * pct))
            scenarios.append({"name": name, "pct": pct, "net_krw": net_krw,
                              "note": f"{int(round(pct * 100))}% 적용"})
    elif t == "usd":
        base = usd * fee["pct"] - fee.get("fixed_usd", 0.0)
        scenarios.append({"name": "standard", "net_usd": round(base, 2),
                          "net_krw": int(round(base * USD_KRW)), "note": "수수료·결제비 공제"})
        if fee.get("withhold_conservative"):
            cons = base * 0.9
            scenarios.append({"name": "conservative_w8ben", "net_usd": round(cons, 2),
                              "net_krw": int(round(cons * USD_KRW)), "note": "W-8BEN 10% 보수 차감"})
    elif t == "kdp":
        wh = 0.9 if fee.get("withhold_conservative") else 1.0
        if fee["band_low"] <= usd <= fee["band_high"]:
            high = (usd * fee["pct_high"] - file_mb * fee["delivery_per_mb"]) * wh
            scenarios.append({"name": "royalty_70", "net_usd": round(high, 2),
                              "net_krw": int(round(high * USD_KRW)),
                              "note": f"70% − 전송비 ${round(file_mb * fee['delivery_per_mb'], 2)} − W-8BEN 10% 보수"})
        low = usd * fee["pct_low"] * wh
        scenarios.append({"name": "pd_cap_35", "net_usd": round(low, 2),
                          "net_krw": int(round(low * USD_KRW)), "note": "PD 차별화 없음 상한 35% · W-8BEN 10% 보수"})
    else:
        return {"scenarios": [], "gate_net_krw": None, "passes_min_net": None}
    gate = min(s["net_krw"] for s in scenarios)
    return {"scenarios": scenarios, "gate_net_krw": gate, "passes_min_net": gate >= MIN_NET_KRW}


def ensure_min_net(fee, usd, krw, file_mb):
    """실수령 1,000원 미만이면 가격을 자동 상향해 돌려준다."""
    if not fee:
        return {"usd": usd, "krw": krw, "adjusted": False, "steps": 0, "gate_net_krw": None}
    usd2, krw2 = float(usd), int(krw)
    if fee.get("type") == "kdp" and usd2 < fee.get("min_price", 0.99):
        usd2 = float(fee["min_price"])
    steps = 0
    for _ in range(400):
        res = net_scenarios(fee, usd2, krw2, file_mb)
        if res["gate_net_krw"] is None or res["gate_net_krw"] >= MIN_NET_KRW:
            break
        if fee.get("type") == "krw":
            krw2 += 100
        else:
            usd2 = round(usd2 + 0.50, 2)
        steps += 1
    res = net_scenarios(fee, usd2, krw2, file_mb)
    return {"usd": round(usd2, 2), "krw": int(krw2), "adjusted": steps > 0, "steps": steps,
            "gate_net_krw": res["gate_net_krw"]}


# ── 상한·쿨다운 하드가드 ────────────────────────────────────────────────────
def effective_daily_cap(store):
    cap = store.get("daily_upload_cap")
    if store.get("status") == "forbidden":
        return 0
    if cap == 0:
        return 0
    if isinstance(cap, bool):
        return 1
    if isinstance(cap, int):
        return cap
    if cap == "20_per_week":
        return 2
    if cap == "1_sequential_review":
        return 1
    if store.get("status") in ("live_ready", "needs_1time_action"):
        return 1  # 미확인 → 하드가드 기본 1건/일 (권고 1~2건/일 · 검증 필요)
    return None


def _load_upload_ledger():
    p = os.path.join(DIST, "upload-ledger.json")
    if os.path.exists(p):
        try:
            return load_json(p)
        except Exception:
            pass
    return {"days": {}, "store_last_attempt_at": {}}


def _parse_iso_dt(s):
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return d
    except Exception:
        return None


def next_upload_slot(store, ledger, now=None):
    """API 판매처의 다음 업로드 가능 시각(보수 하드가드) — 오늘 여유가 있으면 (None, []).
    · 일일 상한: 오늘(KST) attempts >= effective cap → 다음 날 KST 00:00
    · 쿨다운: store_last_attempt_at + upload_cooldown_minutes
    두 조건을 모두 만족하는 가장 이른 시각과 막는 사유를 돌려준다.
    """
    now = now or now_kst()
    eff = store.get("daily_upload_cap_effective")
    if eff is None:
        eff = effective_daily_cap(store)
    if not eff or eff <= 0:
        return None, []
    day = now.strftime("%Y-%m-%d")
    used = int(ledger.get("days", {}).get(day, {}).get(store["id"], {}).get("attempts", 0))
    reasons, cands = [], []
    if used >= eff:
        reasons.append("daily_cap_reached")
        nxt = (now + dt.timedelta(days=1)).date()
        cands.append(dt.datetime(nxt.year, nxt.month, nxt.day, tzinfo=KST))
    last_at = _parse_iso_dt(ledger.get("store_last_attempt_at", {}).get(store["id"]))
    cd = store.get("upload_cooldown_minutes")
    if last_at and cd:
        cd_at = last_at + dt.timedelta(minutes=int(cd))
        if now < cd_at:
            reasons.append("cooldown_active")
            cands.append(cd_at)
    if not cands:
        return None, []
    return max(cands).isoformat(timespec="seconds"), reasons


def apply_next_day_schedule(items, store_list, ledger=None, now=None):
    """오늘 상한·쿨다운으로 못 올리는 API 대기(ready_for_api) 항목을 ready_for_next_day 로 정렬.
    하루 1건 안전선이면 순번별 scheduled_for 날짜를 하루씩 배정한다.
    """
    ledger = ledger if ledger is not None else _load_upload_ledger()
    now = now or now_kst()
    store_by_id = {s["id"]: s for s in store_list}
    api_items = [it for it in items if it.get("upload_mode") == "api_ready"
                 and it.get("queue_state") == "ready_for_api"]
    api_items.sort(key=lambda x: (x.get("book_id", ""), x.get("edition_id", "")))
    by_store = {}
    for it in api_items:
        by_store.setdefault(it["store_id"], []).append(it)
    for sid, its in by_store.items():
        s = store_by_id.get(sid)
        if not s:
            continue
        nxt, reasons = next_upload_slot(s, ledger, now=now)
        if not nxt:
            continue
        next_dt = dt.datetime.fromisoformat(nxt)
        eff = s.get("daily_upload_cap_effective") or effective_daily_cap(s) or 1
        for i, it in enumerate(its):
            it["queue_state"] = "ready_for_next_day"
            it["next_available_at"] = nxt
            it["next_day_order"] = i + 1
            it["scheduled_for"] = (next_dt.date() + dt.timedelta(days=i if eff == 1 else 0)).isoformat()
            it["blockers"] = sorted(set(it.get("blockers", [])) | set(reasons))
            sched_note = (f"오늘({now.strftime('%Y-%m-%d')}) 일일 상한·쿨다운 도달 → "
                          f"{nxt[:16].replace('T', ' ')} KST 이후 가능 · 하루 {eff}건 안전선 · 순번 {i + 1}")
            prev_note = it.get("notes")
            it["notes"] = f"{prev_note} | {sched_note}" if prev_note else sched_note
    return items


def apply_guard_fields(store):
    """신규 거래처에도 상한·쿨다운 하드가드 필드를 자동으로 채운다."""
    eff = effective_daily_cap(store)
    store["daily_upload_cap_effective"] = eff
    if store.get("status") in ("live_ready", "needs_1time_action"):
        cap = store.get("daily_upload_cap")
        if cap is None:
            store["cap_verification"] = "검증 필요 — 보수 권고 1~2건/일, 하드가드 기본 1건/일"
            store["recommended_daily_cap"] = "1~2"
        elif isinstance(cap, int):
            store["cap_verification"] = "공식·실측" if not store.get("id", "").startswith("amazon-kdp") else "KDP 공식 정책(2023-09) — 계정당 1일 3 titles"
            store["recommended_daily_cap"] = str(cap)
        elif cap == "20_per_week":
            store["cap_verification"] = "12-24 검증 장부: 주 20권 → 하루 2건 보수 환산"
            store["recommended_daily_cap"] = "2"
        elif cap == "1_sequential_review":
            store["cap_verification"] = "12-24 실측: 추가 도서 1건 단위 순차 심사 → 하루 1건 이하"
            store["recommended_daily_cap"] = "1"
        else:
            store["cap_verification"] = "검증 필요"
            store["recommended_daily_cap"] = "1"
        store["upload_cooldown_minutes"] = int(-(-1440 // eff)) if eff and eff > 0 else 1440
        store["cooldown_basis"] = "공식 쿨다운 아님 — 일일 상한을 24시간에 균등 배분한 보수 간격 (하드가드)"
    else:
        store["cap_verification"] = "해당 없음 (업로드 대상 아님)" if store.get("status") != "blocked_or_paid" else "차단 상태"
        store["recommended_daily_cap"] = "0"
        store["upload_cooldown_minutes"] = None
        store["cooldown_basis"] = None
    return store


def uploaded_today(ledger, store_id, date_str=None):
    d = date_str or today_kst()
    try:
        return int(ledger.get("days", {}).get(d, {}).get(store_id, {}).get("uploaded", 0))
    except Exception:
        return 0


def attempted_today(ledger, store_id, date_str=None):
    d = date_str or today_kst()
    try:
        return int(ledger.get("days", {}).get(d, {}).get(store_id, {}).get("attempts", 0))
    except Exception:
        return 0


# ── 업로드 모드·큐 ──────────────────────────────────────────────────────────
def upload_mode_for(store):
    if store["status"] == "forbidden" or store["status"] not in ("live_ready", "needs_1time_action"):
        return "blocked"
    if store["status"] == "needs_1time_action":
        return "needs_1time_auth"
    if store["id"] in API_CAPABLE_STORES:
        return "api_ready"
    return "browser_queue"


def store_supports_edition(store, edition, book):
    if edition.get("format") not in store.get("formats", []):
        return False, "format_mismatch"
    langs = store.get("language_support", [])
    if "all" not in langs and edition.get("language") not in langs:
        return False, "language_mismatch"
    if book.get("is_pd"):
        if not store.get("pd_allowed") or store.get("pd_policy") not in ("allowed", "conditional", "allowed_direct_only"):
            return False, "pd_policy_not_allowed"
    if store.get("bulk_risk") == "forbidden" or store.get("status") == "forbidden":
        return False, "forbidden"
    return True, None


def planned_store_match(store, edition):
    """미제작(planned) 에디션은 그 에디션이 있어야만 열리는 대표 판매처에만 큐를 만든다.
    (예: 영문판 → Amazon KDP[한국어 미지원] / 오디오북 → Author's Republic)"""
    if edition.get("format") == "ebook" and edition.get("language") == "en":
        ls = store.get("language_support", [])
        return "en" in ls and "ko" not in ls and "all" not in ls
    if edition.get("format") == "audiobook":
        return store.get("formats") == ["audiobook"] and store["id"] in ("authors-republic", "spotify-for-authors", "voices-by-inaudio")
    return False


def edition_files_available(edition, book):
    if not edition.get("files"):
        return False
    have = {f.get("name") for f in book.get("files", []) if f.get("available")}
    return all(fn in have for fn in edition["files"])


def queue_state_for(book, edition, store):
    blockers = []
    files_ok = edition_files_available(edition, book)
    review_ok = book.get("review_status") == "passed"
    ed_status = edition.get("status")
    if ed_status == "fix_needed" or (ed_status == "ready" and not review_ok):
        state = "needs_review_fix"
        blockers.append("review_fix_needed")
    elif ed_status == "planned" or not files_ok:
        state = "waiting_asset"
        blockers.append("asset_missing")
        if edition.get("language") == "en":
            blockers.append("english_edition_missing")
        if edition.get("format") == "audiobook":
            blockers.append("audiobook_missing")
    elif store.get("status") == "needs_1time_action":
        state = "needs_1time_auth"
        blockers.append("one_time_auth_needed")
    elif store["id"] in API_CAPABLE_STORES:
        state = "ready_for_api"
    else:
        state = "queued_browser"
    if store.get("status") == "needs_1time_action" and "one_time_auth_needed" not in blockers:
        blockers.append("one_time_auth_needed")
    return state, blockers


def market_variants_for(store, stores):
    if not store.get("account_group"):
        return []
    return sorted(s["id"] for s in stores
                  if s["id"] != store["id"] and s.get("account_group") == store["account_group"]
                  and s.get("is_market_variant"))


def _queue_notes(book, store):
    """큐 항목 notes — 1회 인증 안내 + 사이트별 기발행 중복 주의(DEDUP_CAUTIONS)."""
    parts = []
    if store["status"] == "needs_1time_action" and store.get("one_time_action"):
        parts.append(store["one_time_action"])
    caution = DEDUP_CAUTIONS.get((book.get("book_id"), store["id"]))
    if caution:
        parts.append(caution)
    return " | ".join(parts) if parts else None


def build_queue_doc(stores, catalog):
    store_list = stores["stores"]
    items = []
    exclusions = Counter()
    exclusion_examples = {}
    for book in catalog.get("acquired_books", []):
        fm = file_mb_of(book)
        for ed in book.get("editions", []):
            for s in store_list:
                if s["status"] not in ("live_ready", "needs_1time_action"):
                    continue
                if s.get("is_market_variant"):
                    continue
                is_primary = bool(book.get("editions")) and book["editions"][0].get("edition_id") == ed.get("edition_id")
                if ed.get("status") == "planned" and not is_primary and not planned_store_match(s, ed):
                    exclusions["planned_edition_not_target"] += 1
                    exclusion_examples.setdefault("planned_edition_not_target", s["id"])
                    continue
                ok, why = store_supports_edition(s, ed, book)
                if not ok:
                    exclusions[why] += 1
                    exclusion_examples.setdefault(why, s["id"])
                    continue
                price = list_price(book["price"], s)
                fee = s.get("fee_model")
                chk = ensure_min_net(fee, book["price"]["usd"], book["price"]["krw"], fm) if fee else None
                if chk and chk["adjusted"]:
                    if price["currency"] == "KRW":
                        price["amount"] = chk["krw"]
                    else:
                        price["amount"] = chk["usd"]
                nets = net_scenarios(fee, book["price"]["usd"], book["price"]["krw"], fm) if fee else None
                if nets and nets["passes_min_net"] is False:
                    # 상향 후 재계산
                    nets = net_scenarios(fee, chk["usd"], chk["krw"], fm)
                state, blockers = queue_state_for(book, ed, s)
                mode = upload_mode_for(s)
                item = {
                    "id": f"{ed['edition_id']}__{s['id']}",
                    "book_id": book["book_id"],
                    "edition_id": ed["edition_id"],
                    "language": ed["language"],
                    "format": ed["format"],
                    "store_id": s["id"],
                    "store_name": s["name"],
                    "account_group": s.get("account_group", s["id"]),
                    "market_variants": market_variants_for(s, store_list),
                    "upload_mode": mode,
                    "queue_state": state,
                    "blockers": blockers,
                    "price": price,
                    "price_auto_adjusted": bool(chk and chk["adjusted"]),
                    "net": nets,
                    "hard_gate": {
                        "forbidden_brand": "pass",
                        "pii_clean": "pass",
                        "pd_allowed": "pass",
                        "ai_disclosure_present": "pass",
                        "net_ge_1000": "passed" if (nets and nets["passes_min_net"]) else ("auto_raised" if chk and chk["adjusted"] else "fail"),
                        "review_passed": book.get("review_status") == "passed",
                        "asset_ready": edition_files_available(ed, book),
                        "bulk_risk": s.get("bulk_risk"),
                        "daily_upload_cap": s.get("daily_upload_cap"),
                        "daily_upload_cap_effective": s.get("daily_upload_cap_effective"),
                        "upload_cooldown_minutes": s.get("upload_cooldown_minutes"),
                        "cap_verification": s.get("cap_verification"),
                    },
                    "upload_guard": {
                        "effective_daily_cap": s.get("daily_upload_cap_effective"),
                        "cooldown_minutes": s.get("upload_cooldown_minutes"),
                        "bulk_risk": s.get("bulk_risk"),
                        "cap_note": s.get("daily_upload_cap_note") or s.get("cap_verification"),
                    },
                    "last_attempt_at": None,
                    "live_url": None,
                    "platform_product_id": None,
                    "listing_ref": f"data/book-distribution/listings/{book['book_id']}.json#channels.{s['id']}",
                    "notes": _queue_notes(book, s),
                    "muse_dedup": book.get("muse_dedup"),
                }
                # 기존 실제 업로드 기록 보존 (허위 실적 0건: live_url·product_id 둘 다 있을 때만 uploaded)
                items.append(item)

    # 기존 upload-queue.json 이 있으면 실제 업로드 필드(last_attempt_at/live_url/platform_product_id/queue_state) 승계
    prev = None
    if os.path.exists(QUEUE_FILE):
        try:
            prev = load_json(QUEUE_FILE)
        except Exception:
            prev = None
    if prev and isinstance(prev.get("items"), list):
        pmap = {it["id"]: it for it in prev["items"] if isinstance(it, dict) and it.get("id")}
        for it in items:
            old = pmap.get(it["id"])
            if not old:
                continue
            for k in ("last_attempt_at", "live_url", "platform_product_id"):
                if old.get(k):
                    it[k] = old[k]
            if old.get("live_url") and old.get("platform_product_id"):
                it["queue_state"] = "uploaded"
            elif old.get("queue_state") == "submitted_review" and old.get("last_attempt_at"):
                # 심사·검토 제출 완료(공개 판매 아님) — live 가 아니므로 uploaded 로 세지 않는다
                it["queue_state"] = "submitted_review"
                for k in ("submitted_at", "submission_ref", "submission_note"):
                    if old.get(k):
                        it[k] = old[k]
            elif old.get("queue_state") == "failed" and old.get("last_attempt_at"):
                it["queue_state"] = "failed"
                it["last_error"] = old.get("last_error")

    # API 판매처 오늘 상한·쿨다운 도달분 → ready_for_next_day 정렬(다음 날 1건/일 안전선)
    apply_next_day_schedule(items, store_list)

    by_mode = Counter(it["upload_mode"] for it in items)
    by_state = Counter(it["queue_state"] for it in items)
    uploaded = sum(1 for it in items if it["queue_state"] == "uploaded")
    queueable_stores = len({it["store_id"] for it in items})
    scale_rows = 10000 * queueable_stores
    scale_shards = -(-scale_rows // 2000)
    doc = {
        "schema": 1,
        "generated_at": now_iso(),
        "book": "세계 K2 — 도서 업로드 대기열 (실제 확보 책 기준 컴팩트 큐)",
        "division": {
            "제미나이": "책 제작 — 인테이크 JSON 전달",
            "피클": "전 세계 판매처 연결·개통·신규 발굴 — 이 큐의 판매처·상한·1회 인증을 관리",
            "세계 K2": "각 사이트 업로드 실행(scripts/upload_dispatcher.py) · 큐 관리 · 결과 추적",
        },
        "hard_gate": {
            "status": "ON",
            "rules": [
                "금지 브랜드·유료 채널·PD 불가·ORIGINAL_ONLY·대행사 경유 전용은 큐에 0건 (코드 레벨 차단)",
                "실수령 1,000원 미만이면 가격 자동 상향",
                "도서 review_status != passed 이면 업로드 차단(needs_review_fix)",
                "계정 정지 리스크 0건 최우선 — daily_upload_cap·bulk_risk·쿨다운을 upload_dispatcher.py 가 하드가드로 강제",
                "미확인 상한은 null + '검증 필요' · 하드가드 기본 1건/일 (권고 1~2건/일)",
                "업로드 완료는 live_url + platform_product_id 둘 다 있을 때만 uploaded 로 인정",
                "API 판매처 일일 상한·쿨다운 도달분은 ready_for_next_day(next_available_at·scheduled_for·next_day_order)로 정렬 — 하루 1건 안전선",
            ],
        },
        "counts": {
            "total": len(items), "uploaded": uploaded,
            "not_uploaded": len(items) - uploaded,
            "by_upload_mode": {m: by_mode.get(m, 0) for m in UPLOAD_MODES},
            "by_queue_state": {s: by_state.get(s, 0) for s in QUEUE_STATES},
        },
        "exclusion_summary": {
            "note": f"{len(store_list)}곳 중 아래 상태는 큐에 절대 들어오지 않는다 (하드게이트).",
            "by_reason_this_build": dict(exclusions),
            "examples": exclusion_examples,
            "by_store_status": dict(Counter(s["status"] for s in store_list)),
        },
        "sharding": {
            "active_file": "data/book-distribution/upload-queue.json",
            "active_limit": 2000,
            "shard_dir": "data/book-distribution/queue/",
            "shard_size": 2000,
            "archive_dir": "data/book-distribution/queue/archive/",
            "rule": "활성 큐는 최대 2,000행(≈1.8MB) 유지. 초과분은 queue/shard_NNN.json 으로 분할, uploaded 완료분은 queue/archive/YYYY-MM.jsonl 로 이동.",
            "scale_math": f"10,000권 × 큐 대상 {queueable_stores}판매처 ≈ {scale_rows:,}행 → 2,000행 샤드 {scale_shards}개(각 ≈1.8MB). {len(store_list)}곳 전체({10000 * len(store_list):,}행)를 한 파일에 쌓지 않는다.",
        },
        "items": items,
    }
    return doc


# ── 마크다운 → 간단 HTML (Gumroad description 용) ────────────────────────────
def esc_html(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def md_to_html(md):
    out, in_ul, in_ol = [], False, False
    for raw in md.split("\n"):
        line = raw.rstrip()
        if line.startswith("- "):
            if in_ol:
                out.append("</ol>"); in_ol = False
            if not in_ul:
                out.append("<ul>"); in_ul = True
            out.append("<li>" + esc_html(line[2:]) + "</li>")
            continue
        if re.match(r"^\d+\. ", line):
            if in_ul:
                out.append("</ul>"); in_ul = False
            if not in_ol:
                out.append("<ol>"); in_ol = True
            out.append("<li>" + esc_html(re.sub(r"^\d+\. ", "", line)) + "</li>")
            continue
        if in_ul:
            out.append("</ul>"); in_ul = False
        if in_ol:
            out.append("</ol>"); in_ol = False
        if not line.strip():
            continue
        if line.startswith("## "):
            out.append("<h3>" + esc_html(line[3:]) + "</h3>")
        elif line.startswith("# "):
            out.append("<h2>" + esc_html(line[2:]) + "</h2>")
        elif line.startswith("---"):
            out.append("<hr>")
        else:
            out.append("<p>" + esc_html(line) + "</p>")
    if in_ul:
        out.append("</ul>")
    if in_ol:
        out.append("</ol>")
    return "\n".join(out)


# ── 리스팅 생성 ─────────────────────────────────────────────────────────────
def listing_language(book, store):
    if book.get("language") == "en":
        return "en"
    if store.get("region") == "KR":
        return "ko"
    if store["id"] in ("apple-books", "apple-books-jp"):
        return "ko"
    if store["id"] in ("amazon-kdp", "amazon-kdp-jp", "amazon-kdp-in", "authors-republic",
                       "spotify-for-authors", "gumroad", "payhip", "kofi"):
        return "en"
    return "en"


def story_count(book):
    L = book.get("listing", {})
    return len([t for t in L.get("toc", []) if isinstance(t, dict)]) or 10


def plan_title(book, store, lang):
    n = story_count(book)
    if lang == "ko":
        return f"{book['title_kr']} ({book['title_en']}) — {n}편 완역·해설·{book['pages']}쪽"
    if store["id"] in ("authors-republic", "spotify-for-authors"):
        return f"{book['title_en'].replace(' (Korean Edition)', '')} — Audiobook (Korean Edition)"
    return f"{book['title_en']} — {n} stories, {book['pages']} pages, PDF"


def build_description_md(book, store, lang):
    L = book.get("listing", {})
    n = story_count(book)
    toc_lines = []
    for i, t in enumerate(L.get("toc", []), 1):
        toc_lines.append(f"{i}. {t['title_kr']} ({t['original_title']}) — p.{t['page']}")
    appx = [f"- {a['title_kr']} ({a['original_title']}) — p.{a['page']}" for a in book.get("appendix", [])]
    if lang == "ko":
        lines = [f"## {L.get('headline_ko','')}", "", L.get("blurb_ko", ""), "", "## 이 책의 특징", ""]
        lines += [f"- {h}" for h in L.get("highlights_ko", [])]
        lines += ["", f"## 목차 (총 {book['pages']}페이지)", ""] + toc_lines + appx
        lines += ["", "---", "", "## 저작권 및 퍼블릭 도메인 안내", "", book.get("pd_statement_ko", "")]
        lines += ["", "## AI 보조 번역 고지", "", book.get("ai_disclosure_ko", "")]
        lines += ["", "## 환불 안내", "", L.get("refund_note_ko", "")]
    else:
        if book.get("language") == "en":
            lines = [f"## {book['title_en']} — {book['pages']} pages, {n} complete stories", "",
                     L.get("blurb_en", ""), "", "## What's inside", ""]
        else:
            lines = [f"## {book['title_en']} — {book['pages']} pages, {n} complete stories", "",
                     "Korean Edition — written in Korean.", "", L.get("blurb_en", ""), "", "## What's inside", ""]
        lines += [f"- {h}" for h in L.get("highlights_en", [])]
        lines += ["", "## Contents", ""]
        lines += [f"{i}. {t['title_kr']} ({t['original_title']}) — p.{t['page']}" for i, t in enumerate(L.get("toc", []), 1)]
        lines += [f"- {a['title_kr']} ({a['original_title']}) — p.{a['page']}" for a in book.get("appendix", [])]
        lines += ["", "---", "", "## Public Domain Statement", "", book.get("pd_statement_en", "")]
        lines += ["", "## AI Disclosure", "", book.get("ai_disclosure_en", "")]
        lines += ["", "## Refund", "", L.get("refund_note_en", "")]
    return "\n".join(lines).strip() + "\n"


def store_specific_rules(store):
    sid = store["id"]
    extra = {
        "gumroad": "Gumroad API v2 자동 업로드 대상 — GUMROAD_ACCESS_TOKEN 환경변수 + --execute 일 때만 실제 호출. 기본은 dry-run(페이로드만 출력).",
        "payhip": "무료 플랜 5% + PayPal 수수료. VAT·판매세 자동 처리. API 없음 → 브라우저 업로드 대기.",
        "kofi": "Ko-fi Shop 상품 등록 — PayPal 연결 완료(12-24). API 없음 → 브라우저 업로드 대기.",
        "jakkawa": "무료·ISBN 무료 · 1회 등록으로 교보·예스24·알라딘·리디·북큐브 유통. API 없음 → 브라우저 업로드 대기.",
        "bookk": "전자책(PDF) 우선 등록. 추가 도서 1건 단위 순차 심사 → 하루 1건 이하(하드가드). API 없음 → 브라우저 업로드 대기.",
        "ctee": "심사 없이 PDF·표지 즉시 판매. 월 2회 정산. API 없음 → 브라우저 업로드 대기.",
        "upaper": "재신청 회신 대기 — 회신 오면 등록. ISBN/ECN 건당 1,000원(0원 원칙 유의). 1회 인증 대기.",
        "apple-books": "Apple Books for Authors — 70% 정산, 최소 $0.99. 'AI Generated by' 표기 의무. W-8BEN·계좌 1회 조치 후.",
        "amazon-kdp": "영문 판본만(한국어 미지원). AI 생성 콘텐츠 의무 신고. PD 차별화 없으면 35% 상한·Select 불가. W-8BEN 1회 후. 1일 3권 공식 상한.",
        "authors-republic": "오디오북 전용 — MP3 파일 확보 후. 신원 인증 ✓ 완료(12-29), Tipalti 1회 대기. PD 체크항목 존재.",
        "lulu": "Lulu Bookstore 직판 전용 — 전자책 로열티 90%·상품 수 무제한·PD 직판 허용. ⚠ 외부 Retail Distribution($4.99 유료·PD 금지) 절대 금지. 무료 계정+PayPal 수령 설정 1회 후.",
        "booth": "BOOTH 다운로드 상품 — 서비스이용료 5.6% + 45엔(JPY 표기, PayPal 출금 0엔). 큐의 USD 가격·실수령은 0.944P−$0.30 근사치(수수료 45엔을 ≈$0.30으로 환산한 참고값 — 실제 정산·표시가는 JPY 기준) · 대량·연속 출품 시 검색 제외 위험 → 하루 1건 하드가드. 저자=원작 고전 작가, 편집·번역=Haebom, 출판사=해봄 (Haebom).",
        "fourthwall": "Fourthwall Shop(Free $0 플랜·상품 50개) — 디지털 5% + 국제카드 3.9% + $0.30. Open API 자격증명은 vault 보관(rate limit 5 req/min/shop). 남은 1회: Settings → Billing and payouts → Set up Stripe payouts(본인 입력). 샵은 Coming soon 유지 — 첫 상품 등록·디자인 세팅 후 Site design → Live 전환. 디지털 상품은 Fourthwall 파일 전달만(외부 링크 배달 금지).",
        "buymeacoffee": "Buy Me a Coffee Shop — 거래 5% + Stripe 국제 3.9% + $0.30 + payout 0.5%. Stripe Express 연결 완료. 남은 1회: Studio → Shop → Complete verification(본인 KYC) 완료 전까지 Shop 비공개(unlisted). 자체 번역·편집 에디션만 판매(타인 제작 전자책 재판매 금지).",
    }
    return extra.get(sid, store.get("status_reason", ""))


def listing_lang_for(book, store):
    """복붙 리스팅 언어: 국내·Apple=한국어, 해외(Gumroad·Payhip·Ko-fi·KDP·AR)=English."""
    if book.get("language") == "en":
        return "en"
    if store.get("region") == "KR":
        return "ko"
    if store["id"] in ("apple-books", "apple-books-jp"):
        return "ko"
    return "en"


def build_listing_channel(book, store, edition, queue_item):
    lang = listing_lang_for(book, store)
    planned = edition.get("status") == "planned"
    L = book.get("listing", {})
    title = plan_title(book, store, lang)
    price = queue_item["price"]
    nets = queue_item["net"] or {}
    files = [{"name": f.get("name"), "kind": f.get("kind"), "bytes": f.get("bytes"), "sha256": f.get("sha256")} for f in book.get("files", []) if f.get("available")]
    channel = {
        "store_id": store["id"],
        "store_name": store["name"],
        "upload_mode": queue_item["upload_mode"],
        "queue_state": queue_item["queue_state"],
        "language": lang,
        "copy_ready": not planned,
        "asset_pending": planned,
        "asset_note": edition.get("note") if planned else None,
        "description_ref": None if planned else lang,
        "target_url": store.get("storefront_url") or store.get("official_url"),
        "title": title if not planned else f"[영문판 확보 후 확정] {book.get('title_en','').replace(' (Korean Edition)', '')} (English Edition)",
        "price": price,
        "net": nets,
        "category": L.get("category_ko") if lang == "ko" else L.get("category_en"),
        "tags": L.get("keywords_ko") if lang == "ko" else L.get("keywords_en"),
        "files": files if not planned else [],
        "cover": book.get("cover") if not planned else None,
        "ai_disclosure": book.get("ai_disclosure_ko") if lang == "ko" else book.get("ai_disclosure_en"),
        "pd_statement": book.get("pd_statement_ko") if lang == "ko" else book.get("pd_statement_en"),
        "store_rules": store_specific_rules(store),
        "market_variants": queue_item.get("market_variants", []),
        "checklist": [
            "표지 이미지 업로드" if not planned else "영문판 표지·원고 확보",
            "본문 파일 업로드 (PDF)" if not planned else "영문판 PDF/EPUB·MP3 확보",
            "제목·소개·카테고리·태그 붙여넣기",
            f"가격 {price['amount']} {price['currency']} 설정",
            "AI 보조 번역 고지·퍼블릭 도메인 안내 포함 확인",
            "심사·게시 완료 후 live_url·platform_product_id 를 upload-queue.json 에 기록",
            "업로드 전 daily_upload_cap·쿨다운 하드가드 확인 (upload_dispatcher.py)",
        ],
        "guard": {
            "effective_daily_cap": store.get("daily_upload_cap_effective"),
            "cooldown_minutes": store.get("upload_cooldown_minutes"),
            "bulk_risk": store.get("bulk_risk"),
            "cap_verification": store.get("cap_verification"),
            "product_limit": store.get("product_limit"),
        },
    }
    if planned:
        channel["listing_card_md"] = (
            f"# {store['name']} — 업로드 준비 카드 (파일 확보 후 확정)\n\n"
            f"- 도서: {book['title_kr']} / {book['title_en']}\n"
            f"- 상태: **파일 미확보 (waiting_asset)** — {edition.get('note','')}\n"
            f"- 예정가: {price['amount']} {price['currency']} · 예상 실수령 {nets.get('gate_net_krw','-')}원\n"
            f"- 업로드 모드: {queue_item['upload_mode']} ({queue_item['queue_state']})\n"
            f"- 판매처 규칙: {store_specific_rules(store)}\n"
            f"- 체크리스트:\n" + "\n".join(f"  - [ ] {c}" for c in channel["checklist"]) + "\n"
        )
        return channel

    parts = [
        f"# {store['name']} 등록 카드 — {book['title_kr']}",
        "",
        "## 제목",
        title,
        "",
        "## 가격",
        f"{price['amount']} {price['currency']} (예상 실수령 {nets.get('gate_net_krw','-')}원 / 하한 1,000원)",
        "",
        "## 카테고리",
        channel["category"] or "",
        "",
        "## 태그",
        ", ".join(channel["tags"] or []),
        "",
        "## 본문 파일",
        ", ".join(f"{f['name']} ({f['bytes']:,} B)" for f in files),
        "",
        "## 표지",
        str(book.get("cover")),
        "",
        "## 판매처 규칙",
        store_specific_rules(store),
        "",
        "## 체크리스트",
    ]
    parts += [f"- [ ] {c}" for c in channel["checklist"]]
    channel["listing_card_md"] = "\n".join(parts).strip() + "\n"
    return channel


def build_listings_docs(stores, catalog, queue):
    store_by_id = {s["id"]: s for s in stores["stores"]}
    os.makedirs(LISTINGS_DIR, exist_ok=True)
    index = {"schema": 1, "generated_at": now_iso(), "books": []}
    for book in catalog.get("acquired_books", []):
        qitems = [it for it in queue["items"] if it["book_id"] == book["book_id"]]
        if not qitems:
            continue
        ed_by_id = {e["edition_id"]: e for e in book.get("editions", [])}
        channels = {}
        for it in qitems:
            s = store_by_id[it["store_id"]]
            ed = ed_by_id[it["edition_id"]]
            prev = channels.get(s["id"])
            ch = build_listing_channel(book, s, ed, it)
            if prev and prev.get("copy_ready") and not ch.get("copy_ready"):
                prev["market_variants"] = sorted(set(prev.get("market_variants", [])) | set(ch.get("market_variants", [])))
                continue
            channels[s["id"]] = ch
        # 도서 소개 본문은 언어별 1회만 저장 (10,000권 확장 시 파일 크기 절감 — 채널별 중복 0)
        descriptions = {"ko": build_description_md(book, None, "ko"), "en": build_description_md(book, None, "en")}
        doc = {
            "schema": 1,
            "generated_at": now_iso(),
            "book_id": book["book_id"],
            "title_kr": book["title_kr"],
            "publisher_brand": book.get("publisher_brand", "해봄"),
            "review_status": book.get("review_status"),
            "channel_count": len(channels),
            "descriptions": descriptions,
            "copy_note": "복붙 블록 = channel.listing_card_md + descriptions[channel.description_ref] (books.html 가 자동 결합, upload_dispatcher.py 는 md_to_html 로 변환).",
            "channels": channels,
        }
        write_json_stable(os.path.join(LISTINGS_DIR, f"{book['book_id']}.json"), doc)
        index["books"].append({
            "book_id": book["book_id"], "title_kr": book["title_kr"],
            "file": f"data/book-distribution/listings/{book['book_id']}.json",
            "stores": sorted(channels.keys()), "count": len(channels),
        })
    valid = {b["book_id"] for b in catalog.get("acquired_books", [])}
    for fn in os.listdir(LISTINGS_DIR):
        if fn.endswith(".json") and fn != "index.json" and fn[:-5] not in valid:
            os.remove(os.path.join(LISTINGS_DIR, fn))
    write_json_stable(os.path.join(LISTINGS_DIR, "index.json"), index)
    return index


# ── 샤딩 (10,000권+ 확장) ────────────────────────────────────────────────────
CATALOG_SHARD_SIZE = 10  # 현재 100권 = 배치 10개 × 10권. 10,000권이면 같은 규칙으로 100권/샤드 100개(README 참조).


def build_shards_doc(catalog):
    os.makedirs(CATALOG_DIR, exist_ok=True)
    books = catalog.get("books", [])
    shards = []
    for i in range(0, len(books), CATALOG_SHARD_SIZE):
        chunk = books[i:i + CATALOG_SHARD_SIZE]
        batch = chunk[0]["batch"]
        fn = f"batch_{chunk[0]['batch_no']:02d}.json"
        path = os.path.join(CATALOG_DIR, fn)
        doc = {"schema": 1, "generated_at": now_iso(), "batch": batch, "count": len(chunk), "books": chunk}
        write_json_stable(path, doc)
        shards.append({
            "batch": batch, "file": f"data/book-distribution/catalog/{fn}", "count": len(chunk),
            "vols": f"{chunk[0]['vol_no']}~{chunk[-1]['vol_no']}", "bytes": os.path.getsize(path),
        })
    index = {
        "schema": 1,
        "generated_at": now_iso(),
        "total": len(books),
        "shard_size": CATALOG_SHARD_SIZE,
        "shards": shards,
        "acquired": catalog.get("acquired_index", []),
        "scale_rule": {
            "now": f"{len(books)}권 → 샤드 {len(shards)}개 (권당 배치 10권, 각 ≈10KB)",
            "at_10000": "10,000권 → 샤드 100개(100권/샤드, 각 ≈80~100KB) + index.json(≈25KB). books.html 은 배치 선택 시 해당 샤드 1개만 지연 로드.",
            "rule": "catalog.json 이 카탈로그 인덱스(요약)로 전환되면 books 대신 shards[] 를 읽는다. load_catalog_books() 가 두 형태 모두 지원.",
        },
    }
    write_json_stable(os.path.join(CATALOG_DIR, "index.json"), index)
    return index


def load_catalog_books(catalog):
    """catalog.json 이 books 를 직접 담거나(현재), shards[] 인덱스면 샤드를 합쳐 읽는다."""
    if catalog.get("books"):
        return catalog["books"]
    books = []
    for sh in catalog.get("shards", []):
        rel = sh["file"].replace("data/book-distribution/", "")
        doc = load_json(os.path.join(DIST, rel))
        books.extend(doc.get("books", []))
    return books


# ── 검증 ───────────────────────────────────────────────────────────────────
def verify_all(strict_html=True):
    errors, warnings = [], []

    def err(msg):
        errors.append(msg)

    def warn(msg):
        warnings.append(msg)

    # stores
    try:
        stores = load_json(STORES_FILE)
    except Exception as e:
        return {"ok": False, "errors": [f"stores.json 로드 실패: {e}"], "warnings": []}
    slist = stores.get("stores", [])
    if stores.get("schema") != 1:
        err("stores: schema != 1")
    if len(slist) < 175:
        err(f"stores: 기대 175곳 이상(기존 85 + 192곳 병합 90), 실제 {len(slist)}")
    if stores.get("source", {}).get("pack_rows") != 84:
        err("stores: pack_rows != 84")
    ids = [s.get("id") for s in slist]
    if len(set(ids)) != len(ids):
        err("stores: 중복 id")
    for s in slist:
        for k in ("id", "name", "region", "region_group", "formats", "official_url", "status", "bulk_risk",
                  "daily_upload_cap", "daily_upload_cap_effective", "verification_checklist",
                  "last_verified_at", "status_reason"):
            if k not in s:
                err(f"stores[{s.get('id')}]: 필수 키 누락 {k}")
        if s.get("status") not in STORE_STATUSES:
            err(f"stores[{s.get('id')}]: 알 수 없는 status {s.get('status')}")
        if s.get("bulk_risk") not in BULK_RISKS:
            err(f"stores[{s.get('id')}]: bulk_risk {s.get('bulk_risk')}")
        if s.get("pd_policy") not in ("allowed", "conditional", "allowed_direct_only", "unverified", "prohibited", "suspended"):
            err(f"stores[{s.get('id')}]: pd_policy {s.get('pd_policy')}")
        if s.get("api_kind") not in API_KINDS:
            err(f"stores[{s.get('id')}]: api_kind {s.get('api_kind')}")
        exp_kind = ("pod_order_api" if s.get("id") in POD_ORDER_API_STORES
                    else API_SPECIAL_STORES.get(s.get("id")))
        if exp_kind and s.get("api_kind") != exp_kind:
            err(f"stores[{s.get('id')}]: api_kind 기대 {exp_kind}, 실제 {s.get('api_kind')}")
        if s.get("status") == "needs_verification" and s.get("daily_upload_cap") not in (None, 0):
            err(f"stores[{s.get('id')}]: needs_verification 인데 업로드 상한 설정")
        if s.get("id") == "lulu":
            if not s.get("direct_sale_only") or "Retail Distribution" not in " ".join(s.get("blocked_features", [])):
                err("stores[lulu]: 직판 전용·Retail Distribution 금지 플래그 누락")
            if s.get("status") != "live_ready" or s.get("pd_policy") != "allowed_direct_only":
                err("stores[lulu]: 상태/PD 정책 불일치")
        if s.get("id") in ("payhip", "kofi", "gumroad") and "product_limit" not in s:
            err(f"stores[{s.get('id')}]: product_limit 누락")
        chk = s.get("verification_checklist") or {}
        if tuple(chk.keys()) != CHECKLIST_KEYS:
            err(f"stores[{s.get('id')}]: verification_checklist 7항목 불일치 {list(chk.keys())}")
        if chk.get("account_ban_risk") not in BULK_RISKS:
            err(f"stores[{s.get('id')}]: checklist.account_ban_risk {chk.get('account_ban_risk')}")
        if s.get("status") == "forbidden":
            if s.get("bulk_risk") != "forbidden" or s.get("daily_upload_cap") != 0:
                err(f"stores[{s['id']}]: forbidden 인데 하드가드 미설정")
        if s.get("status") in ("live_ready", "needs_1time_action"):
            if not isinstance(s.get("daily_upload_cap_effective"), int) or s["daily_upload_cap_effective"] < 0:
                err(f"stores[{s['id']}]: daily_upload_cap_effective 누락")
            if not isinstance(s.get("upload_cooldown_minutes"), int) or s["upload_cooldown_minutes"] <= 0:
                err(f"stores[{s['id']}]: upload_cooldown_minutes 누락")
            if s.get("daily_upload_cap") is None and "검증 필요" not in str(s.get("cap_verification", "")):
                err(f"stores[{s['id']}]: 미확인 상한인데 '검증 필요' 표기 없음")
            if s.get("bulk_risk") == "forbidden":
                err(f"stores[{s['id']}]: 업로드 대상인데 bulk_risk=forbidden")
    live = {s["id"] for s in slist if s.get("status") == "live_ready"}
    if EXPECTED_LIVE - live:
        err(f"stores: live_ready 필수 {len(EXPECTED_LIVE)}곳 누락 {sorted(EXPECTED_LIVE - live)}")
    forb = {s["id"] for s in slist if s.get("status") == "forbidden"}
    if EXPECTED_FORBIDDEN - forb:
        err(f"stores: forbidden 필수 7곳 누락 {sorted(EXPECTED_FORBIDDEN - forb)}")
    orig = {s["id"] for s in slist if s.get("status") == "original_only"}
    if EXPECTED_ORIGINAL_ONLY - orig:
        err(f"stores: original_only 필수 누락 {sorted(EXPECTED_ORIGINAL_ONLY - orig)}")
    acc = {s.get("account_group") for s in slist if s.get("status") == "needs_1time_action"}
    if EXPECTED_NEEDS_ACCOUNTS - acc:
        err(f"stores: needs_1time_action 필수 계정 누락 {sorted(EXPECTED_NEEDS_ACCOUNTS - acc)}")
    bc = dict(Counter(s.get("status") for s in slist))
    if bc != stores.get("counts", {}).get("by_status"):
        err("stores: counts.by_status 불일치")
    if "wewinjps" in json.dumps({k: v for k, v in stores.items() if k != "stores"}, ensure_ascii=False).lower():
        warn("stores 메타에 wewinjps 문자열 존재(공개 GitHub 핸들)")

    # catalog
    try:
        catalog = load_json(CATALOG_FILE)
    except Exception as e:
        return {"ok": False, "errors": [f"catalog.json 로드 실패: {e}"], "warnings": warnings}
    books = catalog.get("books", [])
    if len(books) != 100:
        err(f"catalog: 기대 100권, 실제 {len(books)}")
    vols = [b.get("vol_no") for b in books]
    if vols != [f"#{i:03d}" for i in range(1, 101)]:
        err("catalog: vol_no #001~#100 순서 불일치")
    for b in books:
        if int(b.get("death_year", 9999)) > 1954:
            err(f"catalog[{b.get('vol_no')}]: death_year > 1954")
        if int(b.get("est_pages_a5", 0)) < 100:
            err(f"catalog[{b.get('vol_no')}]: est_pages_a5 < 100")
        if "price" not in b or "tier" not in b:
            err(f"catalog[{b.get('vol_no')}]: 차등가격 누락")
    flags = catalog.get("flags", {})
    if sorted(flags.get("us_95_year_rule_check", [])) != ["#062", "#091", "#092"]:
        err("catalog: US 95년 룰 플래그 #062/#091/#092 누락")
    if sorted(flags.get("o_henry_overlap_review", [])) != ["#021", "#022", "#023", "#024", "#025"]:
        err("catalog: 오 헨리 중복 플래그 #021~#025 누락")
    for b in books:
        if b["vol_no"] in ("#062", "#091", "#092") and "us_95_year_rule_check" not in b.get("flags", []):
            err(f"catalog[{b['vol_no']}]: us_95_year_rule_check 플래그 없음")
        if b["vol_no"] in ("#021", "#022", "#023", "#024", "#025") and "o_henry_overlap_review" not in b.get("flags", []):
            err(f"catalog[{b['vol_no']}]: o_henry_overlap_review 플래그 없음")

    # acquired
    acqs = catalog.get("acquired_books", [])
    if not acqs:
        err("catalog: acquired_books 비어 있음")
    acq_ids = set()
    for b in acqs:
        acq_ids.add(b.get("book_id"))
        if not b.get("ai_disclosure_ko") or not b.get("pd_statement_ko"):
            err(f"acquired[{b.get('book_id')}]: AI 고지/PD 안내 누락")
        if b.get("is_pd") and not (0 < int(b.get("death_year", 9999)) <= 1954):
            err(f"acquired[{b.get('book_id')}]: PD death_year 검증 실패")
        fpath = os.path.join(ACQUIRED_DIR, f"{b.get('book_id')}.json")
        if not os.path.exists(fpath):
            err(f"acquired: 파일 없음 {fpath}")
        else:
            if load_json(fpath) != b:
                err(f"acquired[{b.get('book_id')}]: catalog.json 레코드와 acquired 파일 불일치")
    v1 = next((b for b in acqs if b.get("book_id") == "vol001-o-henry"), None)
    if not v1:
        err("acquired: vol001-o-henry 없음")
    else:
        if v1.get("pages") != 132 or abs(v1.get("price", {}).get("krw", 0) - 4900) > 0 or abs(v1.get("price", {}).get("usd", 0) - 3.99) > 1e-6:
            err("acquired[vol001-o-henry]: 132쪽·4,900원·$3.99 불일치")
        # v2 수정본 검수 PASS(2026-12-29): p.5 차례 점선·p.132 판권지 수정 확인
        if v1.get("review_status") != "passed":
            err("acquired[vol001-o-henry]: review_status 는 passed 여야 함 (v2 검수 PASS)")
        if v1.get("review_issues"):
            err(f"acquired[vol001-o-henry]: review_issues 는 비어 있어야 함 {v1.get('review_issues')}")
        v1_pdf = next((f for f in v1.get("files", []) if f.get("kind") == "pdf"), None)
        if not v1_pdf:
            err("acquired[vol001-o-henry]: PDF 파일 레코드 없음")
        else:
            if v1_pdf.get("bytes") != 2069346 or v1_pdf.get("sha256") != "5a9267070a00edf31f0882d901b5b6b67063b98e58dbf458a5802be145aae668":
                err("acquired[vol001-o-henry]: v2 PDF bytes/sha256 불일치")
            if "v2-fixed" not in str(v1_pdf.get("workspace_path", "")):
                err("acquired[vol001-o-henry]: v2 PDF workspace_path 불일치")
        v1_ed = next((e for e in v1.get("editions", []) if e.get("edition_id") == "vol001-o-henry-ko"), None)
        if not v1_ed or v1_ed.get("status") != "ready":
            err("acquired[vol001-o-henry]: 국문판 edition status 는 ready 여야 함")
        for f in v1.get("files", []):
            if not re.fullmatch(r"[0-9a-f]{64}", f.get("sha256", "")):
                err(f"acquired[vol001]: sha256 형식 오류 {f.get('name')}")
            if f.get("public_path"):
                err(f"acquired[vol001]: 상품 파일이 public_path 로 노출됨 {f.get('name')}")

    # 2026-12-29 제미나이 제출 vol002~vol010 — 실측 검수 결과 고정
    acq_by_id = {b.get("book_id"): b for b in acqs}
    ws_root_chk = os.path.dirname(os.path.dirname(HERE))
    for bid, ex in NEW_ACQUIRED_20261229.items():
        b = acq_by_id.get(bid)
        if not b:
            err(f"acquired: {bid} 없음")
            continue
        if b.get("pages") != ex["pages"]:
            err(f"acquired[{bid}]: pages {b.get('pages')} != {ex['pages']}")
        pr = b.get("price", {})
        if abs(pr.get("krw", 0) - ex["krw"]) > 0 or abs(pr.get("usd", 0) - ex["usd"]) > 1e-6:
            err(f"acquired[{bid}]: 가격 {pr.get('krw')}원/${pr.get('usd')} != {ex['krw']}원/${ex['usd']}")
        if b.get("review_status") != ex["review_status"]:
            err(f"acquired[{bid}]: review_status {b.get('review_status')} != {ex['review_status']}")
        pdf = next((f for f in b.get("files", []) if f.get("kind") == "pdf"), None)
        if not pdf:
            err(f"acquired[{bid}]: PDF 레코드 없음")
        else:
            if pdf.get("bytes") != ex["pdf_bytes"] or pdf.get("sha256") != ex["pdf_sha256"]:
                err(f"acquired[{bid}]: PDF bytes/sha256 실측 불일치")
            fp = os.path.join(ws_root_chk, str(pdf.get("workspace_path", "")))
            if not os.path.exists(fp):
                err(f"acquired[{bid}]: PDF 파일 없음 {fp}")
            elif os.path.getsize(fp) != ex["pdf_bytes"]:
                err(f"acquired[{bid}]: PDF 실제 크기 불일치")
        if ex["review_status"] == "passed":
            if b.get("review_issues"):
                err(f"acquired[{bid}]: passed 인데 review_issues 존재")
            ko_ed = next((e for e in b.get("editions", []) if e.get("edition_id") == f"{bid}-ko"), None)
            if not ko_ed or ko_ed.get("status") != "ready":
                err(f"acquired[{bid}]: 국문판 edition status 는 ready 여야 함")
        else:
            if not b.get("review_issues"):
                err(f"acquired[{bid}]: fix_needed 인데 review_issues 비어 있음")
            ko_ed = next((e for e in b.get("editions", []) if e.get("edition_id") == f"{bid}-ko"), None)
            if not ko_ed or ko_ed.get("status") != "fix_needed":
                err(f"acquired[{bid}]: 국문판 edition status 는 fix_needed 여야 함")
        if not b.get("pd_notes"):
            err(f"acquired[{bid}]: pd_notes(KR/US 판권 메모) 누락")
        for f in b.get("files", []):
            if not re.fullmatch(r"[0-9a-f]{64}", f.get("sha256", "")):
                err(f"acquired[{bid}]: sha256 형식 오류 {f.get('name')}")
            if f.get("public_path"):
                err(f"acquired[{bid}]: 상품 파일이 public_path 로 노출됨 {f.get('name')}")

    # shards
    idx_path = os.path.join(CATALOG_DIR, "index.json")
    if not os.path.exists(idx_path):
        err("catalog/index.json 없음")
    else:
        cidx = load_json(idx_path)
        merged = []
        for sh in cidx.get("shards", []):
            rel = sh["file"].replace("data/book-distribution/", "")
            sp = os.path.join(DIST, rel)
            if not os.path.exists(sp):
                err(f"catalog shard 없음 {rel}")
                continue
            sd = load_json(sp)
            if sd.get("count") != len(sd.get("books", [])):
                err(f"catalog shard count 불일치 {rel}")
            merged.extend(sd.get("books", []))
        if merged != books:
            err("catalog: 샤드 합계가 catalog.json books 와 불일치")
        if cidx.get("total") != len(books):
            err("catalog/index.json total 불일치")

    # queue
    try:
        queue = load_json(QUEUE_FILE)
    except Exception as e:
        return {"ok": False, "errors": errors + [f"upload-queue.json 로드 실패: {e}"], "warnings": warnings}
    store_by_id = {s["id"]: s for s in slist}
    items = queue.get("items", [])
    seen_ids = set()
    for it in items:
        iid = it.get("id")
        if iid in seen_ids:
            err(f"queue: 중복 id {iid}")
        seen_ids.add(iid)
        for k in ("book_id", "edition_id", "store_id", "upload_mode", "queue_state", "last_attempt_at",
                  "live_url", "platform_product_id", "price", "net", "hard_gate", "listing_ref", "blockers"):
            if k not in it:
                err(f"queue[{iid}]: 필수 키 누락 {k}")
        if it.get("upload_mode") not in UPLOAD_MODES:
            err(f"queue[{iid}]: upload_mode {it.get('upload_mode')}")
        if it.get("queue_state") not in QUEUE_STATES:
            err(f"queue[{iid}]: queue_state {it.get('queue_state')}")
        s = store_by_id.get(it.get("store_id"))
        if not s:
            err(f"queue[{iid}]: 알 수 없는 store_id")
            continue
        if s["status"] not in ("live_ready", "needs_1time_action"):
            err(f"queue[{iid}]: 금지/차단/비대상 채널 혼입 ({s['id']} status={s['status']})")
        if s["status"] == "forbidden" or s.get("bulk_risk") == "forbidden":
            err(f"queue[{iid}]: forbidden 채널 하드게이트 뚫림 ({s['id']})")
        if not s.get("pd_allowed"):
            err(f"queue[{iid}]: PD 불가 채널 혼입 ({s['id']})")
        if it.get("upload_mode") != upload_mode_for(s):
            err(f"queue[{iid}]: upload_mode 가 판매처와 불일치")
        if it.get("queue_state") == "uploaded":
            if not it.get("live_url") or not it.get("platform_product_id"):
                err(f"queue[{iid}]: uploaded 인데 live_url/platform_product_id 없음 (허위 실적 금지)")
        if it.get("queue_state") == "submitted_review":
            if not it.get("last_attempt_at"):
                err(f"queue[{iid}]: submitted_review 인데 last_attempt_at 없음 (심사 제출 시각 필수)")
            if it.get("live_url") or it.get("platform_product_id"):
                err(f"queue[{iid}]: submitted_review 인데 live_url/platform_product_id 있음 (공개 판매는 uploaded)")
        if it.get("live_url") and not it.get("platform_product_id"):
            err(f"queue[{iid}]: live_url 만 있고 product_id 없음")
        if it.get("platform_product_id") and not it.get("live_url"):
            err(f"queue[{iid}]: product_id 만 있고 live_url 없음")
        net = it.get("net") or {}
        if net.get("gate_net_krw") is None or net.get("gate_net_krw") < MIN_NET_KRW:
            err(f"queue[{iid}]: 실수령 하한 미달 ({net.get('gate_net_krw')})")
        p = it.get("price") or {}
        if p.get("currency") not in ("KRW", "USD") or not p.get("amount") or p["amount"] <= 0:
            err(f"queue[{iid}]: 가격 오류")
        if it.get("language") not in ("ko", "en"):
            err(f"queue[{iid}]: language {it.get('language')}")
        if it.get("book_id") not in acq_ids:
            err(f"queue[{iid}]: 미확보 책 {it.get('book_id')}")
        if not it.get("listing_ref"):
            err(f"queue[{iid}]: listing_ref 없음")
    if not items:
        err("queue: items 비어 있음")
    v1_items = [it for it in items if it.get("book_id") == "vol001-o-henry"]
    v1_live = sorted(it["store_id"] for it in v1_items if store_by_id.get(it["store_id"], {}).get("status") == "live_ready")
    if not {"bookk", "ctee", "gumroad", "jakkawa", "kofi", "payhip"} <= set(v1_live):
        err(f"queue: vol001 LIVE_READY 필수 6곳 누락 {v1_live}")
    if any(it["store_id"] == "spotify-for-authors" for it in v1_items):
        err("queue: Spotify for Authors(PD 정책 미확인)가 PD 도서 큐에 들어옴")
    if any(it["upload_mode"] == "blocked" for it in items):
        err("queue: blocked 항목이 큐에 있음")
    q_counts = queue.get("counts", {})
    if q_counts.get("total") != len(items):
        err("queue: counts.total 불일치")
    by_mode = dict(Counter(it["upload_mode"] for it in items))
    if q_counts.get("by_upload_mode") != {m: by_mode.get(m, 0) for m in UPLOAD_MODES}:
        err("queue: by_upload_mode 불일치")
    if q_counts.get("uploaded") != sum(1 for it in items if it.get("queue_state") == "uploaded"):
        err("queue: counts.uploaded 불일치")
    # ready_for_next_day 항목은 다음 가능 시각·순번·예약 날짜가 있어야 하고, 미통과 도서는 절대 올라가면 안 된다
    for it in items:
        if it.get("queue_state") == "ready_for_next_day":
            if not it.get("next_available_at") or not it.get("scheduled_for") or not it.get("next_day_order"):
                err(f"queue[{it.get('id')}]: ready_for_next_day 인데 next_available_at/scheduled_for/next_day_order 누락")
            if it.get("upload_mode") != "api_ready":
                err(f"queue[{it.get('id')}]: ready_for_next_day 는 api_ready 항목만")
        if it.get("queue_state") in ("uploaded", "ready_for_api", "ready_for_next_day", "queued_browser"):
            bk = {b.get("book_id"): b for b in acqs}.get(it.get("book_id"))
            if bk and bk.get("review_status") != "passed":
                err(f"queue[{it.get('id')}]: 검수 미통과 도서가 업로드 가능 상태({it.get('queue_state')})로 큐에 있음")

    # listings
    lindex_path = os.path.join(LISTINGS_DIR, "index.json")
    listing_texts = []
    if not os.path.exists(lindex_path):
        err("listings/index.json 없음")
    else:
        lindex = load_json(lindex_path)
        for it in items:
            lid = it["book_id"]
            lp = os.path.join(LISTINGS_DIR, f"{lid}.json")
            if not os.path.exists(lp):
                err(f"listings: {lid}.json 없음")
                continue
            ldoc = load_json(lp)
            ch = ldoc.get("channels", {}).get(it["store_id"])
            if not ch:
                err(f"listings[{lid}]: 채널 {it['store_id']} 없음")
                continue
            if not ch.get("ai_disclosure") or not ch.get("pd_statement") or not ch.get("checklist"):
                err(f"listings[{lid}.{it['store_id']}]: AI고지/PD안내/체크리스트 누락")
            if not ch.get("listing_card_md"):
                err(f"listings[{lid}.{it['store_id']}]: listing_card_md 없음")
            if ch.get("copy_ready"):
                ref = ch.get("description_ref")
                if not ref or not (ldoc.get("descriptions") or {}).get(ref):
                    err(f"listings[{lid}.{it['store_id']}]: descriptions[{ref}] 없음")
            if not ch.get("guard", {}).get("effective_daily_cap") and ch.get("guard", {}).get("effective_daily_cap") != 0:
                err(f"listings[{lid}.{it['store_id']}]: guard.effective_daily_cap 누락")
            listing_texts.append((f"listings/{lid}.json#{it['store_id']}", json.dumps(ch, ensure_ascii=False)))
    for label, text in listing_texts:
        for h in scan_forbidden_terms(text, label):
            err(f"listings: 금지 브랜드 혼입 {label} → {h['match']}")

    # discovery
    try:
        disc = load_json(DISCOVERY_FILE)
        for c in disc.get("candidates", []):
            if c.get("status") not in ("needs_verification", "verified_zero_cost", "excluded"):
                err(f"discovery[{c.get('id')}]: status {c.get('status')}")
            if not c.get("next_step"):
                err(f"discovery[{c.get('id')}]: next_step 없음")
        if not isinstance(disc.get("checklist_7"), list) or len(disc.get("checklist_7", [])) != 7:
            err("discovery: checklist_7 은 7항목")
    except Exception as e:
        err(f"discovery 로드 실패: {e}")

    # merge-192 audit (192곳 병합 감사 리포트)
    if os.path.exists(AUDIT_FILE):
        try:
            au = load_json(AUDIT_FILE)
            su = au.get("summary", {})
            sids = {s["id"] for s in slist}
            if su.get("platforms_processed") != 192:
                err(f"audit: platforms_processed {su.get('platforms_processed')} != 192")
            parts = (su.get("matched_existing_rows", 0) + su.get("deduped_internal_rows", 0)
                     + su.get("new_unique_added", 0))
            if parts != 192:
                err(f"audit: matched+deduped+new = {parts} != 192")
            if su.get("total_after_merge", 0) > len(slist):
                err(f"audit: total_after_merge {su.get('total_after_merge')} > stores {len(slist)}")
            if su.get("forbidden_after") != 7 and len(slist) == su.get("total_after_merge"):
                err(f"audit: forbidden_after {su.get('forbidden_after')} != 7")
            if su.get("forbidden_after", 0) > bc.get("forbidden", 0):
                err(f"audit: forbidden_after {su.get('forbidden_after')} > 현재 forbidden {bc.get('forbidden', 0)}")
            if len(slist) == su.get("total_after_merge") and su.get("status_after_merge") != bc:
                err("audit: status_after_merge 불일치")
            pids = [x.get("platform_id") for k in ("matched_existing", "deduped_internal") for x in au.get(k, [])]
            pids += [x.get("platform_id") for k in ("added_forbidden", "added_blocked_or_paid", "added_via_aggregator",
                                                     "added_new_free_candidates", "added_market_variants") for x in au.get(k, [])]
            if len(pids) != 192 or len(set(pids)) != 192:
                err(f"audit: 플랫폼 192곳 배정이 중복/누락 (rows={len(pids)}, unique={len(set(pids))})")
            for k in ("added_forbidden", "added_blocked_or_paid", "added_via_aggregator",
                      "added_new_free_candidates", "added_market_variants"):
                for x in au.get(k, []):
                    if x.get("store_id") not in sids:
                        err(f"audit: {k} store_id {x.get('store_id')} 가 stores.json에 없음")
            for d in au.get("deduped_internal", []):
                if d.get("duplicate_of") not in sids:
                    err(f"audit: duplicate_of {d.get('duplicate_of')} 없음")
            ic = au.get("integrity_checks", {})
            for k, v in ic.items():
                if v is not True:
                    err(f"audit: integrity_check {k} != true")
            if not au.get("corrections_vs_gemini"):
                err("audit: corrections_vs_gemini 비어 있음")
        except Exception as e:
            err(f"audit 로드/검증 실패: {e}")
    else:
        err("merge-192-audit.json 없음")

    # price-check
    if not os.path.exists(PRICE_CHECK_FILE):
        err("price-check.json 없음")
    else:
        pc = load_json(PRICE_CHECK_FILE)
        if not pc.get("all_pass"):
            err("price-check: all_pass != true")
        for b in pc.get("books", []):
            for ch in b.get("channels", []):
                if not ch.get("passes"):
                    err(f"price-check[{b.get('book_id')}.{ch.get('store_id')}]: 1,000원 하한 미달")

    # PII / secret / forbidden term scan of public artifacts
    public_files = [STORES_FILE, CATALOG_FILE, QUEUE_FILE, DISCOVERY_FILE, SUMMARY_FILE,
                    PRICE_CHECK_FILE, VERIFY_FILE, README_DIST, AUDIT_FILE]
    for root, _dirs, files in os.walk(CATALOG_DIR):
        public_files += [os.path.join(root, f) for f in files if f.endswith(".json")]
    for root, _dirs, files in os.walk(ACQUIRED_DIR):
        public_files += [os.path.join(root, f) for f in files if f.endswith(".json")]
    for root, _dirs, files in os.walk(LISTINGS_DIR):
        public_files += [os.path.join(root, f) for f in files if f.endswith(".json")]
    if os.path.exists(BOOKS_HTML):
        public_files.append(BOOKS_HTML)
    for p in public_files:
        if not os.path.exists(p):
            continue
        try:
            txt = open(p, encoding="utf-8").read()
        except Exception:
            continue
        rel = os.path.relpath(p, HERE)
        for h in scan_pii(txt, rel):
            err(f"PII/비밀값 검출 {rel}: {h['kind']} '{h['match']}' ({h['context']})")

    # books.html markers (brief)
    if strict_html:
        if not os.path.exists(BOOKS_HTML):
            err("books.html 없음")
        else:
            html = open(BOOKS_HTML, encoding="utf-8").read()
            for marker in ("제미나이", "피클", "세계 K2", "하드게이트", "data/book-distribution/summary.json",
                           "입점 판매처", "책 카탈로그", "업로드 대기열", "신규 판매처 확장",
                           "자동 API 가능", "브라우저 업로드 대기", "1회 인증 필요"):
                if marker not in html:
                    err(f"books.html: 필수 표기 누락 '{marker}'")

    # summary consistency
    if os.path.exists(SUMMARY_FILE):
        sm = load_json(SUMMARY_FILE)
        k = sm.get("kpi", {})
        if k.get("storefronts_total") != len(slist):
            err("summary: kpi.storefronts_total 불일치")
        if k.get("catalog_master") != len(books):
            err("summary: kpi.catalog_master 불일치")
        if k.get("acquired_books") != len(acqs):
            err("summary: kpi.acquired_books 불일치")
        if k.get("upload_queue_total") != len(items):
            err("summary: kpi.upload_queue_total 불일치")
        if len(sm.get("division_of_labor", [])) != 3:
            err("summary: division_of_labor 는 3분업 3항목")
    else:
        warn("summary.json 없음 — --stats 먼저 실행 권장")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checked": {
            "stores": len(slist), "catalog_books": len(books), "acquired_books": len(acqs),
            "queue_items": len(items), "listings_channels": len(listing_texts),
            "public_files_scanned": sum(1 for p in public_files if os.path.exists(p)),
        },
        "at": now_iso(),
    }


# ── 요약 통계 ───────────────────────────────────────────────────────────────
def build_summary(stores, catalog, queue, discovery):
    slist = stores["stores"]
    books = catalog.get("books", [])
    acqs = catalog.get("acquired_books", [])
    items = queue.get("items", [])
    by_status = dict(Counter(s["status"] for s in slist))
    by_region = dict(Counter(s["region"] for s in slist))
    needs_rows = sum(1 for s in slist if s["status"] == "needs_1time_action")
    needs_acc = len({s["account_group"] for s in slist if s["status"] == "needs_1time_action"})
    q_by_mode = dict(Counter(it["upload_mode"] for it in items))
    q_by_state = dict(Counter(it["queue_state"] for it in items))
    uploaded = sum(1 for it in items if it["queue_state"] == "uploaded")
    tier_counts = dict(Counter(b["tier"] for b in books))
    api_ready_stores = [s["id"] for s in slist if s["status"] == "live_ready" and s["id"] in API_CAPABLE_STORES]
    summary = {
        "schema": 1,
        "generated_at": now_iso(),
        "updated_at_kst": now_kst().strftime("%Y-%m-%d %H:%M KST"),
        "app": "세계 (글로벌클리너) — K2 도서 판매처·입점 전담 파이프",
        "public_url": KBASE + "books.html",
        "division_of_labor": [
            {"who": "제미나이", "role": "책 제작",
             "desc": "원고·번역·PDF/EPUB·표지·오디오북 제작 → 인테이크 JSON으로 전달 (--ingest 1줄 등록)"},
            {"who": "피클", "role": "전 세계 판매처 계속 연결·개통·신규 발굴",
             "desc": f"{len(slist)}곳 DB 갱신(192곳 병합 포함), W-8BEN 등 1회 인증 안내, 신규 0원 판매처 발굴 → 7항목 검증 후 --add-store 편입"},
            {"who": "세계 K2 앱", "role": "각 사이트 업로드 실행·큐 관리·결과 추적",
             "desc": "scripts/upload_dispatcher.py + upload-queue.json + books.html — 상한·쿨다운 하드가드로 계정 정지 0건 유지"},
        ],
        "hard_gate": {
            "status": "ON",
            "rules": [
                "AI·저작권(PD) 게이트", "실수령 1,000원+ 하한", "금지 브랜드 하드차단",
                "PII·비밀값 0건", "daily_upload_cap·쿨다운·bulk_risk 하드가드", "허위 실적 0건(live_url+product_id 필수)",
            ],
        },
        "kpi": {
            "acquired_books": len(acqs),
            "catalog_master": len(books),
            "storefronts_total": len(slist),
            "live_storefronts": by_status.get("live_ready", 0),
            "needs_1time_action_accounts": needs_acc,
            "needs_1time_action_storefronts": needs_rows,
            "upload_queue_total": len(items),
            "upload_queue_uploaded": uploaded,
            "upload_queue_not_uploaded": len(items) - uploaded,
            "forbidden_hard_blocked": by_status.get("forbidden", 0),
            "blocked_or_paid": by_status.get("blocked_or_paid", 0),
            "original_only": by_status.get("original_only", 0),
            "via_aggregator": by_status.get("via_aggregator", 0),
            "not_started": by_status.get("not_started", 0),
            "needs_verification": by_status.get("needs_verification", 0),
            "merged_from_192": stores.get("counts", {}).get("merged_from_192", 0),
            "ebook_upload_api_stores": sum(1 for s in slist if s.get("api_kind") == "ebook_upload_api"),
            "pod_order_api_stores": sum(1 for s in slist if s.get("api_kind") == "pod_order_api"),
        },
        "merge_192": stores.get("source", {}).get("merge_192"),
        "queue": {"by_upload_mode": {m: q_by_mode.get(m, 0) for m in UPLOAD_MODES},
                  "by_queue_state": {s: q_by_state.get(s, 0) for s in QUEUE_STATES}},
        "stores_by_status": by_status,
        "stores_by_region": by_region,
        "store_status_labels": stores.get("statuses", {}),
        "api_capable_stores": api_ready_stores,
        "catalog": {
            "total": len(books), "acquired": len(acqs),
            "stats": catalog.get("stats", {}), "tier_counts": tier_counts,
            "flags": catalog.get("flags", {}),
        },
        "acquired": [{
            "book_id": b["book_id"], "title_kr": b["title_kr"], "title_en": b.get("title_en"),
            "review_status": b.get("review_status"), "review_issues": b.get("review_issues", []),
            "pages": b.get("pages"), "price": {"krw": b["price"]["krw"], "usd": b["price"]["usd"]},
            "files": [{"name": f["name"], "kind": f["kind"], "bytes": f["bytes"]} for f in b.get("files", [])],
            "tier": b["price"].get("tier"),
        } for b in acqs],
        "discovery": {
            "candidates": len(discovery.get("candidates", [])),
            "needs_verification": sum(1 for c in discovery.get("candidates", []) if c.get("status") == "needs_verification"),
            "excluded": len(discovery.get("excluded", [])),
        },
        "scale_plan": {
            "target_books": 10000,
            "queueable_stores_per_book": len({it["store_id"] for it in queue["items"]}),
            "math": {
                "all_store_combos_10000x85": 10000 * len(slist),
                "queueable_combos_10000x11": 10000 * max(1, len({it["store_id"] for it in queue["items"]})),
                "catalog_shards_at_10000": "100 files × 100 books (≈80~100KB each) + index.json",
                "queue_shards_at_10000": f"{-(-10000 * max(1, len({it['store_id'] for it in queue['items']})) // 2000)} files × 2,000 items (≈1.8MB each)",
                "listings_at_10000": "10,000 files × ≈45~55KB ≈ 450MB — 활성 큐 책만 생성·지연 로드, 100권 단위 샤드로 묶으면 ≈100파일",
                "stores_json": f"{len(slist)} → ≤300 rows (≈0.6MB max)",
                "page_initial_load": "summary.json + stores.json + upload-queue.json(현재 1샤드) — 카탈로그·리스팅은 지연 로드",
            },
            "shard_rule": "catalog/index.json + catalog/batch_XX.json / 큐 2,000행 샤드 / 완료분 queue/archive/YYYY-MM.jsonl",
        },
        "verify": {"ok": None, "errors": 0, "warnings": 0},
    }
    return summary


# ── 가격표·검산 문서 ────────────────────────────────────────────────────────
def build_price_check_doc(stores, catalog, queue):
    slist = stores["stores"]
    store_by_id = {s["id"]: s for s in slist}
    books_out = []
    all_pass = True
    for book in catalog.get("acquired_books", []):
        fm = file_mb_of(book)
        channels = []
        for it in [x for x in queue["items"] if x["book_id"] == book["book_id"]]:
            s = store_by_id[it["store_id"]]
            fee = s.get("fee_model")
            if not fee:
                continue
            nets = net_scenarios(fee, book["price"]["usd"], book["price"]["krw"], fm)
            chk = ensure_min_net(fee, book["price"]["usd"], book["price"]["krw"], fm)
            passes = bool(nets["passes_min_net"] or chk["adjusted"])
            if not passes:
                all_pass = False
            channels.append({
                "store_id": s["id"], "store_name": s["name"], "upload_mode": it["upload_mode"],
                "currency": it["price"]["currency"], "list_price": it["price"]["amount"],
                "fee_label": fee.get("label"), "fee_verified": fee.get("fee_verified"),
                "gate_net_krw": nets["gate_net_krw"], "min_net_krw": MIN_NET_KRW, "passes": passes,
                "scenarios": nets["scenarios"],
                "auto_raise": {"adjusted": chk["adjusted"], "to_usd": chk["usd"], "to_krw": chk["krw"],
                               "steps": chk["steps"]} if chk["adjusted"] else None,
            })
        books_out.append({
            "book_id": book["book_id"], "title_kr": book["title_kr"], "pages": book["pages"],
            "tier": book["price"].get("tier"), "tier_label": book["price"].get("tier_label"),
            "price": {"krw": book["price"]["krw"], "usd": book["price"]["usd"]},
            "file_mb": fm, "channels": channels, "all_pass": all(c["passes"] for c in channels),
        })
    doc = {
        "schema": 1, "generated_at": now_iso(),
        "usd_krw": USD_KRW, "min_net_krw": MIN_NET_KRW,
        "rule": "플랫폼 수수료 + 결제수수료 + W-8BEN 10%(보수) + KDP 전송비($0.15/MB) 공제 후 실수령 1,000원 이상. 미달 시 자동 상향.",
        "tier_table": TIERS,
        "tier_count_from_catalog": dict(Counter(b["tier"] for b in catalog.get("books", []))),
        "books": books_out,
        "all_pass": all_pass,
    }
    return doc


# ── CLI 명령 ────────────────────────────────────────────────────────────────
def cmd_verify(args):
    res = verify_all()
    write_json(VERIFY_FILE, res)
    print(json.dumps({k: v for k, v in res.items() if k != "errors"}, ensure_ascii=False, indent=1))
    if res["errors"]:
        print("ERRORS:", len(res["errors"]))
        for e in res["errors"][:40]:
            print(" -", e)
    return 0 if res["ok"] else 1


def cmd_price_check(args):
    stores = load_json(STORES_FILE)
    catalog = load_json(CATALOG_FILE)
    queue = load_json(QUEUE_FILE)
    doc = build_price_check_doc(stores, catalog, queue)
    write_json_stable(PRICE_CHECK_FILE, doc)
    print(json.dumps({"all_pass": doc["all_pass"], "books": [
        {"book_id": b["book_id"], "tier": b["tier"], "price": b["price"], "channels": [
            {"store": c["store_id"], "list": f"{c['list_price']} {c['currency']}", "gate_net_krw": c["gate_net_krw"],
             "passes": c["passes"]} for c in b["channels"]]} for b in doc["books"]]}, ensure_ascii=False, indent=1))
    return 0 if doc["all_pass"] else 1


def cmd_build_queue(args):
    stores = load_json(STORES_FILE)
    catalog = load_json(CATALOG_FILE)
    doc = build_queue_doc(stores, catalog)
    write_json_stable(QUEUE_FILE, doc)
    write_json_stable(PRICE_CHECK_FILE, build_price_check_doc(stores, catalog, doc))
    print(json.dumps(doc["counts"], ensure_ascii=False, indent=1))
    return 0


def cmd_build_listings(args):
    stores = load_json(STORES_FILE)
    catalog = load_json(CATALOG_FILE)
    queue = load_json(QUEUE_FILE)
    idx = build_listings_docs(stores, catalog, queue)
    print(json.dumps(idx, ensure_ascii=False, indent=1))
    return 0


def cmd_build_shards(args):
    catalog = load_json(CATALOG_FILE)
    idx = build_shards_doc(catalog)
    print(json.dumps(idx, ensure_ascii=False, indent=1))
    return 0


def cmd_stats(args):
    stores = load_json(STORES_FILE)
    catalog = load_json(CATALOG_FILE)
    queue = load_json(QUEUE_FILE)
    discovery = load_json(DISCOVERY_FILE)
    summary = build_summary(stores, catalog, queue, discovery)
    write_json(SUMMARY_FILE, summary)
    # verify after summary exists (so summary consistency check runs)
    res = verify_all()
    summary["verify"] = {"ok": res["ok"], "errors": len(res["errors"]), "warnings": len(res["warnings"])}
    write_json(SUMMARY_FILE, summary)
    write_json(VERIFY_FILE, res)
    print(json.dumps({"kpi": summary["kpi"], "queue": summary["queue"], "verify": summary["verify"]},
                     ensure_ascii=False, indent=1))
    return 0 if res["ok"] else 1


def validate_book_payload(book, existing_ids):
    errs = []
    req = ["book_id", "title_kr", "title_en", "author_kr", "author_en", "death_year", "language",
           "is_pd", "pd_basis", "pages", "files", "review_status", "ai_disclosure_ko", "pd_statement_ko",
           "publisher_brand", "listing"]
    for k in req:
        if k not in book:
            errs.append(f"필수 키 누락: {k}")
    bid = str(book.get("book_id", ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{2,60}", bid):
        errs.append(f"book_id 형식 오류: {bid}")
    if bid in existing_ids:
        errs.append(f"book_id 중복: {bid}")
    if book.get("language") not in ("ko", "en"):
        errs.append("language 는 ko 또는 en")
    if book.get("review_status") not in ("passed", "fix_needed", "pending"):
        errs.append("review_status 는 passed | fix_needed | pending")
    if book.get("is_pd") is not True:
        errs.append("is_pd 는 true 만 허용 (PD 고서 라인)")
    try:
        dy = int(book.get("death_year"))
        if not (0 < dy <= 1954):
            errs.append("death_year 는 1954 이하")
    except Exception:
        errs.append("death_year 숫자 오류")
    try:
        if int(book.get("pages", 0)) < 1:
            errs.append("pages 는 1 이상")
    except Exception:
        errs.append("pages 숫자 오류")
    if book.get("publisher_brand") not in ALLOWED_BRANDS:
        errs.append(f"publisher_brand 는 {ALLOWED_BRANDS} 중 하나")
    files = book.get("files") or []
    if not isinstance(files, list) or not files:
        errs.append("files 비어 있음")
    else:
        for f in files:
            if f.get("kind") not in ("pdf", "epub", "cover", "mp3", "zip", "manuscript_md"):
                errs.append(f"파일 kind 오류: {f.get('kind')}")
            if not f.get("name") or not isinstance(f.get("bytes"), int):
                errs.append(f"파일 레코드 오류: {f.get('name')}")
            if f.get("sha256") and not re.fullmatch(r"[0-9a-f]{64}", f["sha256"]):
                errs.append(f"sha256 형식 오류: {f.get('name')}")
    if not str(book.get("ai_disclosure_ko", "")).strip():
        errs.append("AI 고지 문구 누락")
    if not str(book.get("pd_statement_ko", "")).strip():
        errs.append("PD 안내 문구 누락")
    blob = json.dumps(book, ensure_ascii=False)
    for h in scan_pii(blob, f"ingest:{bid}"):
        errs.append(f"PII/비밀값 검출: {h['kind']} '{h['match']}'")
    for h in scan_forbidden_terms(blob, f"ingest:{bid}"):
        errs.append(f"금지 브랜드 검출: {h['match']}")
    return errs


def normalize_ingested_book(book):
    """인테이크 JSON → acquired 레코드 (가격 자동 산정·에디션 자동 생성·기본값)."""
    b = copy.deepcopy(book)
    pages = int(b["pages"])
    dp = default_price(pages)
    price = b.get("price") or {}
    b["price"] = {
        "tier": dp["tier"], "tier_label": dp["tier_label"],
        "krw": int(price.get("krw", dp["krw"])), "usd": round(float(price.get("usd", dp["usd"])), 2),
        "bundle_krw": int(price.get("bundle_krw", dp["bundle_krw"])), "bundle_usd": round(float(price.get("bundle_usd", dp["bundle_usd"])), 2),
        "basis": f"{pages}쪽 = {dp['tier_label']} → 자동 산정",
    }
    b.setdefault("ai_disclosure_en", b["ai_disclosure_ko"])
    b.setdefault("pd_statement_en", b["pd_statement_ko"])
    b.setdefault("publisher_brand", "해봄")
    b.setdefault("acquired_at", today_kst())
    b.setdefault("upload_status", "not_uploaded")
    b.setdefault("live_urls", {})
    b.setdefault("platform_product_ids", {})
    b.setdefault("last_attempt_at", None)
    b.setdefault("review_issues", [])
    b.setdefault("overlaps_catalog_vols", [])
    b.setdefault("toc", [])
    b.setdefault("appendix", [])
    has_audio = any(f.get("kind") == "mp3" for f in b.get("files", []))
    has_ebook = any(f.get("kind") in ("pdf", "epub") for f in b.get("files", []))
    if not b.get("editions"):
        eds = []
        ed_status = {"passed": "ready", "fix_needed": "fix_needed", "pending": "planned"}[b["review_status"]]
        if has_ebook:
            eds.append({"edition_id": f"{b['book_id']}-{b['language']}", "language": b["language"], "format": "ebook",
                        "status": ed_status, "files": [f["name"] for f in b["files"] if f.get("kind") in ("pdf", "epub", "cover")],
                        "note": "확보 파일 기준 자동 생성"})
        if has_audio:
            eds.append({"edition_id": f"{b['book_id']}-audio", "language": b["language"], "format": "audiobook",
                        "status": ed_status, "files": [f["name"] for f in b["files"] if f.get("kind") == "mp3"],
                        "note": "확보 파일 기준 자동 생성"})
        b["editions"] = eds
    if "listing" not in b or not isinstance(b["listing"], dict):
        b["listing"] = {}
    L = b["listing"]
    L.setdefault("headline_ko", b["title_kr"] + " — 신규 완역")
    L.setdefault("blurb_ko", b.get("description_short", b["title_kr"] + " 신규 완역판."))
    L.setdefault("highlights_ko", [])
    L.setdefault("blurb_en", b.get("title_en", b["title_kr"]))
    L.setdefault("highlights_en", [])
    L.setdefault("toc", b.get("toc", []))
    L.setdefault("keywords_ko", [])
    L.setdefault("keywords_en", [])
    L.setdefault("category_ko", "")
    L.setdefault("category_en", "")
    L.setdefault("refund_note_ko", "디지털 다운로드 상품 — 파일 전송 후 환불 제한, 파일 오류 시 재전송 또는 환불.")
    L.setdefault("refund_note_en", "Digital download — refunds are limited once delivered; damaged files are re-sent or refunded.")
    b["cover"] = b.get("cover") or next((f["name"] for f in b["files"] if f.get("kind") == "cover"), None)
    b["primary_pdf"] = b.get("primary_pdf") or next((f["name"] for f in b["files"] if f.get("kind") == "pdf"), None)
    return b


def cmd_ingest(args):
    path = args.ingest
    if not os.path.exists(path):
        print(json.dumps({"ok": False, "error": f"파일 없음: {path}"}, ensure_ascii=False))
        return 1
    try:
        book = load_json(path)
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"JSON 파싱 실패: {e}"}, ensure_ascii=False))
        return 1
    catalog = load_json(CATALOG_FILE)
    existing = {b["book_id"] for b in catalog.get("acquired_books", [])}
    errs = validate_book_payload(book, existing)
    if errs:
        print(json.dumps({"ok": False, "errors": errs}, ensure_ascii=False, indent=1))
        return 1
    nb = normalize_ingested_book(book)
    catalog.setdefault("acquired_books", []).append(nb)
    catalog.setdefault("acquired_index", []).append({
        "book_id": nb["book_id"], "title_kr": nb["title_kr"], "review_status": nb["review_status"],
        "pages": nb["pages"], "price": {"krw": nb["price"]["krw"], "usd": nb["price"]["usd"]},
        "file": f"data/book-distribution/acquired/{nb['book_id']}.json",
    })
    catalog["generated_at"] = now_iso()
    write_json(os.path.join(ACQUIRED_DIR, f"{nb['book_id']}.json"), nb)
    write_json(CATALOG_FILE, catalog)
    stores = load_json(STORES_FILE)
    queue = build_queue_doc(stores, catalog)
    write_json_stable(QUEUE_FILE, queue)
    write_json_stable(PRICE_CHECK_FILE, build_price_check_doc(stores, catalog, queue))
    build_listings_docs(stores, catalog, queue)
    discovery = load_json(DISCOVERY_FILE)
    summary = build_summary(stores, catalog, queue, discovery)
    write_json(SUMMARY_FILE, summary)
    res = verify_all()
    summary["verify"] = {"ok": res["ok"], "errors": len(res["errors"]), "warnings": len(res["warnings"])}
    write_json(SUMMARY_FILE, summary)
    write_json(VERIFY_FILE, res)
    new_items = [it for it in queue["items"] if it["book_id"] == nb["book_id"]]
    print(json.dumps({"ok": res["ok"], "book_id": nb["book_id"], "tier": nb["price"]["tier"],
                      "price": {"krw": nb["price"]["krw"], "usd": nb["price"]["usd"]},
                      "queue_items": len(new_items),
                      "by_mode": dict(Counter(it["upload_mode"] for it in new_items)),
                      "by_state": dict(Counter(it["queue_state"] for it in new_items)),
                      "verify_errors": res["errors"][:10]}, ensure_ascii=False, indent=1))
    return 0 if res["ok"] else 1


def decide_new_store_status(chk, store):
    """7항목 검증 → 상태 판정. FORBIDDEN/PAID/PD_BLOCK 자동 차단, PASS → LIVE_READY/NEEDS_1TIME_ACTION."""
    if store.get("bulk_risk") == "forbidden" or chk.get("account_ban_risk") == "forbidden":
        return "forbidden", "hard_block", "bulk_risk=forbidden → 하드차단"
    if chk.get("cost_zero") is False:
        return "blocked_or_paid", "paid", "cost_zero=false → 유료 경로, 0원 원칙 제외"
    if chk.get("pd_allowed") is False or store.get("pd_policy") == "prohibited":
        return "blocked_or_paid", "pd_block", "pd_allowed=false → PD 도서 불가"
    if chk.get("ai_allowed") is False:
        return "blocked_or_paid", "ai_block", "ai_allowed=false → AI 보조 도서 불가"
    hard = [chk.get("cost_zero"), chk.get("pd_allowed"), chk.get("lang_kr_or_en")]
    if all(v is True for v in hard) and chk.get("account_ban_risk") in ("low", "medium"):
        if chk.get("payout_kr") is True and chk.get("tax_w8ben") is True:
            return "live_ready", None, "7항목 PASS + 정산·세무 준비 완료 → LIVE_READY"
        return "needs_1time_action", None, "7항목 PASS + 정산/세무 1회 조치 필요 → NEEDS_1TIME_ACTION"
    return "needs_1time_action", None, "일부 항목 미확인(null)·검토 필요 → NEEDS_1TIME_ACTION (추가 검증)"


def cmd_add_store(args):
    path = args.add_store
    if not os.path.exists(path):
        print(json.dumps({"ok": False, "error": f"파일 없음: {path}"}, ensure_ascii=False))
        return 1
    try:
        cand = load_json(path)
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"JSON 파싱 실패: {e}"}, ensure_ascii=False))
        return 1
    stores = load_json(STORES_FILE)
    errs = []
    for k in ("id", "name", "region_group", "country", "formats", "official_url", "royalty_summary",
              "pd_policy", "ai_voice_translation_rule", "payout_rail", "verification_checklist",
              "daily_upload_cap", "bulk_risk", "language_support"):
        if k not in cand:
            errs.append(f"필수 키 누락: {k}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{1,40}", str(cand.get("id", ""))):
        errs.append("id 형식 오류 (소문자·숫자·하이픈)")
    if any(s["id"] == cand.get("id") for s in stores["stores"]):
        errs.append(f"이미 등록된 id: {cand.get('id')}")
    chk = cand.get("verification_checklist") or {}
    if tuple(chk.keys()) != CHECKLIST_KEYS:
        errs.append(f"verification_checklist 7항목 키 불일치: {list(chk.keys())}")
    if cand.get("bulk_risk") not in BULK_RISKS:
        errs.append("bulk_risk 는 low|medium|high|forbidden")
    cap = cand.get("daily_upload_cap", "__missing__")
    if cap != "__missing__" and not (cap is None or isinstance(cap, (int, str))):
        errs.append("daily_upload_cap 은 int | 문자열 | null")
    blob = json.dumps(cand, ensure_ascii=False)
    for h in scan_pii(blob, f"add-store:{cand.get('id')}"):
        errs.append(f"PII/비밀값 검출: {h['kind']} '{h['match']}'")
    if errs:
        print(json.dumps({"ok": False, "errors": errs}, ensure_ascii=False, indent=1))
        return 1

    status, block_code, why = decide_new_store_status(chk, cand)
    region_code = {"KR": "KR", "JP": "JP"}.get(cand.get("country", ""), cand.get("region", "NA"))
    s = {
        "id": cand["id"], "name": cand["name"], "region_group": cand["region_group"], "region": cand.get("region", region_code),
        "country": cand["country"], "formats": cand["formats"], "official_url": cand["official_url"],
        "storefront_url": cand.get("storefront_url"), "direct_or_aggregator": cand.get("direct_or_aggregator", "직접 (Direct)"),
        "upfront_cost": cand.get("upfront_cost", "$0" if chk.get("cost_zero") else "유료"),
        "free_entry": bool(chk.get("cost_zero") is True), "royalty_summary": cand["royalty_summary"],
        "fee_model": cand.get("fee_model"), "pd_policy": cand["pd_policy"],
        "pd_allowed": cand["pd_policy"] in ("allowed", "conditional"), "public_domain_policy": cand.get("public_domain_policy", cand["pd_policy"]),
        "ai_voice_translation_rule": cand["ai_voice_translation_rule"], "ai_disclosure_required": cand.get("ai_disclosure_required"),
        "payout_rail": cand["payout_rail"], "language_support": cand["language_support"],
        "priority_tier": int(cand.get("priority_tier", 2)),
        "status": status, "status_reason": why + (" · " + cand["status_reason"] if cand.get("status_reason") else ""),
        "block_code": block_code, "one_time_action": cand.get("one_time_action"), "account_group": cand["id"],
        "is_market_variant": False, "via": None, "route_verified": None,
        "account_status": {"live_ready": "LIVE", "needs_1time_action": "NEEDS_1TIME_ACTION", "forbidden": "FORBIDDEN",
                           "blocked_or_paid": "BLOCKED"}.get(status, "NEEDS_1TIME_ACTION"),
        "last_verified_at": cand.get("last_verified_at", today_kst()),
        "verified_source": cand.get("verified_source", "신규 거래처 접수 — 피클 7항목 검증 (" + today_kst() + ")"),
        "notes_kr": cand.get("notes_kr", ""),
        "daily_upload_cap": cand["daily_upload_cap"],
        "daily_upload_cap_note": cand.get("daily_upload_cap_note") or ("공식 상한 미확인 — 검증 필요" if cand["daily_upload_cap"] is None else None),
        "bulk_risk": cand["bulk_risk"], "verification_checklist": chk,
        "api_kind": cand.get("api_kind") if cand.get("api_kind") in API_KINDS else "no_public_product_api",
        "api_kind_note": cand.get("api_kind_note", "공개 상품 자동 업로드 API 없음 — 수동 웹/브라우저 업로드"),
    }
    if status == "forbidden":
        s["daily_upload_cap"] = 0
        s["daily_upload_cap_note"] = "하드차단 — 업로드 0건"
        s["bulk_risk"] = "forbidden"
        s["verification_checklist"]["account_ban_risk"] = "forbidden"
        s["pd_allowed"] = False if s["pd_policy"] == "prohibited" else s["pd_allowed"]
    apply_guard_fields(s)
    stores["stores"].append(s)
    stores["counts"] = dict(Counter(x["status"] for x in stores["stores"]))
    stores["counts"]["total"] = len(stores["stores"])
    stores["counts"]["by_status"] = dict(Counter(x["status"] for x in stores["stores"]))
    stores["counts"]["live_ready_rows"] = sum(1 for x in stores["stores"] if x["status"] == "live_ready")
    stores["counts"]["forbidden_rows"] = sum(1 for x in stores["stores"] if x["status"] == "forbidden")
    stores["counts"]["needs_1time_action_rows"] = sum(1 for x in stores["stores"] if x["status"] == "needs_1time_action")
    stores["counts"]["needs_1time_action_accounts"] = len({x["account_group"] for x in stores["stores"] if x["status"] == "needs_1time_action"})
    stores["generated_at"] = now_iso()
    write_json(STORES_FILE, stores)

    # discovery intake log
    disc = load_json(DISCOVERY_FILE)
    disc.setdefault("intake_log", []).append({
        "at": now_iso(), "store_id": s["id"], "name": s["name"], "decision": status,
        "block_code": block_code, "reason": why,
        "checklist": chk,
    })
    write_json(DISCOVERY_FILE, disc)

    catalog = load_json(CATALOG_FILE)
    queue = build_queue_doc(stores, catalog)
    write_json_stable(QUEUE_FILE, queue)
    write_json_stable(PRICE_CHECK_FILE, build_price_check_doc(stores, catalog, queue))
    build_listings_docs(stores, catalog, queue)
    discovery = load_json(DISCOVERY_FILE)
    summary = build_summary(stores, catalog, queue, discovery)
    write_json(SUMMARY_FILE, summary)
    res = verify_all()
    summary["verify"] = {"ok": res["ok"], "errors": len(res["errors"]), "warnings": len(res["warnings"])}
    write_json(SUMMARY_FILE, summary)
    write_json(VERIFY_FILE, res)
    print(json.dumps({"ok": res["ok"], "store_id": s["id"], "decision": status, "block_code": block_code,
                      "reason": why, "daily_upload_cap": s["daily_upload_cap"],
                      "daily_upload_cap_effective": s["daily_upload_cap_effective"],
                      "upload_cooldown_minutes": s["upload_cooldown_minutes"],
                      "bulk_risk": s["bulk_risk"],
                      "queue_items_added": sum(1 for it in queue["items"] if it["store_id"] == s["id"]),
                      "verify_errors": res["errors"][:10]}, ensure_ascii=False, indent=1))
    return 0 if res["ok"] else 1


def cmd_all(args):
    rc = cmd_build_queue(args)
    if rc:
        return rc
    rc = cmd_build_shards(args)
    if rc:
        return rc
    rc = cmd_build_listings(args)
    if rc:
        return rc
    rc = cmd_stats(args)
    if rc:
        return rc
    return cmd_verify(args)


def main(argv=None):
    ap = argparse.ArgumentParser(description="세계 K2 — 도서 판매처·입점 전담 파이프")
    ap.add_argument("--verify", action="store_true", help="하드게이트 전수 검사")
    ap.add_argument("--price-check", action="store_true", help="가격·실수령 검산")
    ap.add_argument("--ingest", metavar="BOOK_JSON", help="신규 책 1권 자동 등록")
    ap.add_argument("--build-listings", action="store_true", help="복붙용 리스팅 초안 생성")
    ap.add_argument("--build-queue", action="store_true", help="업로드 큐 재계산")
    ap.add_argument("--build-shards", action="store_true", help="catalog 샤딩 재생성")
    ap.add_argument("--add-store", metavar="STORE_JSON", help="신규 거래처 7항목 검증·편입")
    ap.add_argument("--stats", action="store_true", help="summary.json 갱신")
    ap.add_argument("--all", action="store_true", help="큐→샤딩→리스팅→요약→검증 일괄")
    args = ap.parse_args(argv)
    if args.verify:
        return cmd_verify(args)
    if args.price_check:
        return cmd_price_check(args)
    if args.ingest:
        return cmd_ingest(args)
    if args.build_queue:
        return cmd_build_queue(args)
    if args.build_shards:
        return cmd_build_shards(args)
    if args.build_listings:
        return cmd_build_listings(args)
    if args.add_store:
        return cmd_add_store(args)
    if args.stats:
        return cmd_stats(args)
    if args.all:
        return cmd_all(args)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
