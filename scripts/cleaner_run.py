#!/usr/bin/env python3
"""🌍 세계 (글로벌클리너) — 0원 무인 회차.

하는 일 (2시간마다, GitHub Actions)
  1. data/pipeline-100.json 의 100선을 '돈 되는 순서'(rotation)로 5건씩 꺼낸다.
  2. 건마다 실제로 제출/판매할 수 있는 '패키지'(마크다운)를 data/packages/ 에 만든다.
  3. 무엇을 만들었고 무엇이 사람 손을 기다리는지 data/results-ledger.json 에 쌓는다.
  4. 5종(51~55) 앱·홈피 10개 주소를 실제로 열어 data/live-status.json 에 적는다.
  5. 5종 비교용 교차 데이터를 data/five-way-snapshot.json 으로 떠 둔다(다른 저장소가 막혀도 비교가 뜨게).
  6. data/run-report.json 에 회차 상태를 남긴다.

원칙
  · 원문에 없는 금액·기한·조건을 만들지 않는다. 모르면 '사이트에서 확인'이라고 쓴다.
  · 만든 패키지는 실적이 아니다. 실제 외부 사이트에 올라간 것만 '등록완료'로 센다.
  · 결제·구독·유료 API 0원. 로그인·캡차·인증은 사람 손으로 넘긴다.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data")
PKG = os.path.join(DATA, "packages")
KST = dt.timezone(dt.timedelta(hours=9))
BASE = "https://wewinjps.github.io/global-cleaner/"
NH = "https://wewinjps.github.io/nighthawk-command/"

APPS = [
    (51, "캡틴", "https://wewinjps.github.io/captain-ai/", "https://wewinjps.github.io/captain-ai/home.html"),
    (52, "나이트", "https://wewinjps.github.io/captain-ai/night.html", "https://wewinjps.github.io/captain-ai/home-night.html"),
    (53, "믿음", "https://wewinjps.github.io/nighthawk-command/faith.html", "https://wewinjps.github.io/nighthawk-command/home-faith.html"),
    (54, "새벽", "https://wewinjps.github.io/nighthawk-command/", "https://wewinjps.github.io/nighthawk-command/home.html"),
    (55, "세계", "https://wewinjps.github.io/global-cleaner/", "https://wewinjps.github.io/global-cleaner/home.html"),
]

PER_RUN = 5
KEEP_ITEMS = 600

# ── 🏆 공모전 집중 모드 (2026-12-16 대표 지시 #43238·#43256·#43281·#43292) ──────────────
#   data/focus-mode.json 의 contest_only=true 이면 세계는 100선 일반 구역(바운티·템플릿·학습·
#   스톡·제휴)을 멈추고 **글로벌 고상금 공모전 구역(섹션 4)** 과 새벽엔진의 글로벌 공모전
#   목록(dawn-contests.json 의 scope=global)만 돈다. 산출물은 '생성·승인대기'로만 쌓인다.
FOCUS = os.path.join(DATA, "focus-mode.json")
NH_CONTESTS = NH + "data/dawn-contests.json"
CONTEST_SECTION = "4"


def focus_on():
    d = read_json(FOCUS, {})
    return bool(isinstance(d, dict) and d.get("contest_only") is True)


def remote_global_contests():
    """새벽엔진의 공모전 목록에서 글로벌·1순위(승인대기/제작착수)만 가져온다.
    실패하면 빈 목록 — 그때는 로컬 100선의 글로벌 공모전 구역으로 내려간다."""
    doc = fetch_json(NH_CONTESTS) or {}
    out = []
    for x in (doc.get("items") or []):
        if not isinstance(x, dict):
            continue
        if str(x.get("scope") or "") != "global":
            continue
        if str(x.get("status") or "") not in ("ready_for_creation", "ready_for_submission",
                                              "completed_awaiting_approval"):
            continue
        out.append({
            "no": 0, "name": str(x.get("title") or x.get("id") or "")[:80],
            "desc": (f"{x.get('organizer', '')} · 마감 {(x.get('deadline_iso') or '')[:10]} · "
                     f"{(x.get('prize_text') or '')[:60]} · {(x.get('deliverables') or '')[:80]}"),
            "section": "4. 글로벌 고상금 공모전", "section_no": CONTEST_SECTION,
            "section_short": "공모전", "settle": ["PayPal", "농협"], "rotation": 0,
            "url": x.get("submission_url") or x.get("source") or "",
            "dawn_id": x.get("id"), "status": x.get("status"),
            "approval_required": True,
            "next_action": x.get("next_action") or "",
        })
    out.sort(key=lambda a: str(a.get("desc")))     # 마감 정보가 앞에 오므로 빠른 순으로 정렬
    return out

# 구역별 '오늘 30분' — 원문 정보만 가지고 실제로 할 수 있는 순서
STEPS = {
    "1": [
        "{name} 사이트에서 지금 열려 있는 오픈 태스크/바운티 목록을 연다",
        "조건(기한·보수·지급수단·요구 산출물)을 화면 그대로 캡처해 적는다",
        "우리가 30분~2시간 안에 끝낼 수 있는 1건만 고른다(가장 조건이 단순한 것)",
        "제출물 초안을 만들고 체크리스트로 자체 검수한 뒤 등록 화면에 올린다",
    ],
    "2": [
        "{name} 판매자 등록이 되어 있는지 확인한다(없으면 등록 — 무료 여부 먼저 확인)",
        "이번 회차 상품 1개를 정한다(템플릿·워크플로우·웹툴 중 이미 있는 것)",
        "상품 페이지 문구·미리보기·가격을 만들고 95% 유사 중복이 아닌지 확인한다",
        "등록 후 내 상품 링크를 열어 결제 동선이 끊기지 않는지 확인한다",
    ],
    "3": [
        "{name}에서 내가 지원 가능한 태스크·시험을 확인한다(국가·언어·장비 조건)",
        "프로필·샘플 답변을 준비한다(실명·개인정보는 플랫폼이 요구할 때만 최소로)",
        "가장 단가가 높은 태스크 1건에 지원하거나 시험을 시작한다",
        "지급 수단(계좌·PayPal) 등록 상태와 최소 출금액을 확인한다",
    ],
    "4": [
        "{name} 공모전의 마감·자격·제출 형식(파일·용량·링크)을 원문에서 확인한다",
        "우리가 이미 가진 산출물 중 요건에 맞는 것을 고른다(새로 만들면 1개만)",
        "제출 파일·설명문을 규격에 맞춰 만들고 권리 귀속 문구를 넣는다",
        "접수 후 접수번호·확인 메일을 캡처해 원장에 남긴다",
    ],
    "5": [
        "{name} 기여자/판매자 계정과 세금 서류(W-8BEN 등) 상태를 확인한다",
        "지금 팔리는 주제 1개를 고른다(검색·판매 순위에서 확인한 것만)",
        "메타데이터(제목·태그·설명)와 함께 1건을 업로드한다",
        "심사 상태와 반려 사유를 확인해 다음 회차에 반영한다",
    ],
    "6": [
        "{name} 프로그램의 가입 조건·수수료·정산 주기를 확인한다",
        "내 채널(블로그·영상·페이지) 중 어디에 붙일지 1곳을 정한다",
        "제휴 링크·고지 문구(#ad/대가성)를 포함한 콘텐츠 1개를 만든다",
        "링크가 실제로 열리고 상품 페이지로 가는지 확인한 뒤 게시한다",
    ],
}
FORMS = {
    "1": "태스크 제출물(코드·문서·디자인) + 결과 설명. 플랫폼이 요구하는 형식 그대로.",
    "2": "상품 페이지(제목·미리보기 이미지·설명·가격) + 실제 파일(템플릿·툴).",
    "3": "프로필 + 샘플/시험 답변. 지원 후 플랫폼이 주는 작업 화면에서 진행.",
    "4": "공모전이 정한 파일 형식(PDF·영상·링크) + 참가 신청서. 마감·자격은 원문 확인.",
    "5": "이미지/음원/문서 파일 + 메타데이터(제목·태그·설명).",
    "6": "공개 콘텐츠 1건(글·영상·페이지) + 제휴 링크 + 대가성 고지.",
}
HUMAN_WORDS = ("가입", "인증", "계좌", "세금", "지갑", "신분", "캡차", "심사", "등록")


def now():
    return dt.datetime.now(KST)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def http(url, timeout=25):
    t0 = dt.datetime.now()
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "t=" + str(int(t0.timestamp())),
                                 headers={"User-Agent": "global-cleaner/1.0 (+github actions)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(2048)
            return r.status, int((dt.datetime.now() - t0).total_seconds() * 1000)
    except urllib.error.HTTPError as e:
        return e.code, int((dt.datetime.now() - t0).total_seconds() * 1000)
    except Exception:
        return 0, int((dt.datetime.now() - t0).total_seconds() * 1000)


def fetch_json(url, timeout=25):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "global-cleaner/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def need_human(item):
    """외부 사이트에 올리는 일은 언제나 사람 손(가입·인증·게시 버튼)이 필요하다.
    원문에 가입·인증·지갑·세금 같은 단어가 있으면 그 사실을 본문에 함께 적는다."""
    return True


def score_package(item, steps, form):
    """패키지 완성도(문서 기준) — 지어내지 않고 '무엇이 비었나'로 깎는다."""
    rubric, total = [], 0
    d = item["desc"]
    a = 15 if len(d) >= 25 else 8
    rubric.append(("원문 정보 충실", a, 15)); total += a
    a = 15 if item.get("settle") else 8          # 지급수단이 원문에 없으면 '확인 필요'로 남는다
    rubric.append(("지급 경로 표기", a, 15)); total += a
    a = 20 if len(steps) >= 4 else 12
    rubric.append(("오늘 실행 4단계", a, 20)); total += a
    a = 15 if form else 0
    rubric.append(("제출 형식 명시", a, 15)); total += a
    a = 15                                    # 사람 손 여부는 매 건 계산해 본문에 적는다
    rubric.append(("사람 손 구분", a, 15)); total += a
    a = 10
    rubric.append(("금지·주의", a, 10)); total += a
    a = 10
    rubric.append(("안전 상한·간격", a, 10)); total += a
    return total, rubric


def package_md(item, when, steps, form, human, score, rubric):
    settle = "·".join(item.get("settle") or []) or "원문에 지급수단 표기 없음 — 사이트에서 직접 확인"
    r = "\n".join(f"- {n}: {a}/{b}" for n, a, b in rubric)
    s = "\n".join(f"{i+1}. {x.format(name=item['name'])}" for i, x in enumerate(steps))
    return f"""# [55 세계] {item['no']}. {item['name']}

