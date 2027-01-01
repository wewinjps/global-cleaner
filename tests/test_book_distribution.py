#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""세계 K2 도서 판매처·입점 전담 파이프 — 단위 테스트 (표준 라이브러리 unittest)."""
import contextlib
import copy
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import book_distribution as bd  # noqa: E402
import upload_dispatcher as ud  # noqa: E402

KST = bd.KST
DIST_KEYS = ["DIST", "STORES_FILE", "CATALOG_FILE", "QUEUE_FILE", "DISCOVERY_FILE", "SUMMARY_FILE",
             "PRICE_CHECK_FILE", "VERIFY_FILE", "LISTINGS_DIR", "CATALOG_DIR", "ACQUIRED_DIR", "README_DIST"]


@contextlib.contextmanager
def temp_dist():
    tmp = tempfile.mkdtemp(prefix="k2book-test-")
    dst = os.path.join(tmp, "book-distribution")
    shutil.copytree(bd.DIST, dst)
    old = {k: getattr(bd, k) for k in DIST_KEYS}
    bd.DIST = dst
    bd.STORES_FILE = os.path.join(dst, "stores.json")
    bd.CATALOG_FILE = os.path.join(dst, "catalog.json")
    bd.QUEUE_FILE = os.path.join(dst, "upload-queue.json")
    bd.DISCOVERY_FILE = os.path.join(dst, "storefront-discovery-log.json")
    bd.SUMMARY_FILE = os.path.join(dst, "summary.json")
    bd.PRICE_CHECK_FILE = os.path.join(dst, "price-check.json")
    bd.VERIFY_FILE = os.path.join(dst, "verify-report.json")
    bd.LISTINGS_DIR = os.path.join(dst, "listings")
    bd.CATALOG_DIR = os.path.join(dst, "catalog")
    bd.ACQUIRED_DIR = os.path.join(dst, "acquired")
    bd.README_DIST = os.path.join(dst, "README.md")
    try:
        yield dst
    finally:
        for k, v in old.items():
            setattr(bd, k, v)
        shutil.rmtree(tmp, ignore_errors=True)


def load_all():
    return (bd.load_json(bd.STORES_FILE), bd.load_json(bd.CATALOG_FILE),
            bd.load_json(bd.QUEUE_FILE), bd.load_json(bd.DISCOVERY_FILE))


