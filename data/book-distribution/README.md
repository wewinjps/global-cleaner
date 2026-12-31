# 세계 K2 — 도서 판매처·입점 전담 파이프 정본 데이터 (`data/book-distribution/`)

기준일: `2026-12-31 KST` (Wave 6 · 7A · 7C 실측 반영) · 화면: <https://wewinjps.github.io/global-cleaner/books.html>
하드게이트 상태: **ON** (AI·저작권(PD)·실수령 1,000원+·금지 브랜드·PII 0건·상한/쿨다운)

## 3분업 구조

| 주체 | 맡은 일 | 어디에 있나 |
|---|---|---|
| **제미나이** | 책 제작 — 원고·번역·PDF/EPUB·표지·오디오북 → 인테이크 JSON 전달 | `acquired/{book_id}.json` 로 들어옴 (`--ingest`) |
| **피클** | 전 세계 판매처 계속 연결·개통·신규 발굴 — 185곳 DB 갱신, W-8BEN 등 1회 인증 안내, 신규 0원 판매처 7항목 검증 | `stores.json` · `storefront-discovery-log.json` (`--add-store`) |
| **세계 K2 앱** | 각 사이트 업로드 실행·큐 관리·결과 추적 — 상한·쿨다운 하드가드로 계정 정지 0건 | `upload-queue.json` · `listings/` · `scripts/upload_dispatcher.py` · `books.html` |

## 현재 실측 상태 (2026-12-30)

