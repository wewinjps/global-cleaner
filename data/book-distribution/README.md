# 세계 K2 — 도서 판매처·입점 전담 파이프 정본 데이터 (`data/book-distribution/`)

기준일: `2026-12-29 KST` · 화면: <https://wewinjps.github.io/global-cleaner/books.html>
하드게이트 상태: **ON** (AI·저작권(PD)·실수령 1,000원+·금지 브랜드·PII 0건·상한/쿨다운)

## 3분업 구조

| 주체 | 맡은 일 | 어디에 있나 |
|---|---|---|
| **제미나이** | 책 제작 — 원고·번역·PDF/EPUB·표지·오디오북 → 인테이크 JSON 전달 | `acquired/{book_id}.json` 로 들어옴 (`--ingest`) |
| **피클** | 전 세계 판매처 계속 연결·개통·신규 발굴 — 175곳 DB 갱신, W-8BEN 등 1회 인증 안내, 신규 0원 판매처 7항목 검증 | `stores.json` · `storefront-discovery-log.json` (`--add-store`) |
| **세계 K2 앱** | 각 사이트 업로드 실행·큐 관리·결과 추적 — 상한·쿨다운 하드가드로 계정 정지 0건 | `upload-queue.json` · `listings/` · `scripts/upload_dispatcher.py` · `books.html` |

## 현재 실측 상태 (2026-12-29)