class StoresTest(unittest.TestCase):
    def test_stores_shape_and_status_counts(self):
        stores, _, _, _ = load_all()
        slist = stores["stores"]
        self.assertEqual(len(slist), 192)
        self.assertEqual(stores["source"]["pack_rows"], 84)
        self.assertEqual(len({s["id"] for s in slist}), 192)
        c = stores["counts"]
        self.assertEqual(c["total"], 192)
        self.assertEqual(c["merged_from_192"], 90)
        self.assertEqual(c["wave5_new"], 10)
        # 2026-12-30 wave2 개통(BOOTH·Fourthwall·BMC·note) + wave4 개통(XinXii·Notion Press·BCCKS·Pubu·Readmoo·e-Sentral·Meb·DLsite)
        # + wave5 개통(Systeme.io·Portaly·포스타입·Creem·Polar·Whop·Stuvia·Classful·RedCircle·pixivFANBOX)
        # + wave6(Lulu→live_ready 승격 · Notion Press→blocked_or_paid 강등)
        # + wave8(Author's Republic·Stuvia→live_ready 승격 · IngramSpark 무료 개통→needs_1time_action)
        # + wave11(Trinity Waves 가입→live_ready · eKtab 가입→needs_1time_action · A-Square/3H/Spaaij/FactFinder needs_verification +4
        #          · myebooksbuy original_only +1 · IngramSpark blocked_or_paid · Google Play Books 2행 forbidden)
        # + wave19(2026-12-31: Spaaij Digital Publishing 개통→live_ready 승격)
        self.assertEqual(c["by_status"]["live_ready"], 16)
        self.assertEqual(c["by_status"]["forbidden"], 10)
        self.assertEqual(c["by_status"]["original_only"], 2)
        self.assertEqual(c["by_status"]["needs_1time_action"], 20)
        self.assertEqual(c["by_status"]["blocked_or_paid"], 37)
        self.assertEqual(c["by_status"]["via_aggregator"], 75)
        self.assertEqual(c["by_status"]["not_started"], 5)
        self.assertEqual(c["by_status"]["needs_verification"], 27)
        self.assertEqual(sum(c["by_status"].values()), 192)
        self.assertEqual(c["needs_1time_action_accounts"], 15)
        self.assertEqual(c["needs_1time_action_rows"], 20)
        self.assertEqual(c["forbidden_rows"], 10)
        self.assertEqual(c["queue_eligible_rows"], 36)
        self.assertIn("needs_verification", stores["statuses"])

    def test_expected_sets(self):
        stores, _, _, _ = load_all()
        by = {s["id"]: s for s in stores["stores"]}
        live = {i for i, s in by.items() if s["status"] == "live_ready"}
        self.assertEqual(live, {"gumroad", "payhip", "kofi", "jakkawa", "bookk", "ctee", "booth",
                                "xinxii", "lulu", "systeme-io", "portaly", "postype",
                                "authors-republic", "stuvia", "trinity-waves", "spaaij-digital-publishing"})
        forb = {i for i, s in by.items() if s["status"] == "forbidden"}
        self.assertEqual(forb, {"bn-press", "audiobook-jp", "acx-audible", "streetlib-one", "streetlib-it",
                               "lemon-squeezy", "okadabooks", "pixivfanbox",
                               "google-play-books", "google-play-books-jp"})
        self.assertEqual(len(forb), 10)
        # 2026-12-30 wave4·wave5 개통 결과
        for sid in ("systeme-io", "portaly", "postype"):
            self.assertEqual(by[sid]["status"], "live_ready", sid)
        for sid in ("pubu", "readmoo", "e-sentral", "ookbee-meb", "dlsite", "creem", "polar-sh", "whop", "ektab"):
            self.assertEqual(by[sid]["status"], "needs_1time_action", sid)
            self.assertTrue(by[sid]["one_time_action"], sid)
        # 2026-12-31 wave11: IngramSpark 한국 전자책 지역 제한+카드 필수 → blocked_or_paid · Google Play Books 이의신청 최종 거절 → forbidden
        self.assertEqual(by["ingramspark"]["status"], "blocked_or_paid")
        self.assertEqual(by["ingramspark"]["block_code"], "blocked_region_or_card_required")
        for sid in ("google-play-books", "google-play-books-jp"):
            self.assertEqual(by[sid]["status"], "forbidden", sid)
            self.assertIn("reinstate", by[sid]["status_reason"], sid)
        self.assertEqual(by["trinity-waves"]["status"], "live_ready")
        self.assertEqual(by["trinity-waves"]["daily_upload_cap"], 20)
        self.assertEqual(by["myebooksbuy"]["status"], "original_only")
        self.assertFalse(by["myebooksbuy"]["pd_allowed"])
        self.assertEqual(by["myebooksbuy"]["policy_tag"], "pd_forbidden_original_ai_only")
        # 2026-12-31 wave19: Spaaij Digital Publishing 무료 가입·작가 프로필 개통 → live_ready 승격
        self.assertEqual(by["spaaij-digital-publishing"]["status"], "live_ready")
        self.assertEqual(by["spaaij-digital-publishing"]["account_status"], "LIVE")
        for sid in ("asquare-publisher", "3h-ebook-store", "factfinder-books"):
            self.assertEqual(by[sid]["status"], "needs_verification", sid)
            self.assertEqual(by[sid]["source"], "wave11_20261231", sid)
        # 2026-12-31 wave8: W-8BEN 완료 → Author's Republic·Stuvia LIVE 승격 · KDP 5개국 W-8BEN 완료
        for sid in ("authors-republic", "stuvia"):
            self.assertEqual(by[sid]["status"], "live_ready", sid)
        for sid in ("authors-republic", "amazon-kdp", "amazon-kdp-jp", "amazon-kdp-in", "amazon-kdp-br", "amazon-kdp-mx"):
            self.assertTrue(by[sid]["verification_checklist"]["tax_w8ben"], sid)
        for sid in ("bccks", "classful", "redcircle"):
            self.assertEqual(by[sid]["status"], "blocked_or_paid", sid)
            self.assertEqual(by[sid]["block_code"], "payout_block", sid)
        # 2026-12-30 wave6: Lulu Bookstore 직판 LIVE 승격 · Notion Press eBook 유료(Rs.5,000+GST) 확인 → blocked_or_paid
        self.assertEqual(by["lulu"]["status"], "live_ready")
        self.assertEqual(by["notion-press"]["status"], "blocked_or_paid")
        self.assertEqual(by["notion-press"]["block_code"], "paid")
        self.assertIn("Rs.5,000", by["notion-press"]["status_reason"])
        self.assertFalse(by["notion-press"]["verification_checklist"]["cost_zero"])
        self.assertIn("일본 국내은행", by["bccks"]["status_reason"])
        self.assertIn("US based Stripe", by["classful"]["status_reason"])
        self.assertIn("Stripe Express", by["redcircle"]["status_reason"])
        self.assertEqual(by["pixivfanbox"]["bulk_risk"], "forbidden")
        self.assertEqual(by["pixivfanbox"]["daily_upload_cap"], 0)
        self.assertIn("AI", by["pixivfanbox"]["status_reason"])
        self.assertEqual(by["voices-by-inaudio"]["status"], "original_only")
        self.assertFalse(by["voices-by-inaudio"]["pd_allowed"])
        for sid in forb:
            self.assertEqual(by[sid]["bulk_risk"], "forbidden")
            self.assertEqual(by[sid]["daily_upload_cap"], 0)
            self.assertEqual(by[sid]["daily_upload_cap_effective"], 0)
        # 신규 금지 2곳 — 공식 근거
        self.assertIn("2026-11-16", by["lemon-squeezy"]["status_reason"])
        self.assertIn("2027-03-31", by["lemon-squeezy"]["status_reason"])
        self.assertIn("2023-11-30", by["okadabooks"]["status_reason"])
        # 신규 후보 24곳은 needs_verification 이고 업로드 대상이 아님
        # (Fourthwall·Buy Me a Coffee는 2026-12-30 실측 개통으로 needs_1time_action 승격)
        # 2026-12-31 wave11: A-Square·3H·Spaaij·FactFinder 4곳 추가 → 28곳
        nv = {i for i, s in by.items() if s["status"] == "needs_verification"}
        self.assertEqual(len(nv), 27)   # wave19: Spaaij live_ready 승격(−1)
        self.assertTrue({"patreon", "beacons", "itch-io", "pudufu",
                         "mixam-pod", "peecho", "class101"} <= nv)
        for sid in ("fourthwall", "buymeacoffee"):
            self.assertEqual(by[sid]["status"], "needs_1time_action", sid)
            self.assertTrue(by[sid]["pd_allowed"], sid)
        self.assertEqual(by["booth"]["status"], "live_ready")
        self.assertEqual(by["note"]["status"], "blocked_or_paid")
        legacy_nv = {i for i in nv if by[i].get("source") == "mega_192_merge_20261229"}
        self.assertEqual(len(legacy_nv), 24)
        for sid in nv:
            self.assertEqual(ud.upload_mode_for(by[sid]), "blocked", sid)
        for sid in legacy_nv:
            self.assertFalse(by[sid]["pd_allowed"], sid)
            if "미검증" in by[sid]["upfront_cost"] or "주장" in by[sid]["upfront_cost"]:
                self.assertIsNone(by[sid]["verification_checklist"]["cost_zero"], sid)
        # wave11 4곳 — 약관 실측 3곳(0원) + FactFinder 접속불가(미검증)
        self.assertTrue({"asquare-publisher", "3h-ebook-store", "factfinder-books"} <= nv)
        self.assertNotIn("spaaij-digital-publishing", nv)
        self.assertTrue(by["asquare-publisher"]["verification_checklist"]["cost_zero"])
        self.assertTrue(by["spaaij-digital-publishing"]["verification_checklist"]["cost_zero"])
        self.assertTrue(by["3h-ebook-store"]["verification_checklist"]["cost_zero"])
        self.assertIsNone(by["factfinder-books"]["verification_checklist"]["cost_zero"])
        # 제미나이 오표기 정정 대표 사례
        self.assertEqual(by["publishdrive"]["status"], "blocked_or_paid")
        self.assertFalse(by["publishdrive"]["free_entry"])
        self.assertEqual(by["soundwise"]["status"], "blocked_or_paid")
        self.assertEqual(by["substack"]["block_code"], "payout_block")
        self.assertEqual(by["naver-audioclip"]["block_code"], "service_ended")
        self.assertEqual(by["itch-io"]["block_code"], "project_limit")
        self.assertEqual(by["fourthwall"]["api_kind"], "ebook_upload_api")
        self.assertTrue(by["fourthwall"]["fee_model"]["fee_verified"])
        self.assertEqual(by["fourthwall"]["verification_checklist"]["payout_kr"], True)
        self.assertIn("South Korea", by["fourthwall"]["payout_rail"])

    def test_upload_guard_fields(self):
        stores, _, _, _ = load_all()
        by = {s["id"]: s for s in stores["stores"]}
        # KDP 공식 3/일 · 부크크 순차 심사 1건 · Spotify 주 20권 → 2/일
        for sid in ("amazon-kdp", "amazon-kdp-jp", "amazon-kdp-in"):
            self.assertEqual(by[sid]["daily_upload_cap"], 3)
            self.assertEqual(by[sid]["daily_upload_cap_effective"], 3)
            self.assertEqual(by[sid]["upload_cooldown_minutes"], 480)
        self.assertEqual(by["bookk"]["daily_upload_cap"], "1_sequential_review")
        self.assertEqual(by["bookk"]["daily_upload_cap_effective"], 1)
        self.assertEqual(by["bookk"]["upload_cooldown_minutes"], 1440)
        self.assertEqual(by["spotify-for-authors"]["daily_upload_cap"], "20_per_week")
        self.assertEqual(by["spotify-for-authors"]["daily_upload_cap_effective"], 2)
        self.assertEqual(by["spotify-for-authors"]["upload_cooldown_minutes"], 720)
        # 미확인 상한은 null + '검증 필요' + 보수 1건/일
        for sid in ("gumroad", "payhip", "kofi", "jakkawa", "ctee", "upaper", "apple-books", "authors-republic", "lulu"):
            s = by[sid]
            self.assertIsNone(s["daily_upload_cap"], sid)
            self.assertIn("검증 필요", s["cap_verification"], sid)
            self.assertEqual(s["daily_upload_cap_effective"], 1, sid)
            self.assertEqual(s["upload_cooldown_minutes"], 1440, sid)
            self.assertIn("1~2", s["recommended_daily_cap"], sid)

    def test_checklist_7_every_store(self):
        stores, _, _, _ = load_all()
        for s in stores["stores"]:
            chk = s["verification_checklist"]
            self.assertEqual(tuple(chk.keys()), bd.CHECKLIST_KEYS, s["id"])
            self.assertIn(chk["account_ban_risk"], bd.BULK_RISKS, s["id"])
            self.assertIn("product_limit", s, s["id"])
        by = {s["id"]: s for s in stores["stores"]}
        self.assertEqual(by["payhip"]["product_limit"], "unlimited")
        self.assertEqual(by["kofi"]["product_limit"], 600)
        self.assertIsNone(by["gumroad"]["product_limit"])
        self.assertEqual(by["lulu"]["product_limit"], "unlimited")

    def test_lulu_direct_only(self):
        stores, _, _, _ = load_all()
        lulu = next(s for s in stores["stores"] if s["id"] == "lulu")
        self.assertEqual(lulu["status"], "live_ready")
        self.assertEqual(lulu["pd_policy"], "allowed_direct_only")
        self.assertTrue(lulu["pd_allowed"])
        self.assertTrue(lulu["direct_sale_only"])
        self.assertTrue(any("Retail Distribution" in x for x in lulu["blocked_features"]))
        self.assertEqual(lulu["fee_model"]["pct"], 0.90)
        self.assertIn("90%", lulu["royalty_summary"])
        self.assertEqual(lulu["language_support"], ["all"])
        self.assertEqual(lulu["api_kind"], "pod_order_api")
        self.assertIn("전자책 자동 업로드 API 아님", lulu["api_kind_note"])
        self.assertEqual(ud.upload_mode_for(lulu), "browser_queue")

    def test_api_kind_every_store_and_groups(self):
        stores, _, _, _ = load_all()
        slist = stores["stores"]
        for s in slist:
            self.assertIn(s["api_kind"], bd.API_KINDS, s["id"])
            self.assertTrue(s.get("api_kind_note"), s["id"])
        self.assertEqual({s["id"] for s in slist if s["api_kind"] == "ebook_upload_api"},
                         {"gumroad", "fourthwall"})
        self.assertEqual({s["id"] for s in slist if s["api_kind"] == "pod_order_api"},
                         {"mixam-pod", "gelato", "printify", "bookvault", "peecho", "lulu"})
        by = {s["id"]: s for s in slist}
        for sid in ("payhip", "kofi", "amazon-kdp", "apple-books", "google-play-books", "draft2digital"):
            self.assertEqual(by[sid]["api_kind"], "no_public_product_api", sid)
        # pod_order_api 는 전자책 자동 업로드 API 로 오인하지 않는다
        self.assertNotIn("lulu", bd.API_CAPABLE_STORES)
        self.assertEqual(bd.API_CAPABLE_STORES, {"gumroad"})
        self.assertIn("api_kind_definitions", stores)

    def test_merge_192_audit_integrity_and_zero_dupes(self):
        stores, _, _, _ = load_all()
        audit = bd.load_json(bd.AUDIT_FILE)
        slist = stores["stores"]
        ids = [s["id"] for s in slist]
        self.assertEqual(len(ids), len(set(ids)))
        su = audit["summary"]
        self.assertEqual(su["platforms_processed"], 192)
        self.assertEqual(su["matched_existing_rows"] + su["deduped_internal_rows"] + su["new_unique_added"], 192)
        self.assertEqual(su["matched_existing_rows"], 84)
        self.assertEqual(su["deduped_internal_rows"], 18)
        self.assertEqual(su["new_unique_added"], 90)
        self.assertEqual(su["total_after_merge"], 175)
        self.assertEqual(su["existing_stores_not_in_192"], ["jakkawa"])
        self.assertEqual(su["forbidden_before"], 5)
        self.assertEqual(su["forbidden_after"], 7)
        self.assertEqual(su["added_forbidden"], 2)
        self.assertEqual(su["added_blocked_or_paid"], 12)
        self.assertEqual(su["added_via_aggregator"], 48)
        self.assertEqual(su["added_new_free_candidates_needs_verification"], 26)
        self.assertEqual(su["added_market_variants_needs_1time_action"], 2)
        self.assertGreaterEqual(su["corrections_vs_gemini_count"], 20)
        self.assertEqual(len(audit["corrections_vs_gemini"]), su["corrections_vs_gemini_count"])
        pids = [x["platform_id"] for x in audit["matched_existing"] + audit["deduped_internal"]]
        for k in ("added_forbidden", "added_blocked_or_paid", "added_via_aggregator",
                  "added_new_free_candidates", "added_market_variants"):
            pids += [x["platform_id"] for x in audit[k]]
        self.assertEqual(len(pids), 192)
        self.assertEqual(len(set(pids)), 192)
        by = {s["id"]: s for s in slist}
        for d in audit["deduped_internal"]:
            self.assertIn(d["duplicate_of"], by, d)
            self.assertTrue(d["reason"])
        upgrades = {(u["store_id"], u["from"], u["to"]) for u in audit.get("status_updates_after_merge", [])}
        for k in ("added_forbidden", "added_blocked_or_paid", "added_via_aggregator",
                  "added_new_free_candidates", "added_market_variants"):
            for x in audit[k]:
                s = by[x["store_id"]]
                self.assertEqual(s["source"], "mega_192_merge_20261229")
                # 병합 스냅샷 상태와 같거나, status_updates_after_merge 에 기록된 승격만 허용
                self.assertTrue(s["status"] == x["status"]
                                or (x["store_id"], x["status"], s["status"]) in upgrades, (k, x["store_id"]))
                self.assertEqual(s["gemini_platform_id"], x["platform_id"])
        self.assertTrue(all(audit["integrity_checks"].values()))
        # 제미나이 오표기 3대 정정이 감사 리포트에 명시됨
        blob = json.dumps(audit["corrections_vs_gemini"], ensure_ascii=False)
        for term in ("Voices by INaudio", "PublishDrive", "Soundwise", "Substack", "Fourthwall", "Lemon Squeezy", "OkadaBooks"):
            self.assertIn(term, blob)
        # 기존 85곳의 검증 완료 상태는 후퇴하지 않음
        self.assertEqual(by["gumroad"]["status"], "live_ready")
        self.assertEqual(by["payhip"]["status"], "live_ready")
        self.assertEqual(by["kofi"]["status"], "live_ready")
        self.assertEqual(by["voices-by-inaudio"]["status"], "original_only")
        # 2026-12-31 wave11: Google Play Books 이의신청 최종 거절 → forbidden(하드차단)
        self.assertEqual(by["google-play-books"]["status"], "forbidden")
        self.assertEqual(by["amazon-kdp"]["status"], "needs_1time_action")
        # 시장 변형 KDP 브라질·멕시코 — 같은 amazon-kdp 계정에 통합
        for sid in ("amazon-kdp-br", "amazon-kdp-mx"):
            self.assertEqual(by[sid]["status"], "needs_1time_action")
            self.assertTrue(by[sid]["is_market_variant"])
            self.assertEqual(by[sid]["account_group"], "amazon-kdp")
            self.assertEqual(by[sid]["daily_upload_cap"], 3)
            self.assertEqual(by[sid]["daily_upload_cap_effective"], 3)
            self.assertEqual(by[sid]["upload_cooldown_minutes"], 480)


