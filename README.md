# 🌍 세계 (글로벌클리너 / Global Cleaner) — 55

전 세계 **0원 달러 수익 파이프라인 100선**을 **돈 되는 순서**로 순환 실행하는 무인 수익 공장.

- **앱(PWA)**: https://wewinjps.github.io/global-cleaner/ — 홈 화면에 단독 앱으로 설치
- **공개 홈피**: https://wewinjps.github.io/global-cleaner/home.html — 100선 쇼케이스
- **5종 체계**: 51 캡틴 · 52 나이트 · 53 믿음 · 54 새벽 · **55 세계**

## 4대 공간 (앱 첫 화면)

| 공간 | 하는 일 |
|---|---|
| 🧭 지시공간 | 대표 한 줄 지시 · 100선 검색/구역 필터 · 이번 회차 우선 5건 |
| ⚡ 가동공간 | 무인 회차 상태 · 순환 진행률 · 구역별 처리 · 헤지 게이트웨이 응답 |
| 📊 결과공간 | 생성 패키지와 **외부 등록 실적**을 나눠 기록 · 정산(PayPal·농협) |
| 🛠️ 수리공간 | 6항목 자기진단 → ①다시 받기 ②다른 경로 ③캐시로 계속 · 5종 10개 주소 라이브 점검 |
| 🏆 5종 성과 비교 | 51~55의 채널·오늘 사용·7일 외부등록·라이브 상태를 실데이터로 비교 |

## 무인 공장 (0원)

`.github/workflows/cleaner.yml` — 2시간마다 `scripts/cleaner_run.py` 실행:

1. `data/pipeline-100.json`의 순환 순서(rotation)에서 5건을 꺼낸다.
2. 건마다 제출/판매 **패키지**(`data/packages/YYYY-MM-DD-NNN.md`)를 만든다 — 오늘 30분 4단계·제출 형식·정산·사람 손·금지사항·품질 점수.
3. `data/results-ledger.json`에 쌓는다. **패키지는 '생성', 실제 외부 게시만 '등록완료'**.
4. 5종 앱·홈피 10개 주소를 실제로 열어 `data/live-status.json`에 적는다.
5. 5종 비교용 교차 데이터를 `data/five-way-snapshot.json`으로 떠 둔다.
6. `data/run-report.json`에 회차 상태를 남기고 커밋한다.

## 성능 (4종과 동일)

- **초고속 헤지 게이트웨이**: `donjul-api.onrender.com` (키는 서버에만, 페이지에는 없음)
- **100점 품질 게이트**: 통과선 80점 — 문서가 빈 곳을 깎는 방식(지어내지 않음)
- **자기복구 루프**: 실패 시 재시도 → 대체 경로 → 캐시. 고칠 수 없는 것만 '사람 손 필요'
- **관리자 잠금**: 로고 5회 탭 또는 `?adm=1` → PIN(다른 앱과 같은 6자리). **소스에 평문 없음**(SHA-256 비교)
- **서비스워커 격리**: `global-cleaner-*` 캐시만 지운다(같은 도메인의 다른 앱 캐시 보존)
- **manifest id 분리**: `id: /global-cleaner/` — 크롬이 5종을 서로 다른 앱으로 설치

## 지키는 선

0원 · 무결제 · 광고 없음 · 실명 없음 · 남의 저작물 0건 · 산출물 권리 100% 대표 귀속 ·
확인되지 않은 금액·마감일을 쓰지 않음 · 로그인·캡차·결제는 사람 손.

원문: `deliverables/글로벌-0원-달러-파이프라인-100선-2026-12-15.md` (2026-12-15 검증본)

## 2창 앱 구조 (2026-12-16 · v1.1.0)

세계(65)는 「캡틴 AI」v1.9.0 상용화 템플릿 기준으로 **1번 일반 AI창 + 2번 AI 에이전트창** 2창으로 열린다.

| 화면 | 주소 | 내용 |
| --- | --- | --- |
| 대문 오프닝 | `./` | 세계 엠블럼 반갈림 · **약 5초**(입구 대문 글을 읽을 시간) |
| 1번 일반 AI | `./?win=free` | 질문·기획·번역·코딩 · 회원 무료 무제한 · 사진/동영상/PDF 읽기 · 읽어주기 · 그림 |
| 2번 AI 에이전트 | `./?win=agent` | 실제 브라우저 실행 · 산출물 · 1회 0.033 크레딧 · 답변 중 추가 질문 |
| 세계 현황판 | `./dashboard.html` | 기존 100선 순환·실적·5종 성과 비교 화면(그대로 보존) |
| 공개 홈피 | `./home.html` | 100선 쇼케이스 |

- 3번 커맨드센터 창은 두지 않는다(세계는 2창). 현황은 `dashboard.html` 로 연결.
- `data/`·`scripts/`·`.github/workflows/cleaner.yml` 무인 공장은 손대지 않았다 — 2시간마다 그대로 돈다.
- 관리자 `?adm=1` PIN(해시 보관) · 추천코드 VIP · `sw.js`/`version.json`/`pwa-update.js` 캐시 갱신 유지.
- AI 호출은 `donjul-api` 게이트웨이를 6종 앱과 공유한다(앱에는 키 없음).

## 📚 K2 도서 판매처·입점 전담 파이프 (2026-12-29 · v1.3.0)

제미나이가 만들어 보내는 책(PDF·표지·오디오북)을 받아 전 세계 판매처를 꾸준히 늘리고 입점·업로드·실적을 끝까지 추적하는 전담 파이프입니다.

- **화면**: https://wewinjps.github.io/global-cleaner/books.html (`books.html`)
- **3분업**: ① **제미나이** 책 제작 → ② **피클** 전 세계 판매처 계속 연결·개통·신규 발굴 → ③ **세계 K2 앱** 각 사이트 업로드 실행·큐 관리·결과 추적
- **데이터**: `data/book-distribution/` — `stores.json`(85곳) · `catalog.json` + `catalog/batch_XX.json`(고전 100권 샤딩) · `acquired/`(실제 확보 책) · `upload-queue.json`(컴팩트 큐) · `listings/`(복붙 리스팅) · `storefront-discovery-log.json`(신규 거래처 발굴·검증) · `summary.json` · `price-check.json`
- **스크립트**: `scripts/book_distribution.py` (`--verify` `--price-check` `--ingest` `--build-listings` `--build-shards` `--build-queue` `--add-store` `--stats`) · `scripts/upload_dispatcher.py` (dry-run 기본 · Gumroad API v2 만 `--execute` + 환경변수 토큰)
- **테스트**: `tests/test_book_distribution.py`
- **무인 워크플로**: `.github/workflows/book-distribution.yml` (push + workflow_dispatch + 매일 KST 07:17) → `--verify` → 단위 테스트 → 리스팅·요약 갱신 → 변경 있을 때만 `[skip ci]` 커밋
- **하드게이트 ON**: 금지 브랜드·유료 채널·PD 불가 채널 하드차단 · 실수령 1,000원+ 하한 · AI 고지·PD 안내 필수 · PII/비밀값 0건 · `daily_upload_cap`/쿨다운/`bulk_risk` 하드가드(계정 정지 0건 최우선) · 허위 실적 0건(`live_url`+`platform_product_id` 둘 다 있을 때만 uploaded)
- 자세한 규칙·10,000권 샤딩·용량 계산: `data/book-distribution/README.md`
