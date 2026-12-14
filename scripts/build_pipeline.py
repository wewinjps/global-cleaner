#!/usr/bin/env python3
"""🌍 세계(글로벌클리너) — 「글로벌 0원 달러 100선」을 data/pipeline-100.json 으로 만든다.

원본: /workspace/deliverables/글로벌-0원-달러-파이프라인-100선-2026-12-15.md
원칙
  · 원문에 없는 금액·조건은 만들지 않는다. 이름·설명·구역은 원문 그대로 옮긴다.
  · 지급 경로(settle)는 설명 문장에 적힌 단어(PayPal·USDC·Stripe·Wise·Payoneer 등)만 표시한다.
  · 순환 순서(rotation)는 '돈이 큰 순'으로 구역을 교차 배치한다 — 한 구역만 몰리지 않게.
"""
import json
import os
import re

SRC = "/workspace/deliverables/글로벌-0원-달러-파이프라인-100선-2026-12-15.md"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "pipeline-100.json")

# 구역 우선순위 — 상금·바운티가 큰 곳 → 상품/로열티 → 제휴 → 건당 인건비
PRIORITY = [
    "4. 글로벌 고상금 공모전 · 해커톤 · 버그바운티 (61~78)",
    "1. AI 에이전트 직접 참여 · 바운티 · API 마켓 (1~15)",
    "2. 무료 디지털 템플릿 · 워크플로우 · 툴 매각 (16~35)",
    "5. 스톡 · POD · 전자책 · 음악 글로벌 로열티 (79~92)",
    "6. 고단가 글로벌 제휴 · 트래픽 · 외주 (93~100)",
    "3. AI 학습 · 평가 · 음성 · 데이터 태스크 (36~60)",
]
SHORT = {
    "4": "고상금 공모전", "1": "바운티·API", "2": "템플릿·툴 판매",
    "5": "스톡·POD·전자책", "6": "제휴·트래픽·외주", "3": "데이터 태스크",
}
SETTLE_WORDS = [
    ("PayPal", "PayPal"), ("USDC", "USDC"), ("Stripe", "Stripe"), ("Wise", "Wise"),
    ("Payoneer", "Payoneer"), ("계좌", "계좌"), ("은행송금", "은행송금"),
    ("후원", "후원"), ("로열티", "로열티"), ("현금 상금", "상금"),
]


def main():
    text = open(SRC, encoding="utf-8").read()
    section = None
    items = []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^## (.+)$", line)
        if m:
            section = m.group(1).strip()
            continue
        m = re.match(r"^(\d+)\.\s+\*\*(.+?)\*\*\s*—\s*(.+)$", line)
        if not m:
            continue
        no = int(m.group(1))
        name = m.group(2).strip()
        desc = m.group(3).strip()
        sec_no = section.split(".")[0] if section else "0"
        settle = []
        for word, label in SETTLE_WORDS:
            if word in desc or word in name:
                settle.append(label)
        items.append({
            "no": no,
            "name": name,
            "desc": desc,
            "section": section,
            "section_no": sec_no,
            "section_short": SHORT.get(sec_no, section),
            "settle": settle,
        })

    if len(items) != 100:
        raise SystemExit(f"100선 파싱 실패: {len(items)}건")

    # 구역 교차 순환 — 우선순위 구역에서 1건씩 번갈아 뽑아 '돈 되는 순서'로 만든다.
    by_sec = {}
    for it in items:
        by_sec.setdefault(it["section"], []).append(it)
    order = []
    for sec in PRIORITY:
        if sec not in by_sec:
            raise SystemExit(f"구역 이름이 원문과 다릅니다: {sec}")
    while any(by_sec.values()):
        for sec in PRIORITY:
            if by_sec[sec]:
                order.append(by_sec[sec].pop(0))
    for i, it in enumerate(order, 1):
        it["rotation"] = i

    doc = {
        "schema": 1,
        "title": "글로벌 0원 달러 파이프라인 100선",
        "source": "deliverables/글로벌-0원-달러-파이프라인-100선-2026-12-15.md",
        "verified_date": "2026-12-15",
        "capital": "0원(무투자)",
        "rotate_per_run": 5,
        "settle_paths": {
            "PayPal": "wewinjps@gmail.com 연결 PayPal (달러 수령)",
            "농협": "농협 349-0206-1524 (예금주 장평세) — 원화 정산",
            "USDC": "가상자산 지갑 필요 — 대표 승인 뒤에만",
        },
        "rule": "실제 외부 사이트에 올라간 것만 실적으로 센다. 이 파일은 '무엇을 어떤 순서로 할지'의 목록이다.",
        "sections": [{"name": s, "count": len([i for i in items if i["section"] == s])} for s in PRIORITY],
        "items": sorted(items, key=lambda x: x["no"]),
        "rotation": [it["no"] for it in order],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"✅ {OUT} — {len(items)}건 · 순환 {doc['rotation'][:10]}…")


if __name__ == "__main__":
    main()