class CatalogTest(unittest.TestCase):
    def test_catalog_100_and_flags(self):
        _, cat, _, _ = load_all()
        self.assertEqual(len(cat["books"]), 100)
        self.assertEqual([b["vol_no"] for b in cat["books"]], [f"#{i:03d}" for i in range(1, 101)])
        self.assertEqual(sorted(cat["flags"]["us_95_year_rule_check"]), ["#062", "#091", "#092"])
        self.assertEqual(sorted(cat["flags"]["o_henry_overlap_review"]), sorted(["#021", "#022", "#023", "#024", "#025"]))
        self.assertTrue(all(b["death_year"] <= 1954 for b in cat["books"]))
        self.assertEqual(cat["stats"]["avg_pages"], 151.3)
        self.assertEqual(cat["stats"]["by_tier"], {"standard": 79, "featured": 19, "premium": 2})

    def test_acquired_vol001(self):
        _, cat, _, _ = load_all()
        v1 = next(b for b in cat["acquired_books"] if b["book_id"] == "vol001-o-henry")
        self.assertEqual(v1["pages"], 132)
        self.assertEqual(v1["price"]["krw"], 4900)
        self.assertEqual(v1["price"]["usd"], 3.99)
        self.assertEqual(v1["review_status"], "passed")
        self.assertEqual(v1["review_issues"], [])
        pdf = next(f for f in v1["files"] if f["kind"] == "pdf")
        self.assertEqual(pdf["bytes"], 2069346)
        self.assertEqual(pdf["sha256"], "5a9267070a00edf31f0882d901b5b6b67063b98e58dbf458a5802be145aae668")
        self.assertIn("v2-fixed", pdf["workspace_path"])
        ko = next(e for e in v1["editions"] if e["edition_id"] == "vol001-o-henry-ko")
        self.assertEqual(ko["status"], "ready")
        self.assertTrue(v1["ai_disclosure_ko"])
        self.assertTrue(v1["pd_statement_ko"])
        self.assertEqual(v1["publisher_brand"], "해봄")
        for f in v1["files"]:
            self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$")
            self.assertIsNone(f["public_path"])
        # acquired 파일이 catalog 레코드와 일치
        self.assertEqual(bd.load_json(os.path.join(bd.ACQUIRED_DIR, "vol001-o-henry.json")), v1)

    def test_shards_match_catalog(self):
        _, cat, _, _ = load_all()
        idx = bd.load_json(os.path.join(bd.CATALOG_DIR, "index.json"))
        self.assertEqual(idx["total"], 100)
        self.assertEqual(len(idx["shards"]), 10)
        merged = []
        for sh in idx["shards"]:
            rel = sh["file"].replace("data/book-distribution/", "")
            sd = bd.load_json(os.path.join(bd.DIST, rel))
            self.assertEqual(sd["count"], 10)
            merged.extend(sd["books"])
        self.assertEqual(merged, cat["books"])