- **판매처 185곳** = 기존 85곳 정본(84곳 팩 + 작가와 보완 1곳) + **192곳 통합 DB 병합 90곳** (2026-12-29) + **2026-12-30 wave5 신규 10곳**(Systeme.io·Portaly·포스타입·Creem·Polar.sh·Whop·Stuvia·Classful·RedCircle·pixivFANBOX).
  192행 중 기존 매칭 84 · 내부 중복 정리 18행 · 신규 편입 90곳 — 상세 감사는 `merge-192-audit.json`.
  그중 CSV 36번 Lulu 행은 2026 공식 도움말 실측(**Lulu Bookstore 직판 전용** — 90% 로열티·상품 수 무제한·PD 직판 허용·NEEDS_1TIME_ACTION)으로 승격했습니다.
  **2026-12-30 wave2 실측 개통**: Lulu 계정·이메일 인증 완료(Payee는 첫 프로젝트에서) · Fourthwall 샵 `haebom-shop.fourthwall.com`(Coming soon) + Open API 발급·200(Stripe 온보딩 대기) · Buy Me a Coffee `buymeacoffee.com/haebombooks` 개명·Stripe 연결(Shop KYC 대기) · BOOTH `haebom-books.booth.pm` LIVE(PayPal) · note 한국 정산 불가 BLOCKED. 판매처 표시명은 `해봄 (Haebom)`(저자=원작 고전 작가, 편집·번역=Haebom). 2026-12-30 06:00 표기 통일: BOOTH·Buy Me a Coffee·Fourthwall 숍 표시명에서 '출판사' 병기 제거 → **`해봄 (Haebom)` / `Haebom`**(공개 페이지 실측). 2026-12-31 wave7A 표시명 정리: Payhip 헤더 `Studio Haebom`→**`Haebom`** · Ko-fi 표시명 `MoneyArchiveLab`→**`Haebom`** · 크티 플레이스명 `머니아카이브랩`→**`해봄`**(+커버 배너 딥그린·골드 1176×240 · 프로필 골드북 아이콘 교체, wave7C) — 슬러그·상품 링크·정산 불변.
  - `LIVE_READY` **12곳**: Gumroad · Payhip · Ko-fi · 작가와 · 부크크 · 크티 · **BOOTH**(2026-12-30 개통 · haebom-books.booth.pm · PayPal 정산) · **XinXii**(wave4 · 무료·로열티 70%·PayPal €20 · 2026-12-30 en004-maupassant LIVE €3.99 · 2026-12-31 en005-kafka LIVE €3.99 · 542388) · **Lulu Bookstore**(wave6 · Lulu Bookstore 직판 전용 · 90% · en004-maupassant LIVE $3.99 · 57mzez6 · 2026-12-31 en005-kafka LIVE $3.99 · 95rnz9w · PayPal Payee 5v77wg) · **Systeme.io**(wave5 · PayPal Connected·0% · en004-maupassant LIVE $3.99) · **Portaly**(wave5 · portaly.cc/haebom · PayPal · en004-maupassant LIVE $5) · **포스타입**(wave5 · postype.com/@haebom-books · vol001 홍보글 LIVE) · **크티** 플레이스명 `해봄`(2026-12-31)
  - `NEEDS_1TIME_ACTION` **21행 / 16계정**: 유페이퍼 · Amazon KDP(US·JP·IN·BR·MX 5행 통합) · Apple Books(US·JP 2행 통합) · Author's Republic · Spotify for Authors(결제 프로필 주민등록번호 대기) · **Fourthwall**(샵·Open API 개통 · Stripe Connect 온보딩 대기) · **Buy Me a Coffee**(페이지 개명·Stripe 연결 · Shop KYC 대기) · **Pubu**(SMS 인증) · **Readmoo/mooPub**(여권·은행) · **e-Sentral**(CAPTCHA·메일 활성화) · **Ookbee/Meb**(신분증 번호·사진) · **DLsite**(서클 등록·본인확인서류) · **Creem**(KYC·출금계좌) · **Polar.sh**(Stripe hCaptcha·계좌) · **Whop**(Sumsub 신분증·셀피) · **Stuvia**(프로필 모달)
  - `NEEDS_VERIFICATION` **24곳(신규 0원 후보·업로드 대상 아님)**: Patreon · Beacons · Itch.io(프로젝트 한도 ticket #434436) · 프드프 · 팟빵 · Mixam·Gelato·Printify·BookVault·Peecho(pod_order_api) 등 (Fourthwall·Buy Me a Coffee는 2026-12-30 실측 개통으로 NEEDS_1TIME_ACTION 승격)
  - `ORIGINAL_ONLY` **1곳**: Voices by INaudio (PD 전면 금지)
  - `FORBIDDEN` **8곳(하드차단)**: Barnes & Noble Press · audiobook.jp · ACX/Audible 직접 · StreetLib One · StreetLib IT · **Lemon Squeezy**(2027-03-31 종료) · **OkadaBooks**(2023-11-30 종료) · **pixivFANBOX**(wave5 · AI 생성 콘텐츠 업로드 금지 필수 서약)
  - `BLOCKED_OR_PAID` **38곳**: **Notion Press**(2026-12-30 wave6 실측: eBook 제작·유통 Rs.5,000 + GST 유료 확인 → 강등) · **note**(2026-12-30 실측: 수익 지급은 일본 국내 은행 계좌만 — 한국 거주자 정산 불가) · **BCCKS**(wave4 · 계정 개통·일본 국내은행 계좌 전용) · **Classful**(wave5 · 미국 Stripe 전용) · **RedCircle**(wave5 · Stripe Express 한국 미지원) · Google Play Books(비승인) · Kobo Writing Life 계열(PD 금지) · Draft2Digital · PublishDrive(2026-12 무료 플랜 폐지, $16.99/월~) · Soundwise($47/월~) · Substack(한국 Stripe 정산 불가) · Shopify·WooCommerce·Etsy·Podia·Sellfy·Stan Store·Kajabi·Teachable(유료) · 네이버 오디오클립(2025-12-31 종료) 등
  - `VIA_AGGREGATOR` **75곳** · `NOT_STARTED` **6곳**
  - **API 구분(`api_kind`)**: `ebook_upload_api` 2곳(Gumroad·Fourthwall) · `pod_order_api` 6곳(Mixam·Gelato·Printify·BookVault·Peecho·Lulu Direct) · `no_public_product_api` 177곳
- **카탈로그**: 고전 명작 100권 마스터(`#001~#100`, Batch_01~10) + **실제 확보 책 45권** — `vol001-o-henry`~`vol020-saki-mansfield`(20권) + **2026-12-30 신규 25권**(국문 23권 `vol021`~`vol049` + 영문 2권 `en004-maupassant`·`en005-kafka`)
  - `passed` 44권: 기존 19권(vol001~009·vol011~020) + **2026-12-30 신규 25권** — ① 뮤즈 102권 완전 비겹침 `unique_vs_muse` 18권(vol021 체스터턴 · vol022 르블랑 · vol023 올컷·버넷 · vol024 트웨인 · vol027 콜린스·르 파뉘 · vol028 헨리 제임스 · vol029 클라이스트·호프만 · vol030 M. R. 제임스·블랙우드 · vol037 도데·메리메 · vol038 어빙·헤일 · vol040 나쓰메 소세키 · vol042 안드레예프·고리키 · vol043 타고르 · vol044 이솝 우화 60선 · vol046 발자크·졸라 · vol047 부닌·쿠프린 · vol048 버지니아 울프 · vol049 로렌스·하디) · ② 부분 겹침·신규 비중 뚜렷 `unique_vs_muse` 5권(vol026 시튼·키플링[리키 티키 타비·모글리의 형제들↔뮤즈 #87 정글북 선집, 면적 25%] · vol032 그림 형제[백설공주·헨젤과 그레텔↔#30·#37, 35%] · vol033 비어스·제이컵스[아울크릭 다리·원숭이 손↔#8·#5, 37%] · vol039 워튼·쇼팽[한 시간의 이야기↔#7, 4%] · vol041 길먼·주잇[노란 벽지↔#9, 21%]) · ③ 영문판 `muse_kr_exists_en_new` 2권(en004 기 드 모파상 Selected Stories 121쪽 · en005 프란츠 카프카 Selected Stories 120쪽 — 영문 신역·global-cleaner 영문판 중복 0건). 전 권 실측 검수 PASS(PDF 쪽수·글자 수·`U+FFFD`/`□` 0·PII 0·차례 대조·육안 4컷·KR/US PD 확인)
  - `fix_needed` 1권: **vol010(김유정)** — 제출 PDF가 14쪽 `layout_preview`(8편 본문 ‘원문 삽입 위치’ 플레이스홀더·차례 ‘—’)라 업로드 보류. 미국 95년 룰(초판 1933~1937 → 2029~2033 US PD) 주의 메모 `pd_notes` 포함
  - `muse_overlap` / `hold_dedup` 6권(큐 미적재 — 뮤즈 102권과 수록작 대부분 겹침): **vol025 콘래드**(어둠의 심장 1/3·면적 ≈51% ↔ 뮤즈 #58) · **vol031 안데르센**(5/6편 ↔ #19·#20·#25·#29·#50, 76%) · **vol034 디킨스**(크리스마스 캐럴 91/127쪽 72% ↔ #60) · **vol036 멜빌**(필경사 바틀비 1/2·44% ↔ #34) · **vol045 이상한 나라의 앨리스**(100% ↔ #66) · **vol050 더블린 사람들**(7편 ↔ #86 더블린 사람들 대표작 선집)
  - `fix_needed` 2026-12-30 추가 4권(큐 미적재): **vol035 현진건** — 원문 본문 없이 해설·강독 가이드만(원문은 위키문헌 URL·로컬 빌더로 대체, ‘완역’ 미충족) · **en001 오 헨리** 21쪽 증명용 PDF(8편 본문 슬롯) · **en002 포** 52쪽(7편 중 4편만 본문·3편 슬롯) · **en003 셜록** 19쪽 에디토리얼만(본문 0편)
  - 뮤즈 102권 대조 플래그: 기존 등록분 vol001~020 중 11권에 `muse_dedup` 필드만 부착(`partial_overlap` vol002·003·006·014 + `partial_overlap_minor` vol001·004·005·007·011·017·020) · 삭제 없음 · 신규 25권은 모두 `muse_dedup.status` 기록
  - **출판사·작가 임프린트(2026-12-30 확정·전권 일괄)**: 출판사·번역·편집 = **`해봄`**(국문) / **`Haebom`**(영문) — 전 45권 `publisher_brand`·`translator_kr`·`translator_en` 반영 완료. 구 브랜드명·구 스튜디오명 표기 전면 금지(허용 브랜드 = `해봄`, `Haebom` 뿐). 잔존 구 계정 URL(불변)만 남음.
  - **44종 해봄(Haebom) 리브랜드 반영(2026-12-30)**: PDF·표지에서 구 브랜드 '웹툴마켓'을 '해봄'으로 교체한 44종(국문 42·영문 2)의 `files[]` sha256·bytes와 `review_note`·에디션 note를 새 값으로 갱신(원작자 `author_kr/author_en` 유지, FAIL 16건은 미변경). 파일명에 구 브랜드가 있던 vol007·vol032 2종은 `*_해봄.pdf`·`*_haebom.pdf`로 rename.
  - 플래그: US 95년 룰 확인 `#062 · #091 · #092` / 오 헨리 중복 정리 `#021~#025`
- **업로드 대기열 1203건** (27채널 = LIVE 12 + 1회인증 15): `api_ready` 45 (Gumroad 45) · `browser_queue` 487 · `needs_1time_auth` 671 · `blocked` 0
  - 채널별 27곳: 45건 채널 = Gumroad·Payhip·Ko-fi·Amazon KDP·Author's Republic·Lulu·BOOTH·Fourthwall·Buy Me a Coffee·XinXii·Systeme.io·Portaly·Creem·Polar.sh·Whop·Stuvia·Pubu·Readmoo·e-Sentral·Ookbee/Meb·DLsite · 43건 채널 = 유페이퍼·부크크·크티·Apple Books·작가와·포스타입
  - 현재 `queue_state`: **`uploaded` 15**(vol001 Gumroad 2026-12-29 · en004 BOOTH·Payhip·Ko-fi 2026-12-30 · wave6 9건: en004 XinXii·Portaly·Systeme.io·Lulu, en005 BOOTH·Payhip·Ko-fi, vol001 크티·포스타입 · wave7A 2건: en005 Lulu 95rnz9w·XinXii 542388 2026-12-31) · **`submitted_review` 2**(vol001 부크크·작가와) · **`ready_for_next_day` 43**(Gumroad, `next_day_order` 1~43 · `scheduled_for` 2026-12-30~2027-02-10: 1 en004 2026-12-30 · 2 en005 2026-12-31 · 3~20 기존 vol002~020 2027-01-01~18 · 21~43 신규 국문 23권 2027-01-19~02-10 — 스냅샷 시각 2026-12-30 11:05:44 KST 고정으로 불변) · `queued_browser` 418 · `needs_1time_auth` 360 · `waiting_asset` 346 · `needs_review_fix` 19(vol010 미리보기 19채널)
  - **BOOTH 수수료 근사 한계(정직 메모)**: BOOTH는 실제 표시·정산가가 **JPY**(서비스이용료 5.6% + 45엔)지만, 기존 스키마를 바꾸지 않고 USD 환산 근사치(`0.944P − $0.30`, 45엔≈$0.30 가정)로 실수령을 계산합니다. 실제 등록·정산은 JPY 기준으로 확인해야 합니다. 각 리스팅 `store_rules`·`fee_model.label`에 동일 명시.
  - **기발행 중복 주의 유지**: `vol003-sherlock` Gumroad는 기발행 동일 선집(셜록 홈즈 선집)·뮤즈 102권 5편 중 3편 겹침으로 **Gumroad 자동발행 건너뛰기 대상**, `vol014-stevenson` Gumroad는 지킬 박사와 하이드(60쪽) 부분 중복 주의 — 두 항목 모두 큐 `notes`와 `deliverables/classics-100/live_store_dedup_2026-12-30.md`에 표시합니다(명단·스케줄 규칙 불변).
- **가격(장수×퀄리티 차등)**: 표준(100~159쪽) 4,900원/$3.99 = vol001·vol002·vol005·vol006·vol007·vol008·vol009·vol011~vol020 · 장편(160~239쪽) 6,900원/$4.99 = vol003·vol004 · 경량(30~99쪽) 2,900원/$2.99 = vol010(미리보기 임시, 완성본 재산정). 전 채널 실수령 1,000원 이상 검산 PASS(`price-check.json`). 2026-12-30 신규 25권은 전권 100~159쪽 표준(4,900원/$3.99).

## 파일 지도

| 파일 | 내용 |
|---|---|
| `stores.json` | 185곳 정본 DB. 상태·수수료·PD 정책·AI 고지·정산·상한/쿨다운·7항목 체크리스트·`api_kind` |
| `merge-192-audit.json` | 192곳 통합 DB 병합 감사 — 기존 매칭 84 · 내부 중복 18 · 신규 90 · 제미나이 오표기 정정 · 원문 검증 근거 |
| `catalog.json` | 고전 100권 마스터 + 확보 책 레코드(현재 100권 ≈ 100KB) |
| `catalog/index.json` + `catalog/batch_01..10.json` | **샤딩**: 배치별 10권 샤드(≈8~9KB). `books.html` 은 선택 배치 1개만 지연 로드 |
| `acquired/vol001..vol020.json` | 실제 확보 책 20권 파일 레코드(SHA-256·검수 이슈·pd_notes·가격·에디션·리스팅 원문). 상품 파일 PDF 는 **저장소에 넣지 않음**(공개 다운로드 방지, `public_path: null`) |
| `upload-queue.json` | 실제 확보 책 기준 **컴팩트 큐** (책×판매처, 1203행) + 샤딩 규칙 + `ready_for_next_day` 순번(`next_available_at`·`scheduled_for`·`next_day_order`) |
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
| `upload-queue.json` | 620행 ≈ 1.2MB | 활성 큐 최대 **2,000행 ≈ 1.8MB** · 10,000권 × 큐 대상 14판매처 = **140,000행 → 샤드 70개** (`queue/shard_NNN.json`) | 175곳 전체(1,750,000행)를 한 파일에 쌓지 않음. 완료분은 `queue/archive/YYYY-MM.jsonl` 로 이동 |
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

`ingest-example.json` 참고. 필수 키: `book_id` · `title_kr` · `title_en` · `author_kr` · `author_en` · `death_year`(≤1954) · `language`(ko/en) · `is_pd: true` · `pd_basis` · `pages` · `files[]` · `review_status`(passed/fix_needed/pending) · `ai_disclosure_ko` · `pd_statement_ko` · `publisher_brand`(허용: 해봄 / Haebom) · `translator_kr`(해봄) · `translator_en`(Haebom) · `listing{}`.
가격 필드는 생략하면 **장수×퀄리티 차등 가격표**로 자동 산정됩니다. PII·금지 브랜드가 검출되면 등록이 거부됩니다.

## 공개 브랜드·PII 규칙

- 공개 브랜드: **`해봄` · `Haebom` 만 사용**(2026-12-30 지시 — 구 브랜드명 전면 금지). 고전은 원작자 병기 + 번역·편집 `해봄 (Haebom)`.
- 실명·전화·주소·계좌·주민등록번호·이메일 0건 (verify 가 공개 산출물 전수 스캔).
