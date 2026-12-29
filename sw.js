/* 세계 (글로벌클리너) 서비스 워커 — 홈화면 설치형(PWA) 껍데기 캐시.
   규칙
   · 같은 출처(github.io)에 앱이 여러 개 살아 있다 — 다른 앱의 캐시는 절대 지우지 않는다(global-cleaner-* 만).
   · donjul-api(게이트웨이)·github.com API 호출은 가로채지 않는다(항상 네트워크).
   · 데이터 JSON 은 network-first(최신 우선), 실패하면 캐시로 계속한다(자기복구 3차).
   · 2026-12-16 v1.1.0: 2창(일반 AI · AI 에이전트) 앱 껍데기로 교체 — 캐시 이름을 올려 새 화면이 바로 뜬다.
   · 2026-12-29 v1.3.0: 도서 판매처·입점 전담 화면(books.html) 추가 — K2 도서 배포 파이프.
   · 2026-12-29 v1.4.0: 192곳 통합 DB 병합 반영(175곳 정본) — books.html 동적 카운트·NEEDS_VERIFICATION 상태·merge-192-audit.json.
   · 2026-12-18 v1.2.0: 3창(일반 AI · AI 에이전트 · AI 커맨드센터)으로 통일 — win-cmd-wld.js 포함.
   · 2026-12-30 u1230b: 브랜드 표시명 63곳 해봄/Haebom 교체 — 약관·개인정보·환불·AI 고지·i18n·바닥글 반영. */
const CACHE = "global-cleaner-1.4.2-u1230b";
const SHELL = [
  "./", "./index.html", "./js/admin-hdr.js", "./js/agent-exec.js", "./js/vault.js", "./js/admin-entry.js", "./dashboard.html", "./home.html", "./books.html", "./manifest.json", "./version.json",
  "./pwa-update.js", "./share.html",
  "./css/app.css", "./css/captain3.css", "./assets/shield-bg.svg",
  "./js/config.js", "./js/i18n.js", "./js/i18n-app.js", "./js/i18n-screens.js", "./js/i18n-artifact.js",
  "./js/i18n-win.js", "./js/credits.js", "./js/markdown.js", "./js/deliver.js", "./js/jobs.js",
  "./js/api.js", "./js/chat-core.js", "./js/browser.js", "./js/screens.js", "./js/win-free.js",
  "./js/win-agent.js", "./js/win-cmd-wld.js", "./js/settings.js", "./js/vip.js", "./js/captain-live.js", "./js/app.js",
  "./js/onboarding.js", "./js/admin.js", "./js/support.js", "./js/captain-sdk.js",
  "./icons/icon-192.png", "./icons/icon-512.png",
  "./icons/icon-180.png", "./icons/icon-maskable-512.png",
  "./data/pipeline-100.json", "./data/run-report.json"
];

self.addEventListener("install", (e) => {
  /* cache:"reload" — 브라우저 HTTP 캐시(깃허브 Pages 10분)에 갇힌 옛 파일을 새 캐시에 담지 않는다. */
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(SHELL.map((u) =>
        c.add(new Request(u, { cache: "reload" })).catch(() => {})
      )))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("message", (e) => { if (e.data && e.data.type === "SKIP_WAITING") self.skipWaiting(); });

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k.indexOf("global-cleaner-") === 0 && k !== CACHE).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  let u;
  try { u = new URL(req.url); } catch (err) { return; }
  if (u.origin !== self.location.origin) return;          /* 다른 출처(게이트웨이·API)는 그대로 통과 */
  const isData = u.pathname.indexOf("/data/") >= 0 || /\.json$/.test(u.pathname);

  if (isData) {
    e.respondWith(
      fetch(req).then((res) => {
        const cp = res.clone();
        caches.open(CACHE).then((c) => c.put(req, cp)).catch(() => {});
        return res;
      }).catch(() => caches.match(req).then((r) => r || new Response("{}", { headers: { "Content-Type": "application/json" } })))
    );
    return;
  }

  e.respondWith(
    caches.match(req).then((hit) => hit || fetch(req).then((res) => {
      const cp = res.clone();
      caches.open(CACHE).then((c) => c.put(req, cp)).catch(() => {});
      return res;
    }).catch(() => hit))
  );
});