class QueueTest(unittest.TestCase):
    def test_queue_hard_gate(self):
        stores, cat, queue, _ = load_all()
        by = {s["id"]: s for s in stores["stores"]}
        items = queue["items"]
        # 2026-12-31 wave8: Stuvia·Author's Republic live_ready 승격(−90 needs_1time_auth, +90 browser_queue) · IngramSpark 개통(+45 needs_1time_auth) → 1248
        # 2026-12-31 wave11: IngramSpark blocked_or_paid 강등 → 큐 45건 제거(1248 → 1203)
        # 2026-12-31 wave19: en004-maupassant-en__trinity-waves 1건 추가(LIVE · p0014) → 1204 (그 외 큐 무변경 · Gumroad 43건 스케줄 보존)
        # 2027-01-01: vol008-jack-london-ko__gumroad LIVE 발행(uploaded 17→18 · ready_for_next_day 43→42 · 큐 총 1204 불변)
        self.assertEqual(len(items), 1204)
        self.assertEqual(queue["counts"]["by_upload_mode"],
                         {"api_ready": 45, "browser_queue": 578, "needs_1time_auth": 581, "blocked": 0})
        # 2026-12-30 BOOTH·Payhip·Ko-fi LIVE 3건 → 4건 · wave6 LIVE 9건 → 13건 · 2026-12-31 wave7A en005 Lulu·XinXii 2건 → 15건 · wave8 en004 Stuvia 1건 → 16건 · wave19 en004 Trinity Waves 1건 → 17건 · 2027-01-01 vol008 Gumroad 1건 → 18건
        self.assertEqual(queue["counts"]["uploaded"], 18)
        self.assertEqual(queue["counts"]["by_queue_state"].get("submitted_review"), 2)
        for it in items:
            s = by[it["store_id"]]
            self.assertIn(s["status"], ("live_ready", "needs_1time_action"), it["id"])
            self.assertTrue(s["pd_allowed"], it["id"])
            self.assertNotEqual(s["bulk_risk"], "forbidden", it["id"])
            self.assertNotIn(it["store_id"], bd.EXPECTED_FORBIDDEN)
            self.assertEqual(it["upload_mode"], ud.upload_mode_for(s))
            self.assertIn(it["upload_mode"], bd.UPLOAD_MODES)
            self.assertIn(it["queue_state"], bd.QUEUE_STATES)
            for k in ("last_attempt_at", "live_url", "platform_product_id"):
                self.assertIn(k, it)
            if it["id"] in ("vol001-o-henry-ko__gumroad", "vol008-jack-london-ko__gumroad"):
                # 실제 LIVE 발행 완료(Gumroad API v2) — live_url·product_id 둘 다 있을 때만 uploaded
                self.assertEqual(it["queue_state"], "uploaded")
                self.assertTrue(it["live_url"])
                self.assertTrue(it["platform_product_id"])
                self.assertTrue(it["last_attempt_at"])
            elif it["id"] in ("en004-maupassant-en__booth", "en004-maupassant-en__payhip", "en004-maupassant-en__kofi"):
                # 2026-12-30 LIVE 발행 완료 (BOOTH 9567316 · Payhip qLrhR · Ko-fi fca2f62cdc)
                self.assertEqual(it["queue_state"], "uploaded")
                self.assertTrue(it["live_url"].startswith("https://"))
                self.assertTrue(it["platform_product_id"])
                self.assertTrue(it["last_attempt_at"])
            elif it["id"] in ("en004-maupassant-en__xinxii", "en004-maupassant-en__portaly",
                              "en004-maupassant-en__systeme-io", "en004-maupassant-en__lulu",
                              "en005-kafka-en__booth", "en005-kafka-en__payhip", "en005-kafka-en__kofi",
                              "en005-kafka-en__lulu", "en005-kafka-en__xinxii",
                              "en004-maupassant-en__stuvia",
                              "en004-maupassant-en__trinity-waves",
                              "vol001-o-henry-ko__ctee", "vol001-o-henry-ko__postype"):
                # 2026-12-30 wave6 LIVE 발행 완료
                # (XinXii 542124 · Portaly 1c7C0AB… · Systeme.io 3538390 · Lulu 57mzez6 · BOOTH 9570706
                #  · Payhip 7kM1Q · Ko-fi 04eb8b45dc · 크티 147445 · 포스타입 24056813)
                # 2026-12-31 wave7A: en005-kafka 영문판 Lulu 95rnz9w($3.99) · XinXii 542388(€3.99)
                self.assertEqual(it["queue_state"], "uploaded")
                self.assertTrue(it["live_url"].startswith("https://"))
                self.assertTrue(it["platform_product_id"])
                self.assertTrue(it["last_attempt_at"])
            elif it["id"] in ("vol001-o-henry-ko__bookk", "vol001-o-henry-ko__jakkawa"):
                # 심사·검토 제출(submitted_review) — 공개 판매 아님(uploaded 아님), live_url/platform_product_id 없음
                self.assertEqual(it["queue_state"], "submitted_review")
                self.assertTrue(it["last_attempt_at"])
                self.assertTrue(it.get("submission_ref"))
                self.assertIsNone(it["live_url"])
                self.assertIsNone(it["platform_product_id"])
            else:
                for k in ("last_attempt_at", "live_url", "platform_product_id"):
                    self.assertIsNone(it[k], f"{it['id']} {k} 는 실제 업로드 전까지 null")
                self.assertNotEqual(it["queue_state"], "uploaded")
            self.assertIsNotNone(it["net"]["gate_net_krw"])
            self.assertGreaterEqual(it["net"]["gate_net_krw"], 1000, it["id"])
            self.assertTrue(it["listing_ref"])
        ids = {it["store_id"] for it in items}
        self.assertNotIn("spotify-for-authors", ids)   # PD 정책 미확인 → PD 도서 큐 제외
        self.assertNotIn("voices-by-inaudio", ids)     # ORIGINAL_ONLY
        self.assertIn("lulu", ids)                     # 직판 전용 실측 편입
        self.assertEqual(sorted(i for i in ids if by[i]["status"] == "live_ready"),
                         ["authors-republic", "bookk", "booth", "ctee", "gumroad", "jakkawa", "kofi", "lulu",
                          "payhip", "portaly", "postype", "stuvia", "systeme-io", "trinity-waves", "xinxii"])
        # 2026-12-30 BOOTH·Fourthwall·Buy Me a Coffee 각 45권 추가(485 → 620)
        for sid in ("booth", "fourthwall", "buymeacoffee"):
            self.assertEqual(sum(1 for it in items if it["store_id"] == sid), 45, sid)
        # 기발행 중복 주의는 큐 notes 에 남는다
        by_key = {it["id"]: it for it in items}
        self.assertIn("건너뛰기", by_key["vol003-sherlock-ko__gumroad"]["notes"])
        # vol001 LIVE 업로드 1 · Gumroad ready_for_next_day 43(기존 18 + 신규 KR 23 + EN 2) · vol010 미리보기는 needs_review_fix 12(기존 9 + 신규 3)
        self.assertEqual(queue["counts"]["by_queue_state"], {
            "ready_for_api": 0, "ready_for_next_day": 42, "queued_browser": 419, "needs_1time_auth": 358,
            "waiting_asset": 346, "needs_review_fix": 19, "uploaded": 18, "submitted_review": 2, "failed": 0, "blocked": 0})

    def test_ready_for_next_day_schedule(self):
        """2026-12-29 Gumroad 상한(1건/일)+쿨다운 1440분 도달 → 통과 18권은 내일 대기열로 정렬(2026-12-30~2027-01-16)."""
        _, _, queue, _ = load_all()
        nd = sorted([it for it in queue["items"] if it["queue_state"] == "ready_for_next_day"],
                    key=lambda x: x["next_day_order"])
        # 2027-01-01 vol008-jack-london Gumroad LIVE 발행 → 대기열 43 → 42 (순번 9 제거, 나머지 순번 유지)
        self.assertEqual(len(nd), 42)
        self.assertEqual([it["book_id"] for it in nd],
                         ["en004-maupassant", "en005-kafka", "vol002-poe", "vol003-sherlock", "vol004-maupassant", "vol005-kafka",
                          "vol006-chekhov", "vol007-wilde", "vol009-tolstoy",
                          "vol011-dostoevsky", "vol012-wells", "vol013-lovecraft", "vol014-stevenson",
                          "vol015-hawthorne", "vol016-verne", "vol017-akutagawa", "vol018-gogol",
                          "vol019-pushkin-turgenev", "vol020-saki-mansfield",
                          "vol021-chesterton", "vol022-leblanc", "vol023-alcott-burnett", "vol024-twain", "vol026-seton-kipling",
                          "vol027-collins-lefanu", "vol028-henry-james", "vol029-kleist-hoffmann", "vol030-james-blackwood",
                          "vol032-grimm", "vol033-bierce-jacobs", "vol037-daudet-merimee", "vol038-irving-hale",
                          "vol039-wharton-chopin", "vol040-soseki", "vol041-gilman-jewett", "vol042-andreyev-gorky",
                          "vol043-tagore", "vol044-aesop", "vol046-balzac-zola", "vol047-bunin-kuprin",
                          "vol048-woolf", "vol049-lawrence-hardy"])
        self.assertEqual([it["next_day_order"] for it in nd], [i for i in range(1, 44) if i != 9])
        self.assertTrue(all(it["store_id"] == "gumroad" and it["upload_mode"] == "api_ready" for it in nd))
        self.assertTrue(all(it["next_available_at"] == "2026-12-30T14:43:33+09:00" for it in nd))
        self.assertEqual([it["scheduled_for"] for it in nd], [
            "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04",
            "2027-01-05", "2027-01-06", "2027-01-08", "2027-01-09", "2027-01-10",
            "2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14", "2027-01-15", "2027-01-16",
            "2027-01-17", "2027-01-18", "2027-01-19", "2027-01-20", "2027-01-21", "2027-01-22",
            "2027-01-23", "2027-01-24", "2027-01-25", "2027-01-26", "2027-01-27", "2027-01-28",
            "2027-01-29", "2027-01-30", "2027-01-31", "2027-02-01", "2027-02-02", "2027-02-03",
            "2027-02-04", "2027-02-05", "2027-02-06", "2027-02-07", "2027-02-08", "2027-02-09",
            "2027-02-10"])
        for it in nd:
            self.assertIn("cooldown_active", it["blockers"])
            self.assertIsNone(it["live_url"])
            self.assertIsNone(it["platform_product_id"])
        # 미리보기(fix_needed) vol010 은 어떤 판매처에도 업로드 가능 상태로 없어야 한다
        v10 = [it for it in queue["items"] if it["book_id"] == "vol010-kim-yujeong"]
        self.assertEqual(len(v10), 27)   # Notion Press 제외(2026-12-30 blocked_or_paid) · wave8 IngramSpark +1 → wave11 IngramSpark 차단으로 −1
        self.assertTrue(all(it["queue_state"] in ("needs_review_fix", "waiting_asset") for it in v10))
        self.assertEqual(sum(1 for it in v10 if it["queue_state"] == "needs_review_fix"), 19)

    def test_edition_levels(self):
        _, _, queue, _ = load_all()
        by_id = {it["id"]: it for it in queue["items"]}
        self.assertEqual(by_id["vol001-o-henry-ko__gumroad"]["upload_mode"], "api_ready")
        self.assertEqual(by_id["vol001-o-henry-ko__gumroad"]["queue_state"], "uploaded")
        self.assertTrue(by_id["vol001-o-henry-ko__gumroad"]["live_url"].startswith("https://"))
        self.assertEqual(by_id["vol001-o-henry-ko__lulu"]["upload_mode"], "browser_queue")   # 2026-12-30 live_ready 승격
        self.assertEqual(by_id["vol001-o-henry-ko__upaper"]["upload_mode"], "needs_1time_auth")
        kdp = by_id["vol001-o-henry-en__amazon-kdp"]
        self.assertEqual(kdp["queue_state"], "waiting_asset")
        self.assertIn("english_edition_missing", kdp["blockers"])
        self.assertEqual(kdp["market_variants"], ["amazon-kdp-br", "amazon-kdp-in", "amazon-kdp-jp", "amazon-kdp-mx"])
        self.assertEqual(by_id["vol001-o-henry-audio__authors-republic"]["queue_state"], "waiting_asset")
        self.assertIn("audiobook_missing", by_id["vol001-o-henry-audio__authors-republic"]["blockers"])

    def test_excluded_channels_zero_in_queue(self):
        stores, _, queue, _ = load_all()
        by = {s["id"]: s for s in stores["stores"]}
        allowed_status = ("live_ready", "needs_1time_action")
        for it in queue["items"]:
            self.assertIn(by[it["store_id"]]["status"], allowed_status)


