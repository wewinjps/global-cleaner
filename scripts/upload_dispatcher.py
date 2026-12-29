#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""세계 K2 — 도서 업로드 디스패처 (upload_dispatcher.py, 표준 라이브러리만 · dry-run 기본).

3분업 중 '세계 K2 앱' 담당:
  각 사이트 업로드 실행 · 큐 관리 · 결과 추적.

안전 원칙
  · 기본은 --dry-run — 네트워크 요청 0건. 정확한 페이로드·가격·파일·AI고지·실수령 검산만 출력.
  · 실제 업로드는 --execute + GUMROAD_ACCESS_TOKEN(환경변수) 둘 다 있을 때, API 가 있는 Gumroad 만.
  · API 가 없는 채널(작가와·부크크·크티·Payhip·Ko-fi·Amazon KDP·Author's Republic·Apple Books·
    Spotify for Authors·Lulu)은 '자동 업로드됨'이라고 절대 쓰지 않고 browser_queue(브라우저 업로드 대기 +
    복붙 리스팅 + 파일/표지 체크리스트)로 분류한다.
  · 하드가드 (계정 정지 리스크 0건 최우선):
      1) 금지 브랜드·PII·비밀값 → 차단
      2) 도서 review_status != passed → 차단
      3) 실수령 1,000원 미만 → 차단 (자동 상향안만 제시)
      4) PD 불가·유료·차단 채널 → 차단
      5) daily_upload_cap / upload_cooldown_minutes / bulk_risk → 하드가드 강제
         - 일일 상한 도달 시 업로드 중단 → 다음 날(KST 00:00) 자동 이월
         - 쿨다운 미경과 → 대기
         - 미확인 상한(null)은 보수적 하드가드 1건/일 (권고 1~2건/일 · '검증 필요')
         - bulk_risk=high/forbidden → 차단
  · 업로드 완료는 응답의 product id + live_url 이 실제로 있을 때만 queue_state='uploaded' 로 기록.
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import book_distribution as bd  # noqa: E402

DIST = bd.DIST
LEDGER_FILE = os.path.join(DIST, "upload-ledger.json")
QUEUE_FILE = bd.QUEUE_FILE
REPORT_FILE = os.path.join(DIST, "upload-report.json")
KST = bd.KST
GUMROAD_API = "https://api.gumroad.com/v2"
GUMROAD_CATEGORY = "fiction-books"  # Gumroad API v2 카테고리 taxonomy (fiction-books)
upload_mode_for = bd.upload_mode_for


# ── 원장(실제 시도만 기록) ──────────────────────────────────────────────────
def load_ledger():
    if os.path.exists(LEDGER_FILE):
        try:
            return bd.load_json(LEDGER_FILE)
        except Exception:
            pass
    return {"schema": 1, "updated_at": bd.now_iso(),
            "note": "실제 업로드 시도(--execute)만 기록. dry-run 0건. daily_upload_cap·쿨다운 하드가드 계산용.",
            "days": {}, "store_last_attempt_at": {}}


def ledger_used(ledger, store_id, day):
    return int(ledger.get("days", {}).get(day, {}).get(store_id, {}).get("attempts", 0))


def ledger_uploaded(ledger, store_id, day):
    return int(ledger.get("days", {}).get(day, {}).get(store_id, {}).get("uploaded", 0))


def parse_dt(s):
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return d
    except Exception:
        return None


def next_day_start(now):
    nxt = (now + dt.timedelta(days=1)).date()
    return dt.datetime(nxt.year, nxt.month, nxt.day, tzinfo=KST)


