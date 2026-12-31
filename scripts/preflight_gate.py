#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preflight_gate.py — 하이스루풋 글로벌 발행 10항목 PASS 게이트 + 언어 품질 검수 (L1~L4)

용도
  1) --scan   : 워크스페이스의 원고(global-cleaner catalog.json 의 acquired_books + classics-100
                extracted 폴더)를 전수 스캔해 10항목 게이트 + 언어 QA 결과를 남긴다.
                산출: preflight_results.json, editions_index.json (통과 판본만)
  2) --manifest <manifest.csv> : [피클→공용]_납품규격_manifest_v1.md 의 필수 13컬럼
                (title,author,translator,publisher,language,format,pages,price_usd,pdf_path,
                 cover_path,pd_evidence,ai_disclosure,created_at)을 그대로 읽어 검사한다.
                경로(pdf_path/cover_path)는 manifest.csv 가 있는 '납품/' 폴더 기준 상대경로.
  3) --json-out <path> : 결과 JSON 저장.

10항목 PASS 게이트
  1 title        제목 존재·플레이스홀더 아님·판본 언어 명시
  2 author_role  Author=원작 작가(고전에 해봄/Haebom 금지) · Translator/Editor=해봄(Haebom)
                 · Publisher=해봄 or Haebom 단독 (금지 브랜드 0건)
  3 cover        표지 파일 존재·열림·최소 해상도·단색/빈 표지 아님
  4 toc          목차 3항목 이상 (메타 toc 또는 PDF 책갈피/차례 텍스트)
  5 legal_notice 퍼블릭 도메인/저작권 고지 존재
  6 ai_disclosure AI 활용 고지 존재(플레이스홀더 아님)
  7 pd_evidence  PD 근거 존재 + 사후 70년(국내) + 초판 ≤1930(미국 95년 룰) 확인
  8 dedup        edition_id 고유 · PDF sha256 고유(제목만 바꾼 복제 차단) · (제목,언어) 고유
  9 pdf_exists   PDF 존재·열림·쪽수 ≥1
 10 size_price   쪽수 ≥30 · 파일 100KB~100MB · 가격이 장수×퀄리티 등급과 일치 · 실수령 ≥1,000원

언어 품질 검수 (추가 게이트, L1~L4 — FAIL 이 하나라도 있으면 발행 보류)
  L1 script_encoding  인코딩 깨짐(U+FFFD/□/mojibake) 0 · 판본 언어 문자 비율
  L2 glossary_terms   고유명사·용어 주석/용어집/해설 존재
  L3 mistranslation   오역·기계번역 신호(미번역 플레이스홀더, 반복문, 원문 잔존율)
  L4 localization     언어-가격-제목 정합(판본 언어 = 시장 언어), 현지화 표기 확인

이 스크립트는 외부 접속·업로드를 하지 않는다. 읽기/검사만 한다.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _find_ws(start: str) -> str:
    """워크스페이스 루트 탐색 — deliverables/high-throughput-distribution 에서도,
    repo 사본(repos/global-cleaner/scripts)에서도 같은 WS 를 찾는다."""
    p = start
    for _ in range(6):
        if os.path.isdir(os.path.join(p, "repos", "global-cleaner", "data", "book-distribution")) \
                or os.path.isdir(os.path.join(p, "deliverables", "classics-100")):
            return p
        p = os.path.dirname(p)
    return os.path.dirname(os.path.dirname(start))


WS = _find_ws(HERE)  # /workspace
GC_DIST = os.path.join(WS, "repos", "global-cleaner", "data", "book-distribution")
CATALOG = os.path.join(GC_DIST, "catalog.json")
CLASSICS = os.path.join(WS, "deliverables", "classics-100")

KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.date(2026, 12, 30)
KOREA_PD_DEATH_MAX = TODAY.year - 70   # 1956 (사후 70년 경과)
US_PD_PUB_MAX = TODAY.year - 96        # 1930 (1930년 이전 출판 = 95년 룰 PD)

# 브랜드 규칙
ALLOWED_PUBLISHERS = {"해봄", "haebom"}
# 금지 표기 (메타데이터·리스팅에서 즉시 탈락)
FORBIDDEN_BRAND_TERMS = [
    "해봄 출판사", "Haebom Publishing", "머니아카이브랩", "MoneyArchiveLab",
]
# 구(舊) 임프린트 — 책 실물(PDF 본문·판권지)에 남아 있으면 '브랜드 교체(HOLD)' 대상
LEGACY_BRAND_TERMS = ["웹툴마켓", "WebToolMarket", "마음백과", "maeumbaekgwa"]
# 내부 산출물·가격 오기·개발 문구 — PDF 실물(전 쪽)에 있으면 발행 불가
# (Proof 는 대소문자 구분: 소문자 proof 는 영문 본문의 일반 어휘)
ARTIFACT_TERMS = ["$0.00", "Proof", "Hydrator", "Hydration", "HYDRATION", "build_full_pdf",
                  "src/stories", "--fetch", "Text Slot", "TEXT SLOT", "not yet hydrated",
                  "omitted from automated assembly", "HYDRATION_SLOT_PLACEHOLDER"]
PLACEHOLDER_TERMS = ["tbd", "todo", "lorem ipsum", "placeholder", "제목 없음", "untitled", "미정"]