class ListingsTest(unittest.TestCase):
    def test_listings_shape_and_terms(self):
        stores, _, queue, _ = load_all()
        idx = bd.load_json(os.path.join(bd.LISTINGS_DIR, "index.json"))
        self.assertEqual(len(idx["books"]), 45)
        doc = bd.load_json(os.path.join(bd.LISTINGS_DIR, "vol001-o-henry.json"))
        self.assertIn("ko", doc["descriptions"])
        self.assertIn("en", doc["descriptions"])
        self.assertEqual(set(doc["channels"].keys()), {it["store_id"] for it in queue["items"] if it["book_id"] == "vol001-o-henry"})
        for sid, ch in doc["channels"].items():
            self.assertTrue(ch["listing_card_md"], sid)
            self.assertTrue(ch["checklist"], sid)
            self.assertTrue(ch["ai_disclosure"], sid)
            self.assertTrue(ch["pd_statement"], sid)
            self.assertIn("effective_daily_cap", ch["guard"])
            if ch["copy_ready"]:
                self.assertTrue(doc["descriptions"][ch["description_ref"]], sid)
            else:
                self.assertIsNone(ch["description_ref"], sid)
        blob = json.dumps(doc, ensure_ascii=False)
        for term in ("Barnes & Noble", "audiobook.jp", "StreetLib", "ACX", "Kobo Writing Life", "Draft2Digital"):
            self.assertNotIn(term, blob)
        # 금지 브랜드·PII 스캔
        self.assertEqual(bd.scan_pii(json.dumps(doc, ensure_ascii=False), "listing"), [])
        self.assertEqual(bd.scan_forbidden_terms(blob, "listing"), [])
        # Lulu 리스팅은 직판 전용 경고 포함
        self.assertIn("Retail Distribution", doc["channels"]["lulu"]["listing_card_md"])
        # 신규 9권(vol002~vol010)도 리스팅·PII·금지 브랜드 0건
        for b in idx["books"]:
            rel = b["file"].replace("data/book-distribution/", "")
            d = bd.load_json(os.path.join(bd.DIST, rel))
            self.assertIn("ko", d["descriptions"], b["book_id"])
            self.assertIn("en", d["descriptions"], b["book_id"])
            bblob = json.dumps(d, ensure_ascii=False)
            self.assertEqual(bd.scan_pii(bblob, b["book_id"]), [])
            self.assertEqual(bd.scan_forbidden_terms(bblob, b["book_id"]), [])
            for sid, ch in d["channels"].items():
                self.assertTrue(ch["ai_disclosure"] and ch["pd_statement"] and ch["checklist"], f"{b['book_id']}.{sid}")
        # vol002~009 통과분 리스팅은 gumroad 큐 상태가 ready_for_next_day 로 반영
        for bid in ("vol002-poe", "vol003-sherlock", "vol009-tolstoy"):
            d = bd.load_json(os.path.join(bd.LISTINGS_DIR, f"{bid}.json"))
            self.assertEqual(d["review_status"], "passed")
            self.assertEqual(d["channels"]["gumroad"]["queue_state"], "ready_for_next_day")
            self.assertEqual(d["channels"]["gumroad"]["price"]["currency"], "USD")


class PriceTest(unittest.TestCase):
    def test_tier_and_floor(self):
        self.assertEqual(bd.tier_for_pages(132)["tier"], "standard")
        self.assertEqual(bd.default_price(132)["krw"], 4900)
        self.assertEqual(bd.default_price(132)["usd"], 3.99)
        self.assertEqual(bd.tier_for_pages(232)["tier"], "featured")
        self.assertEqual(bd.tier_for_pages(268)["tier"], "premium")
        pc = bd.load_json(bd.PRICE_CHECK_FILE)
        self.assertTrue(pc["all_pass"])
        for b in pc["books"]:
            for ch in b["channels"]:
                self.assertTrue(ch["passes"], ch["store_id"])
                self.assertGreaterEqual(ch["gate_net_krw"], 1000, ch["store_id"])

    def test_ensure_min_net_auto_raise(self):
        stores, _, _, _ = load_all()
        by = {s["id"]: s for s in stores["stores"]}
        kdp = by["amazon-kdp"]["fee_model"]
        res = bd.ensure_min_net(kdp, 0.99, 1400, 1.58)
        self.assertTrue(res["adjusted"])
        self.assertGreaterEqual(res["gate_net_krw"], 1000)
        # KRW 채널: 0.60 × 1,000원 = 600원 → 자동 상향
        jk = by["jakkawa"]["fee_model"]
        res2 = bd.ensure_min_net(jk, 0.99, 1000, 1.58)
        self.assertTrue(res2["adjusted"])
        self.assertGreaterEqual(res2["gate_net_krw"], 1000)
        self.assertEqual(res2["krw"] % 100, 0)
        # 이미 충분한 가격은 그대로
        res3 = bd.ensure_min_net(jk, 3.99, 4900, 1.58)
        self.assertFalse(res3["adjusted"])
        self.assertEqual(res3["krw"], 4900)

    def test_net_scenarios_kdp_delivery_and_w8ben(self):
        stores, _, _, _ = load_all()
        kdp = next(s for s in stores["stores"] if s["id"] == "amazon-kdp")["fee_model"]
        r = bd.net_scenarios(kdp, 3.99, 4900, 1.58)
        names = [x["name"] for x in r["scenarios"]]
        self.assertEqual(names, ["royalty_70", "pd_cap_35"])
        # 70%: (3.99*0.7 - 1.58*0.15) * 0.9 * 1400 ≈ 3,205원
        self.assertGreaterEqual(r["gate_net_krw"], 1000)
        self.assertEqual(r["gate_net_krw"], min(x["net_krw"] for x in r["scenarios"]))