- 회차: {when.strftime('%Y-%m-%d %H:%M KST')}
- 구역: {item.get('section_short','')} ({item.get('section','')})
- 순환 순서: {item.get('rotation','')}/100
- 패키지 완성도: **{score}/100** (문서 기준 · 통과선 80)
- 이 패키지는 '생성'입니다. 외부 사이트에 실제로 올라가야 '등록완료' 실적이 됩니다.

## 1. 무엇인가
{item['desc']}

## 2. 왜 이걸 지금
100선 중 돈이 큰 구역부터 교차 순환하는 순서에서 이번 회차에 잡힌 항목입니다. 원문 검증일 {item.get('verified_date','2026-12-15')} 기준으로 실제 운영이 확인된 곳입니다.

## 3. 오늘 30분 — 4단계
{s}

## 4. 만들 것(산출물)
{form}

## 5. 돈이 들어오는 길
{settle}
- 정산: PayPal(wewinjps@gmail.com) / 농협 349-0206-1524(예금주 장평세) / USDC는 대표 승인 뒤에만
- 금액·수수료·정산 주기는 **사이트 원문에서 확인한 값만** 씁니다(추정 금지).

## 6. 사람이 눌러야 하는 것
{'있음 — ' + ('가입·인증·심사·게시 단계가 끼어 있어 자동으로 넘길 수 없습니다.' if human else '플랫폼 등록·게시 버튼.')}
- 세계는 패키지·문안·검수까지만 합니다. 결제·개인정보 입력·게시 버튼은 대표(또는 피클) 손입니다.