# 장수×퀄리티 차등 가격표 (2026-12-29 확정)
TIERS = [
    {"tier": "light", "pages_min": 30, "pages_max": 99, "usd": 2.99, "krw": 2900},
    {"tier": "standard", "pages_min": 100, "pages_max": 159, "usd": 3.99, "krw": 4900},
    {"tier": "featured", "pages_min": 160, "pages_max": 239, "usd": 4.99, "krw": 6900},
    {"tier": "premium", "pages_min": 240, "pages_max": 99999, "usd": 6.99, "krw": 7900},
]
KRW_PER_USD = 1350.0

SCRIPT_TESTS = {
    "ko": ("hangul", 0.45),
    "en": ("latin", 0.80),
    "ja": ("kana", 0.05),
    "zh-Hans": ("han", 0.45),
    "zh-Hant": ("han", 0.45),
    "hi": ("devanagari", 0.45),
    "ta": ("tamil", 0.45),
    "es": ("latin", 0.75),
    "fr": ("latin", 0.75),
    "de": ("latin", 0.75),
    "pt": ("latin", 0.75),
}

RE_HANGUL = re.compile(r"[\uac00-\ud7a3]")
RE_LATIN = re.compile(r"[A-Za-z\u00c0-\u024f]")
RE_KANA = re.compile(r"[\u3040-\u30ff]")
RE_HAN = re.compile(r"[\u4e00-\u9fff]")
RE_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
RE_TAMIL = re.compile(r"[\u0b80-\u0bff]")
RE_CYR = re.compile(r"[\u0400-\u04ff]")


def now_iso() -> str:
    return dt.datetime.now(KST).isoformat(timespec="seconds")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def script_counts(text: str) -> dict:
    return {
        "hangul": len(RE_HANGUL.findall(text)),
        "latin": len(RE_LATIN.findall(text)),
        "kana": len(RE_KANA.findall(text)),
        "han": len(RE_HAN.findall(text)),
        "devanagari": len(RE_DEVANAGARI.findall(text)),
        "tamil": len(RE_TAMIL.findall(text)),
        "cyrillic": len(RE_CYR.findall(text)),
    }