class VerifyTest(unittest.TestCase):
    def test_verify_real_data_passes(self):
        res = bd.verify_all()
        self.assertTrue(res["ok"], res["errors"][:10])
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["checked"]["stores"], 192)
        self.assertEqual(res["checked"]["catalog_books"], 100)
        self.assertEqual(res["checked"]["acquired_books"], 45)
        self.assertEqual(res["checked"]["queue_items"], 1204)

    def test_verify_detects_forbidden_store_in_queue(self):
        with temp_dist() as dst:
            q = bd.load_json(bd.QUEUE_FILE)
            bad = copy.deepcopy(q["items"][0])
            bad["id"] = "tamper__bn-press"
            bad["store_id"] = "bn-press"
            bad["upload_mode"] = "blocked"
            q["items"].append(bad)
            bd.write_json(bd.QUEUE_FILE, q)
            res = bd.verify_all()
            self.assertFalse(res["ok"])
            self.assertTrue(any("bn-press" in e or "금지" in e or "forbidden" in e for e in res["errors"]))

    def test_verify_detects_pii(self):
        with temp_dist() as dst:
            s = bd.load_json(bd.STORES_FILE)
            s["stores"][0]["notes_kr"] = "테스트 장평세 010-9101-3262 wewinjps@nate.com"
            bd.write_json(bd.STORES_FILE, s)
            res = bd.verify_all()
            self.assertFalse(res["ok"])
            self.assertTrue(any("PII" in e for e in res["errors"]))

    def test_verify_detects_net_below_floor(self):
        with temp_dist() as dst:
            q = bd.load_json(bd.QUEUE_FILE)
            it = next(x for x in q["items"] if x["store_id"] == "gumroad")
            it["net"]["gate_net_krw"] = 999
            it["net"]["passes_min_net"] = False
            bd.write_json(bd.QUEUE_FILE, q)
            res = bd.verify_all()
            self.assertFalse(res["ok"])
            self.assertTrue(any("실수령" in e or "price-check" in e for e in res["errors"]))

    def test_verify_detects_fake_uploaded(self):
        with temp_dist() as dst:
            q = bd.load_json(bd.QUEUE_FILE)
            it = q["items"][0]
            it["queue_state"] = "uploaded"   # live_url·product_id 없이 uploaded → 허위 실적
            bd.write_json(bd.QUEUE_FILE, q)
            res = bd.verify_all()
            self.assertFalse(res["ok"])
            self.assertTrue(any("허위 실적" in e or "uploaded" in e for e in res["errors"]))


class IngestAddStoreTest(unittest.TestCase):
    def test_ingest_example_in_temp(self):
        with temp_dist() as dst:
            ex = os.path.join(dst, "ingest-example.json")
            n0 = len(bd.load_json(bd.CATALOG_FILE)["acquired_books"])
            rc = bd.cmd_ingest(argparse_ns(ingest=ex))
            self.assertEqual(rc, 0)
            cat = bd.load_json(bd.CATALOG_FILE)
            self.assertEqual(len(cat["acquired_books"]), n0 + 1)
            self.assertTrue(os.path.exists(os.path.join(bd.ACQUIRED_DIR, "example-002-short-stories.json")))
            self.assertTrue(os.path.exists(os.path.join(bd.LISTINGS_DIR, "example-002-short-stories.json")))
            q = bd.load_json(bd.QUEUE_FILE)
            new_items = [it for it in q["items"] if it["book_id"] == "example-002-short-stories"]
            self.assertGreater(len(new_items), 0)
            # 120쪽 → 표준 4,900원 / $3.99 자동 산정
            nb = next(b for b in cat["acquired_books"] if b["book_id"] == "example-002-short-stories")
            self.assertEqual(nb["price"]["krw"], 4900)
            self.assertEqual(nb["price"]["usd"], 3.99)
            # 중복 ingest 거부
            self.assertEqual(bd.cmd_ingest(argparse_ns(ingest=ex)), 1)

    def test_ingest_rejects_pii_and_forbidden(self):
        with temp_dist() as dst:
            p = os.path.join(dst, "ingest-example.json")
            b = bd.load_json(p)
            b["book_id"] = "bad-book-001"
            b["listing"]["blurb_ko"] = "장평세가 만든 책 — Barnes & Noble 같은 곳"
            b["ai_disclosure_ko"] = "장평세 연락 010-9101-3262"
            bd.write_json(os.path.join(dst, "bad.json"), b)
            n0 = len(bd.load_json(bd.CATALOG_FILE)["acquired_books"])
            rc = bd.cmd_ingest(argparse_ns(ingest=os.path.join(dst, "bad.json")))
            self.assertEqual(rc, 1)
            cat = bd.load_json(bd.CATALOG_FILE)
            self.assertEqual(len(cat["acquired_books"]), n0)

    def test_ingest_rejects_non_pd_or_late_author(self):
        with temp_dist() as dst:
            p = os.path.join(dst, "ingest-example.json")
            b = bd.load_json(p)
            b["book_id"] = "bad-book-002"
            b["death_year"] = 1980
            bd.write_json(os.path.join(dst, "bad2.json"), b)
            self.assertEqual(bd.cmd_ingest(argparse_ns(ingest=os.path.join(dst, "bad2.json"))), 1)

    def test_add_store_pass_block_and_forbidden(self):
        with temp_dist() as dst:
            # PASS → LIVE_READY
            cand = bd.load_json(os.path.join(bd.DIST, "intake", "example-store.json"))
            cand["id"] = "newstore-live"
            cand["name"] = "NewStore Live"
            cand["verification_checklist"]["tax_w8ben"] = True
            p1 = os.path.join(dst, "new1.json")
            bd.write_json(p1, cand)
            self.assertEqual(bd.cmd_add_store(argparse_ns(add_store=p1)), 0)
            s = bd.load_json(bd.STORES_FILE)
            added = next(x for x in s["stores"] if x["id"] == "newstore-live")
            self.assertEqual(added["status"], "live_ready")
            self.assertEqual(added["daily_upload_cap_effective"], 1)
            self.assertEqual(added["upload_cooldown_minutes"], 1440)
            self.assertIn("검증 필요", added["cap_verification"])
            self.assertEqual(bd.verify_all()["ok"], True)

            # PAID → blocked_or_paid, 큐 편입 0
            cand2 = copy.deepcopy(cand)
            cand2["id"] = "newstore-paid"
            cand2["verification_checklist"]["cost_zero"] = False
            p2 = os.path.join(dst, "new2.json")
            bd.write_json(p2, cand2)
            self.assertEqual(bd.cmd_add_store(argparse_ns(add_store=p2)), 0)
            s = bd.load_json(bd.STORES_FILE)
            paid = next(x for x in s["stores"] if x["id"] == "newstore-paid")
            self.assertEqual(paid["status"], "blocked_or_paid")
            self.assertEqual(paid["block_code"], "paid")
            q = bd.load_json(bd.QUEUE_FILE)
            self.assertFalse(any(it["store_id"] == "newstore-paid" for it in q["items"]))

            # FORBIDDEN → forbidden
            cand3 = copy.deepcopy(cand)
            cand3["id"] = "newstore-forbidden"
            cand3["bulk_risk"] = "forbidden"
            cand3["verification_checklist"]["account_ban_risk"] = "forbidden"
            p3 = os.path.join(dst, "new3.json")
            bd.write_json(p3, cand3)
            self.assertEqual(bd.cmd_add_store(argparse_ns(add_store=p3)), 0)
            s = bd.load_json(bd.STORES_FILE)
            forb = next(x for x in s["stores"] if x["id"] == "newstore-forbidden")
            self.assertEqual(forb["status"], "forbidden")
            self.assertEqual(forb["daily_upload_cap"], 0)
            q = bd.load_json(bd.QUEUE_FILE)
            self.assertFalse(any(it["store_id"] == "newstore-forbidden" for it in q["items"]))

    def test_add_store_rejects_missing_checklist(self):
        with temp_dist() as dst:
            cand = bd.load_json(os.path.join(bd.DIST, "intake", "example-store.json"))
            cand["id"] = "newstore-bad"
            del cand["verification_checklist"]["pd_allowed"]
            p = os.path.join(dst, "bad-store.json")
            bd.write_json(p, cand)
            self.assertEqual(bd.cmd_add_store(argparse_ns(add_store=p)), 1)