# ── 하드가드 평가 ───────────────────────────────────────────────────────────
def evaluate_item(item, store, book, listing_channel, ledger, now=None, description_md=None):
    now = now or bd.now_kst()
    day = now.strftime("%Y-%m-%d")
    reasons = []
    notes = []

    if store is None:
        return {"allowed": False, "reasons": ["unknown_store"], "guards": {}, "notes": []}
    if store.get("status") == "forbidden" or store.get("bulk_risk") == "forbidden":
        reasons.append("forbidden_store")
    if store.get("status") not in ("live_ready", "needs_1time_action"):
        reasons.append(f"store_status_{store.get('status')}")
    if store.get("status") == "needs_1time_action":
        reasons.append("one_time_auth_required")
        notes.append(store.get("one_time_action") or "1회 인증 필요")
    if store.get("bulk_risk") == "high":
        reasons.append("high_bulk_risk_manual_review")
    if not store.get("pd_allowed") or store.get("pd_policy") not in ("allowed", "conditional", "allowed_direct_only"):
        reasons.append("pd_not_allowed")
    if item.get("upload_mode") != "api_ready":
        reasons.append(f"not_api_ready:{item.get('upload_mode')}")

    if book is None:
        reasons.append("unknown_book")
    else:
        if book.get("review_status") != "passed":
            reasons.append("review_not_passed")
            notes.append("검수 이슈: " + "; ".join(f"p{i.get('page')} {i.get('issue')}" for i in book.get("review_issues", [])))
        if not book.get("is_pd") or not book.get("pd_basis"):
            reasons.append("pd_basis_missing")
        if not str(book.get("ai_disclosure_ko", "")).strip() and not str(book.get("ai_disclosure_en", "")).strip():
            reasons.append("ai_disclosure_missing")
        # 파일 실재 확인 (로컬 워크스페이스 기준)
        ed = next((e for e in book.get("editions", []) if e.get("edition_id") == item.get("edition_id")), None)
        if ed and ed.get("status") == "planned":
            reasons.append("asset_missing")
        elif ed and not bd.edition_files_available(ed, book):
            reasons.append("asset_missing")
        ws_root = os.path.dirname(os.path.dirname(HERE))
        for f in book.get("files", []):
            if f.get("kind") in ("pdf", "epub") and f.get("available"):
                p = f.get("workspace_path")
                if p and not os.path.exists(os.path.join(ws_root, p)):
                    reasons.append("file_not_found_locally")
                    notes.append(f"파일 없음: {p}")
                    break

    # listing/payload 검사
    payload_text = json.dumps(listing_channel or {}, ensure_ascii=False) + "\n" + (description_md or "")
    for h in bd.scan_pii(payload_text, "listing"):
        reasons.append(f"pii_detected:{h['kind']}")
    for h in bd.scan_forbidden_terms(payload_text, "listing"):
        reasons.append(f"forbidden_brand:{h['match']}")
    if listing_channel is not None:
        if not listing_channel.get("ai_disclosure"):
            reasons.append("listing_ai_disclosure_missing")
        if not listing_channel.get("pd_statement"):
            reasons.append("listing_pd_statement_missing")
        if not listing_channel.get("copy_ready", True):
            reasons.append("listing_not_ready")

    # 실수령 1,000원 하한 재검산 (저장값 불신)
    fee = store.get("fee_model")
    nets = None
    if fee and book:
        fm = bd.file_mb_of(book)
        nets = bd.net_scenarios(fee, book["price"]["usd"], book["price"]["krw"], fm)
        if nets["gate_net_krw"] is None or nets["gate_net_krw"] < bd.MIN_NET_KRW:
            reasons.append("net_below_1000")
            notes.append("자동 상향안: " + json.dumps(bd.ensure_min_net(fee, book["price"]["usd"], book["price"]["krw"], fm), ensure_ascii=False))
    else:
        reasons.append("fee_model_missing")

    # 상한·쿨다운 하드가드
    eff_cap = bd.effective_daily_cap(store)
    used = ledger_used(ledger, store["id"], day)
    remaining = max(0, (eff_cap or 0) - used)
    guards = {
        "date_kst": day,
        "daily_upload_cap": store.get("daily_upload_cap"),
        "effective_daily_cap": eff_cap,
        "used_today_attempts": used,
        "remaining_today": remaining,
        "cap_verification": store.get("cap_verification"),
        "recommended_daily_cap": store.get("recommended_daily_cap"),
        "upload_cooldown_minutes": store.get("upload_cooldown_minutes"),
        "bulk_risk": store.get("bulk_risk"),
        "daily_upload_cap_note": store.get("daily_upload_cap_note"),
        "next_available_at": None,
    }
    if eff_cap is None or eff_cap <= 0:
        reasons.append("daily_cap_zero_or_blocked")
    elif used >= eff_cap:
        reasons.append("daily_cap_reached")
        guards["next_available_at"] = next_day_start(now).isoformat(timespec="seconds")
        notes.append(f"일일 상한 {eff_cap}건 도달 → 다음 날(KST 00:00) 자동 이월")
    last_at = parse_dt(ledger.get("store_last_attempt_at", {}).get(store["id"]))
    if last_at and store.get("upload_cooldown_minutes"):
        nxt = last_at + dt.timedelta(minutes=int(store["upload_cooldown_minutes"]))
        if now < nxt:
            reasons.append("cooldown_active")
            guards["next_available_at"] = nxt.isoformat(timespec="seconds")
            notes.append(f"쿨다운 {store['upload_cooldown_minutes']}분 미경과 — {nxt.strftime('%Y-%m-%d %H:%M KST')} 이후 가능")

    allowed = len(reasons) == 0
    if not allowed and "review_not_passed" in reasons:
        guards["next_available_at"] = None
    return {"allowed": allowed, "reasons": reasons, "guards": guards, "notes": notes,
            "net": nets, "recomputed_at": now.isoformat(timespec="seconds")}