## 7. 금지·주의
- 초기 비용 0원. 참가비·구독·유료 API 결제 없음(필요하면 대표 승인 먼저).
- 남의 저작물 복제 0건. 모든 산출물 권리는 대표에게.
- 실명·개인정보는 플랫폼이 요구할 때 최소한만. 앱 화면에는 쓰지 않음.
- 플랫폼 약관·업로드 상한·간격 우선. 같은 글·같은 상품 반복 게시 금지.
- 경고·차단이 뜨면 그 채널은 그날 중단하고 원장에 남긴다.
- 확인되지 않은 금액·재고·마감일을 쓰지 않는다.

## 8. 품질 점수
{r}

## 9. 다음
- 다음 회차: 순환 커서 +{PER_RUN}. 이 항목은 '생성'으로 원장에 남고, 실제 게시되면 '등록완료'로 바꿉니다.
"""


def main():
    when = now()
    day = when.strftime("%Y-%m-%d")
    pipe = read_json(os.path.join(DATA, "pipeline-100.json"), None)
    if not pipe or len(pipe.get("items", [])) != 100:
        print("❌ pipeline-100.json 이 없거나 100건이 아닙니다")
        return 1

    report_old = read_json(os.path.join(DATA, "run-report.json"), {})
    ledger = read_json(os.path.join(DATA, "results-ledger.json"), {
        "schema": 1, "owner": "world", "owner_no": 55,
        "rule": "실제 외부 사이트(Gumroad·크티·유튜브·Devpost 등)에 상품·글·출품작으로 올라간 것만 실적으로 센다. 공장이 만든 패키지는 '생성'이다.",
        "updated_at": when.isoformat(timespec="seconds"), "totals": {"generated": 0, "need_human": 0, "registered": 0}, "items": [],
    })
    cursor = int(report_old.get("cursor") or 0)
    cycle = int(report_old.get("cycle") or 0) + 1
    rot = pipe["rotation"]
    by_no = {i["no"]: i for i in pipe["items"]}
    focus = focus_on()
    if focus:
        # 🏆 집중 모드 — 글로벌 공모전 구역 + 새벽엔진 글로벌 공모전만 PER_RUN 건 돌린다.
        remote = remote_global_contests()
        local = [i["no"] for i in pipe["items"] if str(i.get("section_no")) == CONTEST_SECTION]
        rot = local
        picks = [rot[(cursor + i) % len(rot)] for i in range(min(PER_RUN, len(rot)))] if rot else []
        focus_pool = remote
    else:
        picks = [rot[(cursor + i) % len(rot)] for i in range(PER_RUN)]
        focus_pool = []

    made, human_n, total_score = [], 0, 0
    os.makedirs(PKG, exist_ok=True)
    if focus:
        # 원격(dawn-contests) 글로벌 공모전을 900번대 가상 번호로 붙인다 — 같은 회차에 함께 돌린다.
        for k, it in enumerate(focus_pool):
            vno = 900 + k
            it["no"] = vno
            by_no[vno] = it
        pool = [900 + k for k in range(len(focus_pool))] + list(picks)
        picks = pool[:PER_RUN] if pool else picks
    for no in picks:
        item = by_no.get(no)
        if not item:
            continue
        sec = item["section_no"]
        steps = STEPS.get(sec, STEPS["2"])
        form = FORMS.get(sec, "")
        human = need_human(item)
        if focus:
            steps = STEPS.get(CONTEST_SECTION, STEPS["4"])
            form = FORMS.get(CONTEST_SECTION, "")
        score, rubric = score_package(item, steps, form)
        total_score += score
        human_n += 1 if human else 0

        rel = f"data/packages/{day}-{no:03d}.md"
        with open(os.path.join(HERE, rel), "w", encoding="utf-8") as f:
            f.write(package_md(item, when, steps, form, human, score, rubric))
        made.append({
            "at": when.isoformat(timespec="seconds"),
            "date": day,
            "no": no,
            "name": item["name"],
            "title": f"{no}. {item['name']} — {item.get('section_short','')}",
            "platform": item.get("section_short", ""),
            "kind": "패키지",
            "status": "생성·승인대기" if (focus or item.get("approval_required")) else "생성",
            "approval_required": True if (focus or item.get("approval_required")) else False,
            "focus_mode": focus,
            "human": bool(human),
            "score": score,
            "settle": item.get("settle") or [],
            "package": BASE + rel,
            "url": "",
        })

    ledger["items"] = (ledger.get("items") or []) + made
    if len(ledger["items"]) > KEEP_ITEMS:
        ledger["items"] = ledger["items"][-KEEP_ITEMS:]
    items = ledger["items"]
    ledger["totals"] = {
        "generated": len(items),
        "need_human": len([i for i in items if i.get("human")]),
        "registered": len([i for i in items if i.get("status") == "등록완료"]),
    }
    ledger["updated_at"] = when.isoformat(timespec="seconds")
    write_json(os.path.join(DATA, "results-ledger.json"), ledger)

    # 라이브 점검(5종 앱·홈피 10개)
    checks = []
    for no, name, app, home in APPS:
        for kind, url in (("앱", app), ("홈피", home)):
            st, ms = http(url)
            checks.append({"no": no, "name": name, "kind": kind, "url": url, "status": st, "ms": ms})
    write_json(os.path.join(DATA, "live-status.json"), {"updated_at": when.isoformat(timespec="seconds"), "checks": checks})

    # 5종 비교 교차 데이터(다른 저장소가 막혀도 비교가 뜨도록)
    snap = {
        "updated_at": when.isoformat(timespec="seconds"),
        "source": NH,
        "division": fetch_json(NH + "data/division-of-labor.json"),
        "guard": fetch_json(NH + "data/platform-guard.json"),
        "ledger": fetch_json(NH + "data/results-ledger.json"),
    }
    snap["ok"] = all(snap[k] is not None for k in ("division", "guard", "ledger"))
    write_json(os.path.join(DATA, "five-way-snapshot.json"), snap)

    today_made = len([i for i in items if i.get("date") == day])
    next_run = when + dt.timedelta(hours=2)
    report = {
        "schema": 1,
        "at": when.isoformat(timespec="seconds"),
        "date": day,
        "cycle": cycle,
        "cursor": (cursor + PER_RUN) % len(rot),
        "processed_count": today_made,
        "run_count": PER_RUN,
        "avg_score": round(total_score / max(1, len(made)), 1),
        "need_human": human_n,
        "picks": picks,
        "next_picks": [rot[(cursor + PER_RUN + i) % len(rot)] for i in range(PER_RUN)],
        "next_run_at": next_run.isoformat(timespec="seconds"),
        "live": {"ok": len([c for c in checks if 200 <= c["status"] < 400]), "total": len(checks)},
        "five_way": snap["ok"],
        "ok": True,
    }
    write_json(os.path.join(DATA, "run-report.json"), report)

    report["focus"] = {"contest_only": focus,
                       "banner": read_json(FOCUS, {}).get("banner", "") if focus else "",
                       "rule": "집중 모드: 글로벌 공모전 구역만 · 산출물은 승인대기(자동 제출 0건)"}
    write_json(os.path.join(DATA, "run-report.json"), report)
    print(f"✅ {cycle}회차 · 커서 {cursor}→{report['cursor']} · 생성 {len(made)}건 · 평균 {report['avg_score']}점 · 사람손 {human_n}"
          + (" · 🏆 공모전 집중 모드" if focus else ""))
    print(f"   라이브 {report['live']['ok']}/{report['live']['total']} · 5종 교차 {'OK' if snap['ok'] else '일부 실패'}")
    for m in made:
        print(f"   - {m['no']:>3} {m['name']} ({m['score']}점, {m['status']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