def argparse_ns(**kw):
    import argparse
    return argparse.Namespace(**kw)


class DispatcherTest(unittest.TestCase):
    def setUp(self):
        self.stores, self.cat, self.queue, self.disc = load_all()
        self.by = {s["id"]: s for s in self.stores["stores"]}
        self.book = next(b for b in self.cat["acquired_books"] if b["book_id"] == "vol001-o-henry")
        self.ldoc = bd.load_json(os.path.join(bd.LISTINGS_DIR, "vol001-o-henry.json"))
        self.listing = self.ldoc["channels"]["gumroad"]
        self.desc = self.ldoc["descriptions"][self.listing["description_ref"]]
        self.item = next(it for it in self.queue["items"] if it["id"] == "vol001-o-henry-ko__gumroad")
        self.empty_ledger = {"days": {}, "store_last_attempt_at": {}}

    def passed_copy(self):
        b = copy.deepcopy(self.book)
        b["review_status"] = "passed"
        for e in b["editions"]:
            if e["edition_id"] == "vol001-o-henry-ko":
                e["status"] = "ready"
        return b

    def test_dry_run_default_and_guard_blocks_review(self):
        # 검수 미통과(fix_needed) 사본은 하드가드가 차단한다
        blocked = copy.deepcopy(self.book)
        blocked["review_status"] = "fix_needed"
        blocked["review_issues"] = [{"page": 5, "issue": "차례 점선", "severity": "must_fix"}]
        for e in blocked["editions"]:
            if e["edition_id"] == "vol001-o-henry-ko":
                e["status"] = "fix_needed"
        ev = ud.evaluate_item(self.item, self.by["gumroad"], blocked, self.listing, self.empty_ledger, description_md=self.desc)
        self.assertFalse(ev["allowed"])
        self.assertIn("review_not_passed", ev["reasons"])
        self.assertEqual(ev["guards"]["effective_daily_cap"], 1)
        self.assertEqual(ev["guards"]["upload_cooldown_minutes"], 1440)
        # 현재 도서(v2 검수 PASS)는 빈 원장에서 review_not_passed 없이 통과
        ev2 = ud.evaluate_item(self.item, self.by["gumroad"], self.book, self.listing, self.empty_ledger, description_md=self.desc)
        self.assertNotIn("review_not_passed", ev2["reasons"])
        # dry-run 은 네트워크 0건 · uploaded_api 액션 0건
        self.assertEqual(ud.main(["--json"]), 0)
        rep = bd.load_json(ud.REPORT_FILE)
        self.assertEqual(rep["network_calls"], 0)
        self.assertIn(rep["mode"], ("dry_run", "dry_run_no_token"))
        self.assertFalse(any(r["action"] == "uploaded_api" for r in rep["results"]))

    def test_guard_allows_only_when_review_passed(self):
        b = self.passed_copy()
        ev = ud.evaluate_item(self.item, self.by["gumroad"], b, self.listing, self.empty_ledger, description_md=self.desc)
        self.assertTrue(ev["allowed"], ev["reasons"])
        self.assertGreaterEqual(ev["net"]["gate_net_krw"], 1000)

    def test_daily_cap_reached_carries_to_next_day(self):
        b = self.passed_copy()
        now = dt.datetime(2026, 12, 29, 15, 0, tzinfo=KST)
        day = now.strftime("%Y-%m-%d")
        ledger = {"days": {day: {"gumroad": {"attempts": 1, "uploaded": 1, "last_at": None}}}, "store_last_attempt_at": {}}
        ev = ud.evaluate_item(self.item, self.by["gumroad"], b, self.listing, ledger, now=now, description_md=self.desc)
        self.assertFalse(ev["allowed"])
        self.assertIn("daily_cap_reached", ev["reasons"])
        self.assertTrue(ev["guards"]["next_available_at"].startswith("2026-12-30T00:00:00"))

    def test_cooldown_blocks(self):
        b = self.passed_copy()
        now = dt.datetime(2026, 12, 29, 15, 0, tzinfo=KST)
        last = (now - dt.timedelta(minutes=60)).isoformat(timespec="seconds")
        ledger = {"days": {}, "store_last_attempt_at": {"gumroad": last}}
        ev = ud.evaluate_item(self.item, self.by["gumroad"], b, self.listing, ledger, now=now, description_md=self.desc)
        self.assertFalse(ev["allowed"])
        self.assertIn("cooldown_active", ev["reasons"])

    def test_kdp_cap_three_and_bulk_risk_high(self):
        b = self.passed_copy()
        kdp_item = next(it for it in self.queue["items"] if it["store_id"] == "amazon-kdp")
        now = dt.datetime(2026, 12, 29, 15, 0, tzinfo=KST)
        day = now.strftime("%Y-%m-%d")
        ledger = {"days": {day: {"amazon-kdp": {"attempts": 3, "uploaded": 3, "last_at": None}}}, "store_last_attempt_at": {}}
        ev = ud.evaluate_item(kdp_item, self.by["amazon-kdp"], b, None, ledger, now=now)
        self.assertIn("daily_cap_reached", ev["reasons"])
        self.assertEqual(ev["guards"]["effective_daily_cap"], 3)
        # bulk_risk high → 차단
        fake_store = copy.deepcopy(self.by["gumroad"]); fake_store["bulk_risk"] = "high"
        ev2 = ud.evaluate_item(self.item, fake_store, b, self.listing, self.empty_ledger, description_md=self.desc)
        self.assertIn("high_bulk_risk_manual_review", ev2["reasons"])

    def test_net_floor_blocks_cheap_price(self):
        b = self.passed_copy()
        b["price"] = dict(b["price"]); b["price"]["usd"] = 0.49
        kdp_item = next(it for it in self.queue["items"] if it["store_id"] == "amazon-kdp")
        ev = ud.evaluate_item(kdp_item, self.by["amazon-kdp"], b, None, self.empty_ledger)
        self.assertIn("net_below_1000", ev["reasons"])

    def test_gumroad_payload_shape(self):
        p = ud.build_gumroad_payload(self.item, self.book, self.listing, self.desc)
        self.assertEqual(p["endpoint"], "https://api.gumroad.com/v2/products")
        self.assertEqual(p["form"]["price"], 399)
        self.assertEqual(p["form"]["price_currency_type"], "usd")
        self.assertEqual(p["form"]["native_type"], "ebook")
        self.assertIn("<p>", p["form"]["description"])
        self.assertEqual(p["form"]["category"], "fiction-books")
        self.assertEqual(p["upload_file"]["name"], "classic_vol001_o_henry_kr.pdf")
        self.assertEqual(p["cover_upload"]["name"], "cover_vol001_o_henry.png")
        self.assertNotIn("access_token=", json.dumps(p["form"], ensure_ascii=False))
        self.assertEqual(p["price_check"]["min_net_krw"], 1000)

    def test_execute_gumroad_parts_and_tags_encoding_and_cover(self):
        """vol001 실측 버그 2건 수정 검증: parts[][part_number] 반복키 · tags[] 반복키 + category + 커버 첨부."""
        from unittest import mock
        calls = []

        def fake_post(url, fields, timeout=60):
            calls.append((url, fields))
            if url.endswith("/files/presign"):
                return {"success": True, "upload_id": "u1", "key": "k1",
                        "parts": [{"part_number": 1, "presigned_url": "https://s3.example/part1"}]}
            if url.endswith("/files/complete"):
                return {"success": True, "file_url": "https://s3.example/file.pdf"}
            if url.endswith("/products"):
                return {"success": True, "product": {"id": "pid==", "short_url": "https://moneyarchivelab.gumroad.com/l/test-kr"}}
            if url.endswith("/direct_uploads"):
                return {"signed_id": "signed-1", "direct_upload": {"url": "https://s3.example/cover", "headers": {"X-Sig": "a"}}}
            if url.endswith("/covers"):
                return {"success": True, "covers": [{"id": "c1"}]}
            raise AssertionError("unexpected url " + url)

        with mock.patch.object(ud, "_http_post_form", side_effect=fake_post), \
                mock.patch.object(ud, "_http_put_bytes", return_value="etag-1") as put:
            res = ud.execute_gumroad(self.item, self.book, self.listing, "tok", os.path.dirname(os.path.dirname(HERE)), self.desc)
        self.assertEqual(res["platform_product_id"], "pid==")
        self.assertTrue(res["live_url"].startswith("https://"))
        self.assertTrue(res["cover_attached"])
        # /files/complete — parts[][part_number] / parts[][etag] 반복 키 (parts[0]… 형식 금지)
        comp_url, comp_fields = next((u, f) for u, f in calls if u.endswith("/files/complete"))
        self.assertIsInstance(comp_fields, list)
        self.assertIn(("parts[][part_number]", "1"), comp_fields)
        self.assertIn(("parts[][etag]", "etag-1"), comp_fields)
        self.assertFalse(any(str(k).startswith("parts[") and not str(k).startswith("parts[][") for k, _ in comp_fields))
        enc = urllib.parse.urlencode(comp_fields, doseq=True)
        self.assertIn("parts%5B%5D%5Bpart_number%5D=1", enc)
        # /products — tags[] 반복 키 + category
        _, prod_fields = next((u, f) for u, f in calls if u.endswith("/products"))
        self.assertIsInstance(prod_fields, list)
        self.assertIn(("category", "fiction-books"), prod_fields)
        self.assertGreaterEqual(sum(1 for k, _ in prod_fields if k == "tags[]"), 5)
        self.assertFalse(any("tags[" in str(k) and k != "tags[]" for k, _ in prod_fields))
        enc_p = urllib.parse.urlencode(prod_fields, doseq=True)
        self.assertIn("tags%5B%5D=", enc_p)
        self.assertIn("category=fiction-books", enc_p)
        # 커버: direct_uploads → PUT → /products/{id}/covers
        self.assertEqual(put.call_count, 2)  # PDF part PUT + 커버 PUT
        cover_call = next((u, f) for u, f in calls if u.endswith("/covers"))
        self.assertTrue(cover_call[0].endswith("/products/pid%3D%3D/covers"))
        self.assertIn(("signed_blob_id", "signed-1"), cover_call[1])

    def test_apply_next_day_schedule_with_empty_ledger_keeps_ready_for_api(self):
        items = [copy.deepcopy(it) for it in self.queue["items"] if it["id"] == "vol002-poe-ko__gumroad"]
        for it in items:
            it["queue_state"] = "ready_for_api"
            for k in ("next_available_at", "next_day_order", "scheduled_for"):
                it.pop(k, None)
            it["blockers"] = []
        out = bd.apply_next_day_schedule(items, self.stores["stores"], ledger={"days": {}, "store_last_attempt_at": {}},
                                         now=dt.datetime(2026, 12, 29, 15, 0, tzinfo=KST))
        self.assertEqual(out[0]["queue_state"], "ready_for_api")
        self.assertNotIn("next_available_at", out[0])

    def test_upload_mode_mapping(self):
        self.assertEqual(ud.upload_mode_for(self.by["gumroad"]), "api_ready")
        self.assertEqual(ud.upload_mode_for(self.by["payhip"]), "browser_queue")
        self.assertEqual(ud.upload_mode_for(self.by["jakkawa"]), "browser_queue")
        self.assertEqual(ud.upload_mode_for(self.by["bookk"]), "browser_queue")
        self.assertEqual(ud.upload_mode_for(self.by["ctee"]), "browser_queue")
        self.assertEqual(ud.upload_mode_for(self.by["kofi"]), "browser_queue")
        self.assertEqual(ud.upload_mode_for(self.by["amazon-kdp"]), "needs_1time_auth")
        self.assertEqual(ud.upload_mode_for(self.by["authors-republic"]), "browser_queue")  # wave8 live_ready 승격
        self.assertEqual(ud.upload_mode_for(self.by["apple-books"]), "needs_1time_auth")
        self.assertEqual(ud.upload_mode_for(self.by["lulu"]), "browser_queue")
        self.assertEqual(ud.upload_mode_for(self.by["bn-press"]), "blocked")
        self.assertEqual(ud.upload_mode_for(self.by["voices-by-inaudio"]), "blocked")