# ── Gumroad API v2 페이로드 (dry-run 출력 · execute 시 동일 값 사용) ─────────
def slugify(text):
    s = "".join(c.lower() if c.isalnum() else "-" for c in text)
    while "--" in s:
        s = s.replace("--", "-")
    return s.strip("-")[:80] or "book"


def build_gumroad_payload(item, book, listing_channel, description_md=None):
    price_usd = float(item["price"]["amount"]) if item["price"]["currency"] == "USD" else round(book["price"]["usd"], 2)
    cents = int(round(price_usd * 100))
    files = [f for f in book.get("files", []) if f.get("kind") in ("pdf", "epub") and f.get("available")]
    primary = files[0] if files else None
    cover = next((f for f in book.get("files", []) if f.get("kind") == "cover" and f.get("available")), None)
    permalink = slugify(f"{book.get('title_en', book['book_id'])}-{book.get('language', 'ko')}")
    return {
        "api": "Gumroad API v2",
        "endpoint": f"{GUMROAD_API}/products",
        "method": "POST",
        "auth": "access_token=<환경변수 GUMROAD_ACCESS_TOKEN — 저장소·코드에 값 없음>",
        "form": {
            "name": listing_channel.get("title", book["title_kr"]),
            "description": bd.md_to_html(description_md) if description_md else listing_channel.get("description_html", ""),
            "price": cents,
            "price_currency_type": "usd",
            "native_type": "ebook",
            "custom_permalink": permalink,
            "category": listing_channel.get("gumroad_category") or GUMROAD_CATEGORY,
            "tags": listing_channel.get("tags", []),
            "files[][url]": "<files/complete 응답의 file_url>",
            "published": True,
        },
        "file_upload_steps": [
            "1) POST /v2/files/presign {filename, file_size} → upload_id·key·file_url·parts[]",
            "2) PUT 각 presigned_url 로 파일 바이트 업로드 (100MB 단위 part) → ETag 헤더 캡처",
            "3) POST /v2/files/complete [access_token, upload_id, key, parts[][part_number], parts[][etag]] → file_url",
            "4) POST /v2/products [access_token, name, description, price, native_type, category, tags[], files[][url]] 로 상품 생성",
            "5) POST /v2/direct_uploads → PUT 커버 PNG → POST /v2/products/{product_id}/covers {signed_blob_id}",
        ],
        "upload_file": {"name": primary["name"] if primary else None, "filename": primary["name"] if primary else None, "bytes": primary["bytes"] if primary else None,
                        "sha256": primary["sha256"] if primary else None},
        "cover_upload": {"name": cover["name"] if cover else None, "bytes": cover["bytes"] if cover else None,
                        "sha256": cover["sha256"] if cover else None, "endpoint": f"{GUMROAD_API}/products/<product_id>/covers"},
        "price_check": {"usd": price_usd, "gate_net_krw": (item.get("net") or {}).get("gate_net_krw"),
                        "min_net_krw": bd.MIN_NET_KRW},
    }