- **판매처 175곳** = 기존 85곳 정본(84곳 팩 + 작가와 보완 1곳) + **192곳 통합 DB 병합 90곳** (2026-12-29).
  192행 중 기존 매칭 84 · 내부 중복 정리 18행 · 신규 편입 90곳 — 상세 감사는 `merge-192-audit.json`.
  그중 CSV 36번 Lulu 행은 2026 공식 도움말 실측(**Lulu Bookstore 직판 전용** — 90% 로열티·상품 수 무제한·PD 직판 허용·NEEDS_1TIME_ACTION)으로 승격했습니다.
  - `LIVE_READY` **6곳**: Gumroad · Payhip · Ko-fi · 작가와 · 부크크 · 크티
  - `NEEDS_1TIME_ACTION` **11행 / 6계정**: 유페이퍼 · Amazon KDP(US·JP·IN·BR·MX 5행 통합) · Apple Books(US·JP 2행 통합) · Author's Republic · Spotify for Authors · **Lulu Bookstore(직판 전용)**
  - `NEEDS_VERIFICATION` **26곳(신규 0원 후보·업로드 대상 아님)**: Fourthwall(한국 Stripe Connect ✓·공개 업로드 API → 2번째 ebook_upload_api 후보) · Buy Me a Coffee · Patreon · Beacons · Itch.io(프로젝트 한도 ticket #434436) · 프드프 · 팟빵 · Mixam·Gelato·Printify·BookVault·Peecho(pod_order_api) 등
  - `ORIGINAL_ONLY` **1곳**: Voices by INaudio (PD 전면 금지)
  - `FORBIDDEN` **7곳(하드차단)**: Barnes & Noble Press · audiobook.jp · ACX/Audible 직접 · StreetLib One · StreetLib IT · **Lemon Squeezy**(2027-03-31 종료) · **OkadaBooks**(2023-11-30 종료)
  - `BLOCKED_OR_PAID` **33곳**: Google Play Books(비승인) · Kobo Writing Life 계열(PD 금지) · Draft2Digital · PublishDrive(2026-12 무료 플랜 폐지, $16.99/월~) · Soundwise($47/월~) · Substack(한국 Stripe 정산 불가) · Shopify·WooCommerce·Etsy·Podia·Sellfy·Stan Store·Kajabi·Teachable(유료) · 네이버 오디오클립(2025-12-31 종료) 등
  - `VIA_AGGREGATOR` **75곳** · `NOT_STARTED` **16곳**
  - **API 구분(`api_kind`)**: `ebook_upload_api` 2곳(Gumroad·Fourthwall) · `pod_order_api` 6곳(Mixam·Gelato·Printify·BookVault·Peecho·Lulu Direct) · `no_public_product_api` 167곳
- **카탈로그**: 고전 명작 100권 마스터(`#001~#100`, Batch_01~10) + **실제 확보 책 20권** `vol001-o-henry` ~ `vol020-saki-mansfield`
  - `passed` 19권: vol001(오 헨리) · vol002(포) · vol003(셜록 홈즈) · vol004(모파상) · vol005(카프카) · vol006(체호프) · vol007(와일드) · vol008(잭 런던) · vol009(톨스토이) · **vol011(도스토옙스키) · vol012(H. G. 웰스) · vol013(러브크래프트) · vol014(스티븐슨) · vol015(호손) · vol016(쥘 베른) · vol017(아쿠타가와) · vol018(고골) · vol019(푸시킨·투르게네프) · vol020(사키·맨스필드)** — 2026-12-29 전수 검수 PASS(차례 실측 대조·PII 0·KR/US PD 확인·육안 4컷). vol013(1919~1928)·vol017(1915~1922)·vol020(1911~1922) 모두 초판 ≤1930 → US PD 안전(`kr_only` 0권)
  - `fix_needed` 1권: **vol010(김유정)** — 제출 PDF가 14쪽 `layout_preview`(8편 본문 ‘원문 삽입 위치’ 플레이스홀더·차례 ‘—’)라 업로드 보류. 미국 95년 룰(초판 1933~1937 → 2029~2033 US PD) 주의 메모 `pd_notes` 포함
  - 플래그: US 95년 룰 확인 `#062 · #091 · #092` / 오 헨리 중복 정리 `#021~#025`
- **업로드 대기열 220건** (20권 × 11판매처): `api_ready` 20 (Gumroad 20) · `browser_queue` 100 (책당 Payhip·Ko-fi·작가와·부크크·크티) · `needs_1time_auth` 100 (책당 유페이퍼·Apple Books·Lulu·Amazon KDP(en)·Author's Republic(audio)) · `blocked` 0
  - 현재 `queue_state`: `uploaded` 1(vol001 Gumroad, 2026-12-29) · **`ready_for_next_day` 18**(vol002~009·vol011~020 Gumroad — 오늘 상한·쿨다운 도달로 2026-12-30 14:43 KST부터 하루 1건 순번 `next_day_order` 1~18 · `scheduled_for` 2026-12-30~2027-01-16, 신규 10권은 순번 9~18 = 2027-01-07~2027-01-16) · `queued_browser` 95 · `needs_1time_auth` 57 · `waiting_asset` 40 · `needs_review_fix` 9(vol010 국문판)
- **가격(장수×퀄리티 차등)**: 표준(100~159쪽) 4,900원/$3.99 = vol001·vol002·vol005·vol006·vol007·vol008·vol009·vol011~vol020 · 장편(160~239쪽) 6,900원/$4.99 = vol003·vol004 · 경량(30~99쪽) 2,900원/$2.99 = vol010(미리보기 임시, 완성본 재산정). 전 채널 실수령 1,000원 이상 검산 PASS(`price-check.json`).

## 파일 지도

| 파일 | 내용 |
|---|---|
| `stores.json` | 175곳 정본 DB. 상태·수수료·PD 정책·AI 고지·정산·상한/쿨다운·7항목 체크리스트·`api_kind` |
| `merge-192-audit.json` | 192곳 통합 DB 병합 감사 — 기존 매칭 84 · 내부 중복 18 · 신규 90 · 제미나이 오표기 정정 · 원문 검증 근거 |
| `catalog.json` | 고전 100권 마스터 + 확보 책 레코드(현재 100권 ≈ 100KB) |
| `catalog/index.json` + `catalog/batch_01..10.json` | **샤딩**: 배치별 10권 샤드(≈8~9KB). `books.html` 은 선택 배치 1개만 지연 로드 |
| `acquired/vol001..vol020.json` | 실제 확보 책 20권 파일 레코드(SHA-256·검수 이슈·pd_notes·가격·에디션·리스팅 원문). 상품 파일 PDF 는 **저장소에 넣지 않음**(공개 다운로드 방지, `public_path: null`) |
| `upload-queue.json` | 실제 확보 책 기준 **컴팩트 큐** (책×판매처, 220행) + 샤딩 규칙 + `ready_for_next_day` 순번(`next_available_at`·`scheduled_for`·`next_day_order`) |
| `listings/index.json` + `listings/{book_id}.json` | 책별 복붙 리스팅 초안 (언어별 도서 소개 1회 + 채널별 등록 카드) |
| `price-check.json` | 장수×퀄리티 차등가 + 플랫폼별 실수령 검산 (1,000원 미달 시 자동 상향) |
| `storefront-discovery-log.json` | 기존 DB 밖 발굴 후보·검증 편입(Lulu)·제외·7항목 체크리스트·`--add-store` 접수 로그 |
| `summary.json` | KPI·큐·카탈로그·확장 계획 요약 (화면 첫 로드용) |
| `verify-report.json` · `upload-report.json` | 하드게이트 검증 결과 · upload_dispatcher dry-run 리포트 |
| `ingest-example.json` | 제미나이 → 세계 K2 인테이크 JSON 예시 |
| `intake/example-store.json` | 신규 거래처 `--add-store` 입력 예시 (예시 — 실제 편입 대상 아님) |

## 명령어 (표준 라이브러리만 · pip 0건)

```bash
# 1) 하드게이트 전수 검사 (금지 브랜드·유료·PII·1,000원 하한·플래그·샤딩·요약 정합성)
python3 scripts/book_distribution.py --verify

# 2) 새 책 1권 등록 (제미나이 제작 → 검수 후)
python3 scripts/book_distribution.py --ingest data/book-distribution/ingest-example.json

# 3) 신규 거래처 7항목 검증 → 통과 시 LIVE_READY/NEEDS_1TIME_ACTION, 실패 시 자동 차단
python3 scripts/book_distribution.py --add-store data/book-distribution/intake/<id>.json   # 입력 예시: intake/example-store.json (예시 — 실행 금지)

# 4) 파생 데이터 재계산
python3 scripts/book_distribution.py --build-queue
python3 scripts/book_distribution.py --build-shards
python3 scripts/book_distribution.py --build-listings
python3 scripts/book_distribution.py --price-check
python3 scripts/book_distribution.py --stats

# 5) 업로드 디스패처 (기본 dry-run — 네트워크 0건)
python3 scripts/upload_dispatcher.py
python3 scripts/upload_dispatcher.py --book vol001-o-henry --verbose
#    실제 실행은 --execute + 환경변수 GUMROAD_ACCESS_TOKEN 이 둘 다 있을 때 Gumroad API v2 만.
#    토큰은 저장소·코드에 저장하지 않는다.

# 6) 단위 테스트
python3 -m unittest discover -s tests -p "test_book_distribution.py" -v
```

## 하드게이트 (코드 레벨 차단)

1. **금지 브랜드·유료 채널·PD 불가·ORIGINAL_ONLY·대행사 경유 전용**은 `upload-queue.json` 에 0건.
   (B&N Press · audiobook.jp · ACX/Audible 직접 · StreetLib · Voices by INaudio · Google Play Books · Kobo W.L.(PD) · D2D(유료) · tolino(€500) …)
2. **실수령 1,000원 하한**: 수수료 + 결제 + W-8BEN 10%(보수) + KDP 전송비($0.15/MB) 공제 후 1,000원 미만이면 가격 자동 상향.
3. **검수 게이트**: `review_status != passed` 이면 dispatcher 가 `review_not_passed` 로 차단.
4. **AI 고지·PD 안내**: 모든 리스팅에 포함(누락 시 verify FAIL).
5. **PII·비밀값 0건**: 공개 산출물 전수 스캔(실명·전화·주소·계좌·이메일·토큰 패턴).
6. **허위 실적 0건**: `queue_state == "uploaded"` 는 `live_url` 과 `platform_product_id` 가 둘 다 있을 때만.

## 업로드 상한·쿨다운 하드가드 (`upload_dispatcher.py` + `stores.json`)

계정 정지 리스크 0건이 최우선입니다. dispatcher 는 매 항목마다 아래를 강제합니다.

- `daily_upload_cap` — 공식/실측 상한. 예: **Amazon KDP `3`**(2023-09 공식, 계정당 1일 3 titles) · **부크크 `"1_sequential_review"`**(추가 도서 1건 단위 순차 심사) · **Spotify for Authors `"20_per_week"`**(주 20권 → 하루 2건 보수 환산)
- **미확인(null) 사이트는 지어내지 않고 `daily_upload_cap: null` + `daily_upload_cap_note: "검증 필요"`** · 하드가드 기본 **1건/일** (권고 1~2건/일)
- `upload_cooldown_minutes` = `ceil(1440 / 일일 상한)` 보수 간격 (공식 쿨다운이 아니라 상한을 24시간에 균등 배분한 하드가드) — 예: KDP 480분, 미확인 1440분
- `bulk_risk`: `low | medium | high | forbidden` — `high`/`forbidden` 은 dispatcher 가 차단
- `product_limit`: 공식 상품 수 상한 — Payhip `unlimited` · Ko-fi `600`(Free, 25GB) · Gumroad 미기재 · Lulu `unlimited`
- **일일 상한 도달 시 → 업로드 중단, 다음 날(KST 00:00) 자동 이월**. 쿨다운 미경과 → 대기. 실제 시도만 `upload-ledger.json` 에 기록(dry-run 0건).
- **`ready_for_next_day`**: 오늘 상한·쿨다운에 걸린 API 대기 항목은 차단이 아니라 내일 대기열로 정렬(`next_available_at` = 다음 날 00:00과 마지막 시도+쿨다운 중 늦은 시각 · `scheduled_for` · `next_day_order`). 하루 상한이 1건이면 순번마다 `scheduled_for` 를 하루씩 배정.
- **Gumroad API v2 페이로드(2026-12-29 vol001 실측 수정)**: `/files/complete` 는 `parts[][part_number]`·`parts[][etag]` 반복 키( `parts[0]` 형식 400 거부) · `/products` 는 `tags[]` 반복 키 + `category`(`fiction-books`) · 커버 PNG는 `/direct_uploads` → PUT → `/products/{id}/covers` 로 첨부.
- **Lulu Bookstore** 는 직판 전용 — 외부 `Retail Distribution`($4.99 유료·PD 금지) 절대 금지 플래그가 stores.json 에 박혀 있습니다.

## 10,000권+ 확장 — 샤딩 규칙과 예상 용량

| 대상 | 현재 (100권 카탈로그 · 실책 1권) | 10,000권일 때 | 규칙 |
|---|---|---|---|
| `stores.json` | 175곳 ≈ 380KB | ≤300곳 ≈ 0.6MB | 단일 파일 유지 |
| `catalog.json` | 100권 ≈ 100KB | 인덱스 전환(≈25KB) | 500권 초과 시 `catalog.json` 은 `shards[]` 인덱스만 남기고 `load_catalog_books()` 가 샤드를 합쳐 읽음 |
| `catalog/batch_XX.json` | 10샤드 × 10권 ≈ 8.8KB | **100샤드 × 100권 ≈ 80~100KB** | `books.html` 은 선택 배치 1개만 지연 로드 |
| `upload-queue.json` | 11행 ≈ 22KB | 활성 큐 최대 **2,000행 ≈ 1.8MB** · 10,000권 × 큐 대상 11판매처 = **110,000행 → 샤드 55개** (`queue/shard_NNN.json`) | 175곳 전체(1,750,000행)를 한 파일에 쌓지 않음. 완료분은 `queue/archive/YYYY-MM.jsonl` 로 이동 |
| `listings/{book_id}.json` | 1권 ≈ 53KB (11채널) | ≈ 44KB/권 → 활성 큐 책만 생성, 100권 단위 샤드로 묶거나 생성 시점에만 커밋 | 도서 소개는 언어별 1회 저장(채널 중복 0), 필요 시 지연 로드 |
| `books.html` 첫 로드 | summary 6KB + stores 380KB + queue 22KB + catalog/index 2KB ≈ **410KB** | 동일 (≈450KB) | 카탈로그·리스팅은 탭/버튼 클릭 때만 요청 |
| GitHub Pages 무료 한도 | 문제 없음 | 카탈로그 샤드 ~9MB + 큐 ~100MB + 리스팅 활성분만 — 1GB 한도 내 | 상품 원본 PDF/MP3 는 저장소에 넣지 않음(정산·다운로드 서버가 따로 처리) |

> 10,000권은 **미리 빈 더미를 만들지 않습니다**. 실제 확보 책(`acquired_books`)만 큐·리스팅이 생기며, 위 규칙으로 자동 분할됩니다.

## 신규 거래처 접수·검증 흐름 (`--add-store`)

1. 사용자·피클이 신규 거래처 JSON을 받아 `storefront-discovery-log.json` 의 `candidates` 에 `status: "needs_verification"` 으로 적는다.
2. 피클이 공식 도움말·정책 원문으로 **7항목**을 확인한다.
   `cost_zero` · `pd_allowed` · `ai_allowed` · `lang_kr_or_en` · `payout_kr` · `tax_w8ben` · `account_ban_risk`
3. `python3 scripts/book_distribution.py --add-store data/book-distribution/intake/<id>.json`
4. 판정:
   - `bulk_risk=forbidden` → **FORBIDDEN** (하드차단)
   - `cost_zero=false` → **BLOCKED(PAID)**
   - `pd_allowed=false` / `pd_policy=prohibited` → **BLOCKED(PD_BLOCK)**
   - `ai_allowed=false` → **BLOCKED(AI_BLOCK)**
   - 7항목 PASS + 정산·세무 준비 → **LIVE_READY** / 1회 조치 필요·미확인 → **NEEDS_1TIME_ACTION**
5. 편입 즉시 `upload-queue.json` · `listings/` · `summary.json` · `verify-report.json` 자동 재계산. `intake_log` 에 판정 기록.

## 제미나이 인테이크 JSON (`--ingest`)

`ingest-example.json` 참고. 필수 키: `book_id` · `title_kr` · `title_en` · `author_kr` · `author_en` · `death_year`(≤1954) · `language`(ko/en) · `is_pd: true` · `pd_basis` · `pages` · `files[]` · `review_status`(passed/fix_needed/pending) · `ai_disclosure_ko` · `pd_statement_ko` · `publisher_brand`(허용: MoneyArchiveLab / Studio Haebom / Haebom Studio / 꿀팁노트) · `listing{}`.
가격 필드는 생략하면 **장수×퀄리티 차등 가격표**로 자동 산정됩니다. PII·금지 브랜드가 검출되면 등록이 거부됩니다.

## 공개 브랜드·PII 규칙

- 공개 브랜드: `MoneyArchiveLab` · `Studio Haebom` · `Haebom Studio` · `꿀팁노트` 만 사용.
- 실명·전화·주소·계좌·주민등록번호·이메일 0건 (verify 가 공개 산출물 전수 스캔).