# ── PDF / 이미지 유틸 ──────────────────────────────────────────────────────────
def read_pdf(path: str, full: bool = True) -> dict:
    """PDF 텍스트 + 쪽수 + 책갈피 목차.

    full=True(기본): **전 쪽(100%)** 텍스트를 읽는다 (쪽별 텍스트는 page_texts 에 보관).
    이전 구현은 앞 8쪽 + 뒤 3쪽 + n//15 간격 표본만 읽어 p12·p122 같은 쪽의 적발을 놓쳤다.
    """
    out = {"ok": False, "pages": None, "toc": [], "text": "", "page_texts": {}, "error": None}
    try:
        import fitz  # PyMuPDF
    except Exception as e:  # pragma: no cover
        out["error"] = f"fitz import 실패: {e}"
        return out
    try:
        doc = fitz.open(path)
        n = doc.page_count
        out["pages"] = n
        try:
            out["toc"] = [t[1] for t in doc.get_toc() if len(t) > 1 and t[1]]
        except Exception:
            out["toc"] = []
        # 전 쪽(100%) 스캔 — 표본 맹점 제거
        if full:
            idx = set(range(n))
        else:  # (레거시) 앞 8쪽 + 뒤 3쪽 + 균등 샘플 15쪽
            idx = set(range(min(8, n))) | set(range(max(0, n - 3), n))
            step = max(1, n // 15)
            idx |= set(range(0, n, step))
        chunks = []
        for i in sorted(idx):
            try:
                t = doc.load_page(i).get_text("text")
            except Exception:
                continue
            chunks.append(t)
            out["page_texts"][i + 1] = t
        out["text"] = "\n".join(chunks)
        doc.close()
        out["ok"] = True
    except Exception as e:
        out["error"] = f"PDF 열기 실패: {e}"
    return out


def read_cover(path: str) -> dict:
    out = {"ok": False, "width": None, "height": None, "std": None, "error": None}
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            im = im.convert("RGB")
            out["width"], out["height"] = im.size
            g = im.convert("L").resize((64, 64))
            out["std"] = round(ImageStat.Stat(g).stddev[0], 2)
        out["ok"] = True
    except Exception as e:
        out["error"] = str(e)
    return out


# ── 스캔: 카탈로그 + extracted 원고 ─────────────────────────────────────────────
def _tier_for_pages(pages: int):
    for t in TIERS:
        if t["pages_min"] <= pages <= t["pages_max"]:
            return t
    return None


def load_catalog():
    with open(CATALOG, encoding="utf-8") as f:
        return json.load(f)


def editions_from_catalog(cat: dict) -> list:
    eds = []
    for b in cat.get("acquired_books", []):
        files = {f.get("kind"): f for f in b.get("files", [])}
        pdf = files.get("pdf")
        cover = files.get("cover")
        if not pdf:
            continue
        for e in b.get("editions", []):
            if e.get("status") not in ("ready", "fix_needed"):
                continue
            is_en = e.get("language") == "en"
            title = b.get("title_en") if is_en and b.get("title_en") else b.get("title_kr")
            author = b.get("author_en") if is_en else b.get("author_kr")
            eds.append({
                "edition_id": e.get("edition_id"),
                "work_id": b.get("book_id"),
                "title": title,
                "title_ko": b.get("title_kr"),
                "author": author,
                "author_ko": b.get("author_kr"),
                "translator": (b.get("translator_en") if is_en else b.get("translator_kr")) or "해봄",
                "publisher": b.get("publisher_brand") or "해봄",
                "language": e.get("language") or b.get("language"),
                "format": "pdf",
                "pages": b.get("pages"),
                "price_usd": (b.get("price") or {}).get("usd"),
                "price_krw": (b.get("price") or {}).get("krw"),
                "tier_expected": (b.get("price") or {}).get("tier"),
                "pdf_path": os.path.join(WS, pdf.get("workspace_path", "")),
                "cover_path": os.path.join(WS, (cover or {}).get("workspace_path", "")),
                "pdf_bytes": pdf.get("bytes"),
                "pdf_sha256": pdf.get("sha256"),
                "cover_sha256": (cover or {}).get("sha256"),
                "pd_evidence": " | ".join(x for x in [b.get("pd_basis"), b.get("pd_statement_ko") if not is_en else b.get("pd_statement_en")] if x),
                "death_year": b.get("death_year"),
                "ai_disclosure": (b.get("ai_disclosure_en") if is_en else b.get("ai_disclosure_ko")) or "",
                "toc": b.get("toc") or [],
                "review_status": b.get("review_status"),
                "source": "catalog.acquired_books",
                "muse_dedup": b.get("muse_dedup"),
            })
    return eds


def _guess_meta_from_md(extracted_dir: str, pdf_name: str) -> dict:
    """catalog 에 없는 extracted 원고의 메타를 README/listing md 에서 대략 추출(게이트 판정용)."""
    meta = {"title": None, "author": None, "translator": None, "publisher": None,
            "price_usd": None, "pd_evidence": "", "ai_disclosure": "", "toc": []}
    mds = []
    try:
        for fn in sorted(os.listdir(extracted_dir)):
            if fn.lower().endswith(".md"):
                mds.append(os.path.join(extracted_dir, fn))
    except Exception:
        return meta
    text_all = ""
    for p in mds:
        try:
            text_all += "\n" + open(p, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
    def grab(patterns):
        for pat in patterns:
            m = re.search(pat, text_all, re.I)
            if m:
                return m.group(1).strip().strip("*` ")
        return None
    meta["title"] = grab([r"\*\*Book Title:\*\*\s*(.+)", r"도서명\*\*[:\s]*\|?\s*(.+)", r"#\s*(.+?)\s*—"])
    meta["author"] = grab([r"\*\*Author:\*\*\s*(.+)", r"\|\s*\*\*지은이\*\*\s*\|\s*(.+)", r"지은이\*\*[:\s]*\|?\s*(.+)"])
    meta["translator"] = grab([r"\*\*Translator[^:]*:\*\*\s*(.+)", r"엮음\s*·\s*번역\*\*\s*\|\s*(.+)", r"번역\*\*[:\s]*\|?\s*(.+)"])
    meta["publisher"] = grab([r"\*\*(?:Imprint / Publisher|Publisher / Brand|Brand / Publisher|Imprint|Publisher):\*\*\s*(.+)",
                              r"발행처\s*/\s*브랜드\*\*[:\s]*\|?\s*(.+)", r"발행처\(브랜드\)\*\*[:\s]*\|?\s*(.+)",
                              r"브랜드\s*/\s*발행처\*\*[:\s]*\|?\s*(.+)", r"발행처\*\*[:\s]*\|?\s*(.+)"])
    price = grab([r"\*\*(?:Suggested Retail Price|Suggested Price|Target Price|Edition Price|배포 정가|정가|가격)[^:]*:\*\*\s*([^\n]+)",
                  r"정가\*\*[:\s]*\|?\s*([^\n]+)", r"정가\s*/\s*배포가\*\*[:\s]*\|?\s*([^\n]+)"])
    meta["price_raw"] = price
    m = re.search(r"\$\s?(\d+(?:\.\d+)?)", price or "")
    meta["price_usd"] = float(m.group(1)) if m else 0.0
    # PD 근거 / AI 고지 문단
    for kw in ("Public Domain", "퍼블릭 도메인", "공공저작물", "저작권"):
        if kw.lower() in text_all.lower():
            meta["pd_evidence"] = text_all[:4000]
            break
    for kw in ("AI Disclosure", "AI 활용", "AI 투명성", "생성형 AI", "AI-assisted", "AI-generated"):
        if kw.lower() in text_all.lower():
            meta["ai_disclosure"] = text_all[:4000]
            break
    # 목차 후보: README 의 목차 불릿
    toc_lines = re.findall(r"^\s*[-*]\s*(?:\d{2}\.\s*)?(.+?)\s*—\s*p\.?\s*\d+", text_all, re.M)
    meta["toc"] = toc_lines[:40]
    return meta


def editions_from_extracted(catalog_eds: list, cat: dict) -> list:
    """classics-100/*/extracted 안의 PDF 중 카탈로그에 없는 것을 추가 스캔."""
    known_paths = {os.path.realpath(e["pdf_path"]) for e in catalog_eds}
    known_works = {e.get("work_id") for e in catalog_eds}
    out = []
    try:
        dirs = sorted(os.listdir(CLASSICS))
    except Exception:
        return out
    for d in dirs:
        base = os.path.join(CLASSICS, d)
        ed = os.path.join(base, "extracted")
        if not os.path.isdir(ed):
            continue
        if d in known_works:
            continue  # 카탈로그(acquired)에 이미 있는 원고 — 중복 스캔 방지
        pdfs = [f for f in os.listdir(ed) if f.lower().endswith(".pdf")]
        if not pdfs:
            continue
        # 가장 큰 본문 PDF 선택 (layout_preview 제외)
        pdfs = [p for p in pdfs if "preview" not in p.lower()] or pdfs
        pdf = max(pdfs, key=lambda p: os.path.getsize(os.path.join(ed, p)))
        pdf_path = os.path.join(ed, pdf)
        if os.path.realpath(pdf_path) in known_paths:
            continue
        covers = [f for f in os.listdir(ed) if f.lower().endswith((".png", ".jpg", ".jpeg"))
                  and ("cover" in f.lower() or "표지" in f)]
        cover_path = os.path.join(ed, covers[0]) if covers else ""
        lang = "en" if d.startswith("en") else "ko"
        meta = _guess_meta_from_md(ed, pdf)
        out.append({
            "edition_id": f"{d}-{lang}-extracted",
            "work_id": d,
            "title": meta["title"] or d,
            "title_ko": meta["title"] if lang == "ko" else None,
            "author": meta["author"] or "",
            "author_ko": meta["author"] if lang == "ko" else None,
            "translator": meta["translator"] or "",
            "publisher": meta["publisher"] or "",
            "language": lang,
            "format": "pdf",
            "pages": None,
            "price_usd": meta["price_usd"],
            "price_krw": None,
            "tier_expected": None,
            "pdf_path": pdf_path,
            "cover_path": cover_path,
            "pdf_bytes": os.path.getsize(pdf_path),
            "pdf_sha256": None,
            "cover_sha256": None,
            "pd_evidence": meta["pd_evidence"][:1200],
            "death_year": None,
            "ai_disclosure": meta["ai_disclosure"][:1200],
            "toc": meta["toc"],
            "review_status": "unreviewed",
            "source": "classics-100.extracted",
            "muse_dedup": None,
        })
    return out


def find_term_pages(page_texts: dict, terms: list) -> dict:
    """쪽별 텍스트에서 terms 를 찾아 {term: [쪽번호,...]} 반환 (대소문자 구분)."""
    hits = {}
    for term in terms:
        pages = [p for p in sorted(page_texts) if term in page_texts[p]]
        if pages:
            hits[term] = pages
    return hits


# ── 게이트 판정 ────────────────────────────────────────────────────────────────
def check_edition(ed: dict, seen_ids: dict, seen_sha: dict, seen_title_lang: dict) -> dict:
    checks = {}
    lqa = {}

    def put(k, ok, detail=""):
        checks[k] = {"ok": bool(ok), "detail": detail}

    pdf_path = ed.get("pdf_path") or ""
    cover_path = ed.get("cover_path") or ""
    pdf_exists_on_disk = bool(pdf_path) and os.path.isfile(pdf_path)
    pdf = read_pdf(pdf_path) if pdf_exists_on_disk else {"ok": False, "pages": None, "toc": [], "text": "", "error": "파일 없음"}
    pages = ed.get("pages") or pdf.get("pages")
    text = pdf.get("text") or ""
    low = text.lower()
    meta_text = " ".join(str(ed.get(k) or "") for k in ("title", "author", "translator", "publisher",
                                                         "pd_evidence", "ai_disclosure"))
    meta_low = meta_text.lower()
    all_low = low + "\n" + meta_low

    # 1 title
    title = (ed.get("title") or "").strip()
    title_ok = (1 <= len(title) <= 200) and not any(p in title.lower() for p in PLACEHOLDER_TERMS)
    put("1_title", title_ok, title[:120] if title_ok else f"제목 누락/불량: {title!r}")

    # 2 author_role + publisher
    author = (ed.get("author") or "").strip()
    translator = (ed.get("translator") or "").strip()
    publisher = (ed.get("publisher") or "").strip()
    publisher_ok = publisher.lower() in ALLOWED_PUBLISHERS
    author_is_brand = author.lower() in ("해봄", "haebom")
    translator_ok = ("해봄" in translator) or ("haebom" in translator.lower())
    forbidden_hits = [t for t in FORBIDDEN_BRAND_TERMS if t.lower() in meta_low or t.lower() in low]
    author_ok = bool(author) and not author_is_brand and translator_ok and publisher_ok and not forbidden_hits
    det2 = f"author={author[:40]!r} translator={translator[:40]!r} publisher={publisher!r}"
    if forbidden_hits:
        det2 += f" | 금지 브랜드 검출: {forbidden_hits[:3]}"
    put("2_author_role", author_ok, det2)

    # 3 cover
    if cover_path and os.path.isfile(cover_path):
        ci = read_cover(cover_path)
        cover_ok = bool(ci["ok"] and ci["width"] and ci["width"] >= 800 and ci["height"] >= 1000 and (ci["std"] or 0) >= 3.0)
        det3 = f"{os.path.basename(cover_path)} {ci.get('width')}x{ci.get('height')} std={ci.get('std')}"
        if not ci["ok"]:
            det3 += f" 오류={ci.get('error')}"
    else:
        cover_ok = False
        det3 = "표지 파일 없음"
    put("3_cover", cover_ok, det3)

    # 4 toc
    toc_meta = ed.get("toc") or []
    toc_pdf = pdf.get("toc") or []
    toc_text_hit = any(k in low for k in ("차례", "목차", "contents", "table of contents"))
    toc_n = max(len(toc_meta), len(toc_pdf))
    toc_ok = toc_n >= 3 or (toc_text_hit and toc_n >= 1) or (toc_text_hit and len(re.findall(r"\b\d{1,3}\b", text[:3000])) >= 5)
    put("4_toc", toc_ok, f"메타 {len(toc_meta)}항목 · PDF책갈피 {len(toc_pdf)}항목 · 차례텍스트={toc_text_hit}")

    # 5 legal notice
    legal_keys = ("public domain", "퍼블릭 도메인", "공공저작물", "저작권", "copyright", "판권")
    legal_ok = any(k in all_low for k in legal_keys) and bool(ed.get("pd_evidence"))
    put("5_legal_notice", legal_ok, "PD/저작권 고지 문구 " + ("확인" if legal_ok else "없음"))

    # 6 ai disclosure
    ai_text = (ed.get("ai_disclosure") or "").strip()
    ai_hits = any(k in ai_text.lower() for k in ("ai", "인공지능")) and any(
        k in ai_text.lower() for k in ("활용", "고지", "투명성", "assist", "generat", "보조", "번역"))
    ai_ok = len(ai_text) >= 20 and ai_hits and not any(p in ai_text.lower() for p in ("tbd", "todo", "placeholder"))
    put("6_ai_disclosure", ai_ok, ai_text[:100].replace("\n", " "))

    # 7 pd evidence
    pd_text = (ed.get("pd_evidence") or "")
    death = ed.get("death_year")
    years = [int(y) for y in re.findall(r"\b(1[6-9]\d{2}|20[0-2]\d)\b", pd_text)]
    kr_ok = (death is not None and int(death) <= KOREA_PD_DEATH_MAX)
    us_ok = (death is not None and int(death) <= US_PD_PUB_MAX) or any(y <= US_PD_PUB_MAX for y in years)
    if death is None:
        # extracted·manifest 원고: pd 문구에 몰년/초판 연도가 있으면 인정
        m = re.search(r"(?:died|사망|별세|deceased)\D{0,20}(1[6-9]\d{2}|20[0-2]\d)", pd_text, re.I)
        m_rev = re.search(r"(1[6-9]\d{2}|20[0-2]\d)\s*년?\s*(?:별세|사망|작고|died)", pd_text, re.I)
        if m:
            death = int(m.group(1))
        elif m_rev:
            death = int(m_rev.group(1))
        else:
            m2 = re.search(r"(1[6-9]\d{2})\s*[–\-~]\s*(19\d{2})", pd_text)
            if m2:
                death = int(m2.group(2))
        if death is not None:
            kr_ok = death <= KOREA_PD_DEATH_MAX
            us_ok = death <= US_PD_PUB_MAX or any(y <= US_PD_PUB_MAX for y in years)
    pd_ok = bool(pd_text) and kr_ok and us_ok
    put("7_pd_evidence", pd_ok, f"death={death} KR≤{KOREA_PD_DEATH_MAX}:{kr_ok} US≤{US_PD_PUB_MAX}:{us_ok}")

    # 8 dedup
    eid = ed.get("edition_id") or ""
    sha = ed.get("pdf_sha256")
    if pdf_exists_on_disk:
        try:
            sha = sha or sha256_file(pdf_path)
        except Exception:
            pass
    dup_reasons = []
    if eid and eid in seen_ids:
        dup_reasons.append(f"edition_id 중복:{eid}")
    if sha and sha in seen_sha:
        dup_reasons.append(f"동일 PDF 해시(복제):{seen_sha[sha]}")
    tl = ((title or "").strip().lower(), (ed.get("language") or "").lower())
    if tl[0] and tl in seen_title_lang:
        dup_reasons.append(f"제목+언어 중복:{seen_title_lang[tl]}")
    if eid:
        seen_ids[eid] = True
    if sha:
        seen_sha.setdefault(sha, eid)
    if tl[0]:
        seen_title_lang.setdefault(tl, eid)
    put("8_dedup", not dup_reasons, "; ".join(dup_reasons) or "중복 0")

    # 9 pdf exists
    put("9_pdf_exists", pdf_exists_on_disk and bool(pdf.get("ok")) and bool(pages and pages >= 1),
        f"{os.path.basename(pdf_path)} pages={pages}" + (f" 오류={pdf.get('error')}" if pdf.get('error') else ""))

    # 10 size_price
    size = ed.get("pdf_bytes") or (os.path.getsize(pdf_path) if pdf_exists_on_disk else 0)
    price_usd = ed.get("price_usd")
    tier = _tier_for_pages(int(pages)) if pages else None
    price_ok = bool(tier and price_usd is not None and abs(float(price_usd) - tier["usd"]) < 0.01)
    # 실수령 하한 (Gumroad 보수 모델 0.871P − $0.80, W-8BEN −10%, 1350원/$)
    net_krw = None
    if price_usd:
        net_krw = round((float(price_usd) * KRW_PER_USD * 0.871 - 0.80 * KRW_PER_USD) * 0.9)
    size_ok = bool(pages and int(pages) >= 30 and 100_000 <= size <= 100_000_000)
    net_ok = net_krw is not None and net_krw >= 1000
    put("10_size_price", bool(size_ok and price_ok and net_ok),
        f"pages={pages} bytes={size} price_usd={price_usd} tier_usd={tier['usd'] if tier else None} net≈{net_krw}원")

    # ── 언어 품질 검수 L1~L4 ────────────────────────────────────────────────
    lang = (ed.get("language") or "").lower()
    sc = script_counts(text) if text else {k: 0 for k in ("hangul", "latin", "kana", "han", "devanagari", "tamil", "cyrillic")}
    bad_enc = text.count("\ufffd") + text.count("□")
    mojibake = len(re.findall(r"[ÃÂìíð][¡-¿]|â€|ã€", text))
    total_letters = sum(sc.values())
    ratio = (sc.get("hangul", 0) / total_letters) if "ko" == lang and total_letters else None
    l1_ok = bool(text) and bad_enc == 0 and mojibake == 0
    l1_detail = f"깨짐문자={bad_enc} mojibake={mojibake} scripts={sc}"
    if lang in SCRIPT_TESTS and total_letters:
        kind, thr = SCRIPT_TESTS[lang]
        r = sc.get(kind, 0) / total_letters
        l1_detail += f" {kind}_ratio={r:.2f}(≥{thr})"
        if r < thr:
            l1_ok = False
    elif lang not in SCRIPT_TESTS:
        l1_ok = False
        l1_detail += f" 미지원 언어코드={lang}"
    lqa["L1_script_encoding"] = {"ok": l1_ok, "detail": l1_detail}

    # L2 용어집/해설
    gl_keys = ("어휘", "용어", "주석", "해설", "glossary", "vocabulary", "annotat", "주")
    l2_hit = any(k in low for k in gl_keys) or any(k in " ".join(toc_meta).lower() for k in gl_keys)
    lqa["L2_glossary_terms"] = {"ok": bool(l2_hit), "detail": "용어/어휘 주석·해설 " + ("확인" if l2_hit else "없음")}

    # L3 오역·기계번역 신호
    l3_bad = [p for p in ("todo", "tbd", "lorem ipsum", "placeholder", "proof copy", "draft only", "미완성 초안") if p in low]
    sents = [s.strip() for s in re.split(r"[.!?。\n]+", text) if len(s.strip()) > 25]
    dup_ratio = 0.0
    if len(sents) >= 20:
        dup_ratio = 1 - (len(set(sents)) / len(sents))
    latin_ratio = (sc.get("latin", 0) / total_letters) if total_letters else 0.0
    l3_ok = (not l3_bad) and dup_ratio < 0.30
    if lang == "ko" and total_letters > 2000 and latin_ratio > 0.35:
        l3_ok = False
    lqa["L3_mistranslation"] = {"ok": l3_ok, "detail": f"placeholder={l3_bad} 반복문비율={dup_ratio:.2f} 라틴문자비율={latin_ratio:.2f}"}

    # L4 현지화(언어-제목-가격 정합)
    l4_ok = True; l4d = []
    if lang == "ko" and ed.get("price_krw") and tier and int(ed["price_krw"]) != tier["krw"]:
        l4_ok = False; l4d.append(f"ko 가격 불일치({ed['price_krw']}≠{tier['krw']})")
    if lang == "en" and price_usd and tier and abs(float(price_usd) - tier["usd"]) >= 0.01:
        l4_ok = False; l4d.append(f"en 가격 불일치")
    tsc = script_counts(title)
    if lang == "ko" and tsc["hangul"] < 2:
        l4_ok = False; l4d.append("ko 제목에 한글 없음")
    if lang == "en" and tsc["latin"] < 2:
        l4_ok = False; l4d.append("en 제목에 라틴문자 없음")
    l4d.append(f"lang={lang} title_scripts={tsc}")
    lqa["L4_localization"] = {"ok": l4_ok, "detail": "; ".join(l4d)}

    # ── B1 브랜드 실물 검수 (PDF 본문·판권지에 구 임프린트 잔존 여부) ──────────
    page_texts = pdf.get("page_texts") or {}
    legacy_pages = find_term_pages(page_texts, LEGACY_BRAND_TERMS) if page_texts else {}
    legacy_hits = {t: low.count(t.lower()) for t in LEGACY_BRAND_TERMS if t.lower() in low}
    if legacy_pages:
        brand_artifact = {"ok": False, "detail": "PDF 본문 내 구 브랜드(쪽): " + json.dumps(legacy_pages, ensure_ascii=False)}
    elif legacy_hits:
        brand_artifact = {"ok": False, "detail": "PDF 본문 내 구 브랜드: " + json.dumps(legacy_hits, ensure_ascii=False)}
    else:
        brand_artifact = {"ok": True, "detail": "PDF 본문 브랜드 깨끗(전 쪽 스캔)"}

    artifact_pages = find_term_pages(page_texts, ARTIFACT_TERMS) if page_texts else {}
    artifact_hits = {t: low.count(t) for t in ARTIFACT_TERMS if t in text}
    artifact_gate = {
        "ok": not artifact_pages and not artifact_hits,
        "detail": ("PDF 본문 내 내부 산출물·가격 오기(쪽): " + json.dumps(artifact_pages, ensure_ascii=False))
                  if (artifact_pages or artifact_hits) else "내부 산출물·가격 오기 0건(전 쪽 스캔)",
    }

    gate_failed = [k for k, v in checks.items() if not v["ok"]]
    lqa_failed = [k for k, v in lqa.items() if not v["ok"]]
    hold_reasons = []
    if not gate_failed and not lqa_failed and not brand_artifact["ok"]:
        hold_reasons.append("B1_brand_artifact")
    if not gate_failed and not lqa_failed and not artifact_gate["ok"]:
        hold_reasons.append("B2_artifact_or_price_text")
    verdict = "FAIL" if (gate_failed or lqa_failed) else ("HOLD" if hold_reasons else "PASS")
    return {
        "edition_id": ed.get("edition_id"),
        "work_id": ed.get("work_id"),
        "title": ed.get("title"),
        "author": ed.get("author"),
        "language": ed.get("language"),
        "format": ed.get("format"),
        "pages": pages,
        "price_usd": price_usd,
        "price_krw": ed.get("price_krw"),
        "pdf_path": pdf_path,
        "cover_path": cover_path,
        "pdf_sha256": sha,
        "gate_score": f"{10 - len(gate_failed)}/10",
        "checks": checks,
        "language_qa": lqa,
        "brand_artifact": brand_artifact,
        "artifact_gate": artifact_gate,
        "gate_failed": gate_failed,
        "lqa_failed": lqa_failed,
        "hold_reasons": hold_reasons,
        "verdict": verdict,
        "source": ed.get("source"),
        "review_status": ed.get("review_status"),
        "muse_dedup_status": (ed.get("muse_dedup") or {}).get("status"),
    }


# ── manifest.csv (13컬럼 v1) 처리 ───────────────────────────────────────────────
MANIFEST_COLUMNS = ["title", "author", "translator", "publisher", "language", "format", "pages",
                    "price_usd", "pdf_path", "cover_path", "pd_evidence", "ai_disclosure", "created_at"]


def load_manifest(csv_path: str) -> list:
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = [c.strip() for c in (reader.fieldnames or [])]
        missing = [c for c in MANIFEST_COLUMNS if c not in cols]
        if missing:
            raise ValueError(f"manifest 필수 13컬럼 누락: {missing} (found={cols})")
        rows = []
        for i, r in enumerate(reader, start=2):
            row = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            row["_row"] = i
            rows.append(row)
    return rows


def manifest_row_to_edition(row: dict, base_dir: str) -> dict:
    def resolve(p):
        if not p:
            return ""
        p = p.replace("\\", "/")
        if p.startswith("납품/"):
            p = p[len("납품/"):]
        cand = os.path.join(base_dir, p)
        return os.path.abspath(cand)
    pdf_path = resolve(row.get("pdf_path", ""))
    cover_path = resolve(row.get("cover_path", ""))
    try:
        pages = int(float(row.get("pages") or 0)) or None
    except Exception:
        pages = None
    try:
        price_usd = float(row.get("price_usd") or 0)
    except Exception:
        price_usd = None
    lid = f"{row.get('language')}|{os.path.basename(pdf_path)}|{row.get('created_at')}"
    return {
        "edition_id": "mf-" + hashlib.sha1(lid.encode()).hexdigest()[:12],
        "work_id": row.get("title"),
        "title": row.get("title"),
        "title_ko": row.get("title") if row.get("language") == "ko" else None,
        "author": row.get("author"),
        "author_ko": row.get("author") if row.get("language") == "ko" else None,
        "translator": row.get("translator"),
        "publisher": row.get("publisher"),
        "language": row.get("language"),
        "format": row.get("format"),
        "pages": pages,
        "price_usd": price_usd,
        "price_krw": None,
        "tier_expected": None,
        "pdf_path": pdf_path,
        "cover_path": cover_path,
        "pdf_bytes": os.path.getsize(pdf_path) if pdf_path and os.path.isfile(pdf_path) else 0,
        "pdf_sha256": None,
        "cover_sha256": None,
        "pd_evidence": row.get("pd_evidence"),
        "death_year": None,
        "ai_disclosure": row.get("ai_disclosure"),
        "toc": [],
        "review_status": "manifest_v1",
        "source": f"manifest:{os.path.basename(os.path.dirname(base_dir)) or base_dir}",
        "muse_dedup": None,
        "_row": row.get("_row"),
        "_created_at": row.get("created_at"),
    }


# ── 실행 ──────────────────────────────────────────────────────────────────────
def run_scan() -> dict:
    cat = load_catalog()
    eds = editions_from_catalog(cat)
    eds += editions_from_extracted(eds, cat)
    seen_ids, seen_sha, seen_tl = {}, {}, {}
    results = [check_edition(e, seen_ids, seen_sha, seen_tl) for e in eds]
    passed = [r for r in results if r["verdict"] == "PASS"]
    held = [r for r in results if r["verdict"] == "HOLD"]
    failed = [r for r in results if r["verdict"] == "FAIL"]
    summary = {
        "total": len(results),
        "pass": len(passed),
        "hold": len(held),
        "fail": len(failed),
        "pass_by_lang": {},
        "hold_by_lang": {},
        "fail_reasons": {},
        "hold_reasons": {},
    }
    for r in passed:
        summary["pass_by_lang"][r["language"]] = summary["pass_by_lang"].get(r["language"], 0) + 1
    for r in held:
        summary["hold_by_lang"][r["language"]] = summary["hold_by_lang"].get(r["language"], 0) + 1
        for h in r["hold_reasons"]:
            summary["hold_reasons"][h] = summary["hold_reasons"].get(h, 0) + 1
    for r in failed:
        for f in (r["gate_failed"] + r["lqa_failed"]):
            summary["fail_reasons"][f] = summary["fail_reasons"].get(f, 0) + 1
    return {"generated_at": now_iso(), "gate_version": "1.1",
            "rules": {"korea_pd_death_max": KOREA_PD_DEATH_MAX, "us_pd_publish_max": US_PD_PUB_MAX,
                      "tiers": TIERS, "krw_per_usd": KRW_PER_USD},
            "summary": summary, "results": results}


def run_manifest(csv_path: str) -> dict:
    csv_path = os.path.abspath(csv_path)
    base_dir = os.path.dirname(csv_path)   # '납품/' 폴더
    rows = load_manifest(csv_path)
    # 같은 배치 안에서 중복 검사
    seen_ids, seen_sha, seen_tl = {}, {}, {}
    results = []
    for row in rows:
        ed = manifest_row_to_edition(row, base_dir)
        res = check_edition(ed, seen_ids, seen_sha, seen_tl)
        res["manifest_row"] = row.get("_row")
        res["created_at"] = row.get("created_at")
        results.append(res)
    passed = [r for r in results if r["verdict"] == "PASS"]
    return {"generated_at": now_iso(), "gate_version": "1.1", "manifest": csv_path,
            "manifest_columns": MANIFEST_COLUMNS,
            "summary": {"total": len(results), "pass": len(passed), "fail": len(results) - len(passed)},
            "results": results}


def editions_index_from(results: list) -> dict:
    """스케줄러가 바로 먹는 통과 판본 인덱스 (+ HOLD 판본은 별도 목록)."""
    items, holds = [], []
    for r in results:
        base = {
            "edition_id": r["edition_id"], "work_id": r["work_id"], "title": r["title"],
            "author": r["author"], "language": r["language"], "format": r["format"],
            "pages": r["pages"], "price_usd": r["price_usd"], "price_krw": r["price_krw"],
            "pdf_path": r["pdf_path"], "cover_path": r["cover_path"], "pdf_sha256": r["pdf_sha256"],
            "gate_score": r["gate_score"],
        }
        if r["verdict"] == "PASS":
            base["verdict"] = "PASS"
            items.append(base)
        elif r["verdict"] == "HOLD":
            base["verdict"] = "HOLD"
            base["hold_reasons"] = r["hold_reasons"]
            base["brand_artifact"] = r["brand_artifact"]["detail"]
            holds.append(base)
    return {"generated_at": now_iso(), "count": len(items), "editions": items,
            "hold_count": len(holds), "hold_editions": holds}


def main():
    ap = argparse.ArgumentParser(description="10항목 PASS 게이트 + 언어 품질 검수 (L1~L4)")
    ap.add_argument("--scan", action="store_true", help="워크스페이스 원고 전수 스캔")
    ap.add_argument("--manifest", help="납품/manifest.csv 경로 (13컬럼 v1)")
    ap.add_argument("--json-out", default=None, help="결과 JSON 경로")
    ap.add_argument("--index-out", default=None, help="통과 판본 인덱스 JSON 경로")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not args.scan and not args.manifest:
        ap.error("--scan 또는 --manifest <csv> 를 지정하세요")

    if args.scan:
        out = run_scan()
        json_out = args.json_out or os.path.join(HERE, "preflight_results.json")
        index_out = args.index_out or os.path.join(HERE, "editions_index.json")
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        with open(index_out, "w", encoding="utf-8") as f:
            json.dump(editions_index_from(out["results"]), f, ensure_ascii=False, indent=2)
        if not args.quiet:
            s = out["summary"]
            print(f"[scan] total={s['total']} PASS={s['pass']} HOLD={s['hold']} FAIL={s['fail']} by_lang={s['pass_by_lang']} hold_by_lang={s['hold_by_lang']}")
            print(f"[scan] fail_reasons={json.dumps(s['fail_reasons'], ensure_ascii=False)}")
            print(f"[scan] wrote {json_out}")
            print(f"[scan] wrote {index_out}")
        return 0 if out["summary"]["fail"] == 0 else 0

    if args.manifest:
        out = run_manifest(args.manifest)
        json_out = args.json_out or os.path.join(HERE, "preflight_manifest_result.json")
        with open(json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        if not args.quiet:
            s = out["summary"]
            print(f"[manifest] {args.manifest}: total={s['total']} PASS={s['pass']} FAIL={s['fail']}")
            for r in out["results"]:
                print(f"  row{r.get('manifest_row')} {r['verdict']} {r.get('title','')[:44]!r} lang={r['language']} "
                      f"gate={r['gate_score']} failed={r['gate_failed'] + r['lqa_failed']}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