def _http_post_form(url, fields, timeout=60):
    """fields: dict 또는 [(key, value), ...] — 후자는 같은 key 반복(tags[], parts[][]) 인코딩용."""
    data = urllib.parse.urlencode(fields, doseq=True).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _http_put_bytes(url, blob, timeout=120, headers=None):
    req = urllib.request.Request(url, data=blob, method="PUT", headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.headers.get("ETag")


def _upload_cover_gumroad(token, cover_path):
    """커버 PNG → POST /v2/direct_uploads → presigned PUT → signed_id 반환."""
    import base64
    import hashlib
    import mimetypes
    blob = open(cover_path, "rb").read()
    name = os.path.basename(cover_path)
    mime = mimetypes.guess_type(name)[0] or "image/png"
    checksum = base64.b64encode(hashlib.md5(blob).digest()).decode()
    res = _http_post_form(f"{GUMROAD_API}/direct_uploads", [
        ("access_token", token), ("blob[filename]", name), ("blob[byte_size]", str(len(blob))),
        ("blob[checksum]", checksum), ("blob[content_type]", mime)])
    du = res.get("direct_upload") if isinstance(res.get("direct_upload"), dict) else None
    sid = res.get("signed_id")
    if not (sid and du and du.get("url")):
        raise RuntimeError("direct_uploads 실패: " + json.dumps(res, ensure_ascii=False)[:250])
    headers = {str(k): str(v) for k, v in (du.get("headers") or {}).items()}
    headers.setdefault("Content-Type", mime)
    _http_put_bytes(du["url"], blob, headers=headers)
    return sid


def execute_gumroad(item, book, listing_channel, token, ws_root, description_md=None):
    """실제 Gumroad API v2 업로드 — --execute + GUMROAD_ACCESS_TOKEN 일 때만 호출된다."""
    payload = build_gumroad_payload(item, book, listing_channel, description_md)
    primary = next((f for f in book.get("files", []) if f.get("kind") in ("pdf", "epub") and f.get("available")), None)
    if not primary:
        raise RuntimeError("업로드할 PDF/EPUB 파일 레코드가 없습니다.")
    fpath = os.path.join(ws_root, primary.get("workspace_path", ""))
    if not os.path.exists(fpath):
        raise RuntimeError(f"파일이 로컬에 없습니다: {primary.get('workspace_path')}")
    blob = open(fpath, "rb").read()
    # 1) presign
    pre = _http_post_form(f"{GUMROAD_API}/files/presign",
                          {"access_token": token, "filename": primary["name"], "file_size": len(blob)})
    if not pre.get("success"):
        raise RuntimeError("presign 실패: " + json.dumps(pre, ensure_ascii=False)[:300])
    upload_id, key, parts = pre["upload_id"], pre["key"], pre.get("parts", [])
    etags = []
    chunk_size = 100 * 1024 * 1024
    for p in parts:
        pn = int(p["part_number"])
        chunk = blob[(pn - 1) * chunk_size: pn * chunk_size]
        etag = _http_put_bytes(p["presigned_url"], chunk)
        etags.append({"part_number": pn, "etag": etag or ""})
    # Gumroad /files/complete 는 parts[][part_number] / parts[][etag] 반복 키만 받는다 (parts[0]… 형식은 400 거부 — vol001 실측)
    comp_fields = [("access_token", token), ("upload_id", upload_id), ("key", key)]
    for e in etags:
        comp_fields.append(("parts[][part_number]", str(e["part_number"])))
        comp_fields.append(("parts[][etag]", e["etag"]))
    comp = _http_post_form(f"{GUMROAD_API}/files/complete", comp_fields)
    if not comp.get("success"):
        raise RuntimeError("files/complete 실패: " + json.dumps(comp, ensure_ascii=False)[:300])
    file_url = comp["file_url"]
    # 2) product create — tags[] 반복 키, category 포함 (dict 키 tags[0] 형식은 Gumroad 가 무시 — vol001 실측)
    form = payload["form"]
    fields = [
        ("access_token", token),
        ("name", form["name"]),
        ("description", form["description"]),
        ("price", str(form["price"])),
        ("price_currency_type", form["price_currency_type"]),
        ("native_type", form["native_type"]),
        ("custom_permalink", form["custom_permalink"]),
        ("category", form["category"]),
        ("published", "true"),
        ("files[][url]", file_url),
    ]
    for t in form.get("tags", []):
        fields.append(("tags[]", t))
    created = _http_post_form(f"{GUMROAD_API}/products", fields)
    if not created.get("success"):
        raise RuntimeError("products 생성 실패: " + json.dumps(created, ensure_ascii=False)[:300])
    product = created.get("product", {})
    pid = product.get("id")
    live_url = product.get("short_url") or product.get("url") or ""
    if not live_url and product.get("custom_permalink"):
        live_url = "https://gumroad.com/l/" + str(product["custom_permalink"])
    if not pid or not live_url:
        raise RuntimeError("응답에 product id/live_url 이 없습니다: " + json.dumps(product, ensure_ascii=False)[:300])
    # 3) 커버 PNG 첨부 — 상품은 이미 생성됐으므로 커버 실패는 치명 오류로 올리지 않고 결과에 기록
    cover_attached, cover_error = False, None
    cover = next((f for f in book.get("files", []) if f.get("kind") == "cover" and f.get("available")), None)
    if cover and cover.get("workspace_path"):
        cpath = os.path.join(ws_root, cover["workspace_path"])
        if os.path.exists(cpath):
            try:
                sid = _upload_cover_gumroad(token, cpath)
                att = _http_post_form(f"{GUMROAD_API}/products/{urllib.parse.quote(str(pid), safe='')}/covers",
                                      [("access_token", token), ("signed_blob_id", sid)])
                if att.get("success"):
                    cover_attached = True
                else:
                    cover_error = ("covers 첨부 실패: " + json.dumps(att, ensure_ascii=False)[:200])
            except Exception as ce:
                cover_error = str(ce)[:200]
    return {"platform_product_id": pid, "live_url": live_url, "file_url": file_url,
            "cover_attached": cover_attached, "cover_error": cover_error}


# ── 실행 ────────────────────────────────────────────────────────────────────
def record_attempt(ledger, queue, catalog, item, store_id, success, live_url=None, pid=None, error=None, now=None):
    now = now or bd.now_kst()
    iso = now.isoformat(timespec="seconds")
    day = now.strftime("%Y-%m-%d")
    d = ledger.setdefault("days", {}).setdefault(day, {})
    rec = d.setdefault(store_id, {"attempts": 0, "uploaded": 0, "last_at": None})
    rec["attempts"] += 1
    rec["last_at"] = iso
    ledger.setdefault("store_last_attempt_at", {})[store_id] = iso
    ledger["updated_at"] = iso
    item["last_attempt_at"] = iso
    if success and live_url and pid:
        rec["uploaded"] += 1
        item["live_url"] = live_url
        item["platform_product_id"] = pid
        item["queue_state"] = "uploaded"
        item.pop("last_error", None)
        for b in catalog.get("acquired_books", []):
            if b["book_id"] == item["book_id"]:
                b.setdefault("live_urls", {})[store_id] = live_url
                b.setdefault("platform_product_ids", {})[store_id] = pid
                b["last_attempt_at"] = iso
                b["upload_status"] = "uploaded"
    else:
        item["queue_state"] = "failed"
        item["last_error"] = (error or "unknown error")[:500]


def run(args):
    stores_doc = bd.load_json(bd.STORES_FILE)
    catalog = bd.load_json(bd.CATALOG_FILE)
    queue = bd.load_json(QUEUE_FILE)
    ledger = load_ledger()
    store_by_id = {s["id"]: s for s in stores_doc["stores"]}
    book_by_id = {b["book_id"]: b for b in catalog.get("acquired_books", [])}
    listing_by_id = {}
    lidx_path = os.path.join(bd.LISTINGS_DIR, "index.json")
    if os.path.exists(lidx_path):
        for b in bd.load_json(lidx_path).get("books", []):
            rel = b["file"].replace("data/book-distribution/", "")
            listing_by_id[b["book_id"]] = bd.load_json(os.path.join(DIST, rel))

    items = queue.get("items", [])
    if args.book:
        items = [it for it in items if it.get("book_id") == args.book]
    if args.store:
        items = [it for it in items if it.get("store_id") == args.store]

    token = os.environ.get("GUMROAD_ACCESS_TOKEN", "").strip()
    want_execute = bool(args.execute) and not args.dry_run
    execute_mode = want_execute and bool(token)
    now = bd.now_kst()
    ws_root = os.path.dirname(os.path.dirname(HERE))

    results = []
    for it in items:
        s = store_by_id.get(it["store_id"])
        b = book_by_id.get(it.get("book_id"))
        ldoc = listing_by_id.get(it.get("book_id"), {})
        ch = (ldoc.get("channels") or {}).get(it["store_id"])
        desc_md = (ldoc.get("descriptions") or {}).get(ch.get("description_ref")) if ch and ch.get("description_ref") else None
        ev = evaluate_item(it, s, b, ch, ledger, now=now, description_md=desc_md)
        mode = it.get("upload_mode")
        row = {
            "queue_id": it["id"], "book_id": it.get("book_id"), "store_id": it.get("store_id"),
            "upload_mode": mode, "queue_state": it.get("queue_state"),
            "allowed_by_guard": ev["allowed"], "blocked_reasons": ev["reasons"],
            "notes": ev["notes"], "guards": ev["guards"],
            "last_attempt_at": it.get("last_attempt_at"),
            "live_url": it.get("live_url"), "platform_product_id": it.get("platform_product_id"),
            "action": None,
        }
        if mode == "api_ready":
            payload = build_gumroad_payload(it, b, ch, desc_md) if b and ch else None
            row["payload"] = payload
            if execute_mode and ev["allowed"]:
                try:
                    res = execute_gumroad(it, b, ch, token, ws_root, desc_md)
                    record_attempt(ledger, queue, catalog, it, s["id"], True,
                                   live_url=res["live_url"], pid=res["platform_product_id"], now=now)
                    row["action"] = "uploaded_api"
                    row["live_url"] = res["live_url"]
                    row["platform_product_id"] = res["platform_product_id"]
                    row["cover_attached"] = res.get("cover_attached")
                    row["cover_error"] = res.get("cover_error")
                except Exception as e:  # 실패도 정직하게 기록
                    record_attempt(ledger, queue, catalog, it, s["id"], False, error=str(e), now=now)
                    row["action"] = "failed_api"
                    row["error"] = str(e)[:300]
            elif ev["allowed"]:
                row["action"] = "dry_run_payload"
            elif it.get("queue_state") == "ready_for_next_day" and set(ev["reasons"]) <= {"daily_cap_reached", "cooldown_active"}:
                # 오늘 일일 상한·쿨다운 도달 → 내일(multi-day) 대기열. 차단이 아니라 순번 대기다.
                row["action"] = "ready_for_next_day"
            else:
                row["action"] = "blocked_by_guard"
        elif mode == "browser_queue":
            row["browser_task"] = {
                "target_url": (ch or {}).get("target_url"),
                "checklist": (ch or {}).get("checklist"),
                "listing_card_md": (ch or {}).get("listing_card_md"),
                "description_ref": (ch or {}).get("description_ref"),
                "files": (ch or {}).get("files"),
                "cover": (ch or {}).get("cover"),
                "note": "API 없음 → 브라우저/수동 업로드 대기. '자동 업로드됨'으로 기록하지 않는다.",
            }
            row["action"] = "browser_queue_checklist" if ("review_not_passed" not in ev["reasons"] and "daily_cap_reached" not in ev["reasons"]) else "blocked_by_guard"
        elif mode == "needs_1time_auth":
            row["one_time_action"] = (s or {}).get("one_time_action")
            row["action"] = "needs_1time_auth"
        else:
            row["action"] = "blocked_by_guard"
        results.append(row)

    # 결과 저장 (dry-run 은 큐·원장 무변경; 리포트만 갱신)
    report = {
        "schema": 1, "at": now.isoformat(timespec="seconds"),
        "mode": "execute" if execute_mode else ("dry_run_no_token" if want_execute and not token else "dry_run"),
        "network_calls": 0 if not execute_mode else sum(1 for r in results if r["action"] in ("uploaded_api", "failed_api")),
        "queue_total": len(queue.get("items", [])), "evaluated": len(results),
        "would_upload": sum(1 for r in results if r["action"] == "dry_run_payload" or r["action"] == "uploaded_api"),
        "ready_for_next_day": sum(1 for r in results if r["action"] == "ready_for_next_day"),
        "browser_queue": sum(1 for r in results if r["action"] == "browser_queue_checklist"),
        "needs_1time_auth": sum(1 for r in results if r["action"] == "needs_1time_auth"),
        "blocked_by_guard": sum(1 for r in results if r["action"] == "blocked_by_guard"),
        "results": results,
    }
    if execute_mode:
        # 실제 시도가 있었을 때만 큐·원장·카탈로그 기록
        bd.write_json(QUEUE_FILE, queue)
        bd.write_json(LEDGER_FILE, ledger)
        bd.write_json(bd.CATALOG_FILE, catalog)

    bd.write_json(REPORT_FILE, report)

    if args.json:
        print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=1))
        for r in results:
            print(json.dumps({k: v for k, v in r.items() if k not in ("payload", "browser_task")}, ensure_ascii=False))
        if args.verbose:
            for r in results:
                if r.get("payload"):
                    print("PAYLOAD " + r["queue_id"] + ": " + json.dumps(r["payload"], ensure_ascii=False, indent=1))
    else:
        print(f"[upload_dispatcher] mode={report['mode']} · network_calls={report['network_calls']}")
        print(f"  평가 {report['evaluated']}건 · API 대기 {sum(1 for r in results if r['upload_mode'] == 'api_ready')} · "
              f"브라우저 대기 {sum(1 for r in results if r['upload_mode'] == 'browser_queue')} · "
              f"1회 인증 필요 {sum(1 for r in results if r['upload_mode'] == 'needs_1time_auth')} · "
              f"차단 {report['blocked_by_guard']}")
        for r in results:
            icon = {"dry_run_payload": "🟡 API-DRY", "ready_for_next_day": "🕒 내일대기", "blocked_by_guard": "⛔", "browser_queue_checklist": "🖐 브라우저",
                    "needs_1time_auth": "🔑 1회인증", "uploaded_api": "✅ 업로드", "failed_api": "❌ 실패"}.get(r["action"], r["action"])
            print(f"  {icon:12s} {r['queue_id']:40s} {r['upload_mode']:16s} {r['queue_state']:18s} "
                  f"reasons={','.join(r['blocked_reasons']) or '-'}")
            g = r["guards"]
            print(f"               cap={g.get('daily_upload_cap')} eff={g.get('effective_daily_cap')} "
                  f"used={g.get('used_today_attempts')} remain={g.get('remaining_today')} "
                  f"cooldown={g.get('upload_cooldown_minutes')}분 risk={g.get('bulk_risk')}")
        if report["mode"] == "dry_run_no_token":
            print("  GUMROAD_ACCESS_TOKEN 이 없어 실제 업로드 없이 안전 종료했습니다.")
        elif report["mode"] == "dry_run":
            print("  --dry-run — 네트워크 요청 0건. 페이로드를 보려면 --verbose --json.")
        for r in results:
            if r.get("payload") and args.verbose:
                print("PAYLOAD " + r["queue_id"] + ": " + json.dumps(r["payload"], ensure_ascii=False, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="세계 K2 도서 업로드 디스패처 (기본 dry-run)")
    ap.add_argument("--dry-run", action="store_true", default=True, help="기본값 — 네트워크 요청 0건")
    ap.add_argument("--execute", action="store_true", help="실제 업로드 (GUMROAD_ACCESS_TOKEN 필요 · Gumroad API 만)")
    ap.add_argument("--book", help="book_id 필터")
    ap.add_argument("--store", help="store_id 필터")
    ap.add_argument("--json", action="store_true", help="JSON 요약 출력")
    ap.add_argument("--verbose", action="store_true", help="dry-run 페이로드 전체 출력")
    args = ap.parse_args(argv)
    if args.execute:
        args.dry_run = False
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