class PublicArtifactsTest(unittest.TestCase):
    def test_books_html_markers_and_no_pii(self):
        html = open(bd.BOOKS_HTML, encoding="utf-8").read()
        for marker in ("제미나이", "피클", "세계 K2", "하드게이트", "data/book-distribution/summary.json",
                       "입점 판매처", "책 카탈로그", "업로드 대기열", "신규 판매처 확장",
                       "자동 API 가능", "브라우저 업로드 대기", "1회 인증 필요",
                       "needs_verification", "NEEDS_VERIFICATION", "merge-192-audit.json",
                       "tabStoreCount", "heroStoreCount", "GLOBAL"):
            self.assertIn(marker, html)
        # 하드코딩 85 제거 — 카운트는 데이터에서 동적으로 채운다
        self.assertNotIn("① 입점 판매처 (85곳)", html)
        self.assertNotIn("85곳 DB 갱신", html)
        self.assertNotIn("85곳 글로벌 판매처", html)
        self.assertNotIn("LIVE 판매처 (6곳)", html)
        self.assertEqual(bd.scan_pii(html, "books.html"), [])

    def test_public_files_pii_clean(self):
        for root, _d, files in os.walk(bd.DIST):
            for fn in files:
                if fn.endswith((".json", ".md")):
                    p = os.path.join(root, fn)
                    txt = open(p, encoding="utf-8").read()
                    self.assertEqual(bd.scan_pii(txt, fn), [], fn)

    def test_cli_verify_exit_zero(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "book_distribution.py"), "--verify"],
                           capture_output=True, text=True, cwd=HERE)
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])


if __name__ == "__main__":
    unittest.main(verbosity=2)


class ClassicsDedupAndImprintTest(unittest.TestCase):
    """2026-12-30 신규 35폴더 검수 — 뮤즈 102권 중복 격리·출판사 '해봄/Haebom' 반영 확인."""

    def test_new_imprint_and_hold_books(self):
        cat = bd.load_json(bd.CATALOG_FILE)
        by = {b["book_id"]: b for b in cat["acquired_books"]}
        self.assertEqual(by["vol021-chesterton"]["publisher_brand"], "해봄")
        self.assertEqual(by["en004-maupassant"]["publisher_brand"], "Haebom")
        self.assertEqual(by["en005-kafka"]["publisher_brand"], "Haebom")
        # 뮤즈 102권 중복/미완성으로 격리한 책은 catalog·queue 에 없어야 한다
        for hold in ("vol025-conrad", "vol031-andersen", "vol032-grimm-hold", "vol034-dickens", "vol035-hyunjingeon",
                     "vol036-melville", "vol045-alice", "vol050-joyce-dubliners",
                     "en001-ohenry", "en002-poe", "en003-sherlock"):
            self.assertNotIn(hold, by)
        q = bd.load_json(bd.QUEUE_FILE)
        ids = {it["book_id"] for it in q["items"]}
        self.assertIn("vol021-chesterton", ids)
        self.assertIn("en004-maupassant", ids)
        self.assertIn("en005-kafka", ids)
        # 기존 vol002~020 은 삭제하지 않고 muse_dedup 플래그만 부착
        flagged = [b for b in cat["acquired_books"] if b.get("muse_dedup")]
        self.assertEqual(len(flagged), 45)
        overlaps = [b["book_id"] for b in cat["acquired_books"]
                    if b.get("muse_dedup", {}).get("status", "").startswith("partial_overlap")]
        self.assertEqual(len(overlaps), 11)
        # EN 영문판 리스팅은 'English Edition' 문구를 쓰고 'Korean Edition — written in Korean.' 를 쓰지 않는다
        lidx = bd.load_json(os.path.join(bd.LISTINGS_DIR, "en004-maupassant.json"))
        self.assertEqual(lidx["publisher_brand"], "Haebom")
        self.assertIn("English Edition", lidx["descriptions"]["en"])
        self.assertNotIn("written in Korean", lidx["descriptions"]["en"])
