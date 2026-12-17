# TrueUp 2: 공개 화면 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 서버가 자고 있어도 바로 열리고, 검사가 멈추면 스스로 멈췄다고 말하는 공개 상태 화면을 올린다.

**Architecture:** FastAPI가 최근 24시간 결과를 `GET /api/v1/status` 하나로 준다. Next.js가 이걸로 페이지를 미리 만들어 두고, 검사가 끝날 때마다 서버가 갱신을 요청한다. 현재 시각이 필요한 계산(멈춤, 빠진 검사)은 방문자의 브라우저가 순수 함수로 한다.

**Tech Stack:** 기존 백엔드 그대로. 화면은 Next.js 16.5(App Router), React 19.3, TypeScript, CSS Modules, Vitest 5. 차트 라이브러리 없이 SVG로 그린다

**Spec:** `docs/design.md` 8, 10, 11절. 시안: `docs/mockups/status.png`, `stopped.png`, `lab.png`

**범위:** 공개 화면만. 관리자 화면(로그인, 검사 등록, 내부 주소 차단 보완)은 다음 계획, 고장 실험은 그다음 계획이다.

## Global Constraints

- 운영비 0원
- 상태값은 `ok`, `degraded`, `down`, `unknown`. 화면 글자는 정상, 주의, 고장, 확인 불가. `unknown`을 정상으로 세지 않는다
- 마지막 검사 후 3시간이 지나면 멈춘 것으로 보고 "검사가 멈춘 것 같음"을 띄운다
- 검사 설정 원문(`config`)과 요청 본문은 API로도 화면으로도 내보내지 않는다
- 화면에는 실제 값만 쓴다. 시안의 예시 숫자를 코드에 옮기지 않는다
- 비밀값은 환경변수에만 둔다. `NEXT_PUBLIC_`을 붙이지 않는다
- 응답은 `{"success", "data", "error"}` 봉투, JSON 키는 camelCase, 시각은 UTC ISO 8601. 화면 표시는 한국 시간
- 테스트는 실제 사이트, GitHub, 디스코드, 운영 서버를 부르지 않는다. 백엔드 커버리지 80% 이상
- 커밋, push, 계정, 환경변수 등록, 배포는 그때마다 사용자에게 확인한다

## Review Focus

1. 몇 시간 동안 방문자가 없었음: 첫 방문자가 옛 화면을 받아 "검사가 멈춘 것 같음"을 잘못 보면 안 된다 (Task 2, 3)
2. TrueUp을 켠 지 24시간이 안 됨: 켜기 전 시간을 "검사 빠짐"으로 세면 안 된다 (Task 4)
3. GitHub 예약이 20~50분 늦음: 아직 안 온 이번 검사를 바로 "빠짐"으로 세면 안 된다 (Task 4)
4. 화면을 새로 만드는 중에 API가 죽음: 오류 화면 대신 마지막으로 성공한 화면이 남아야 한다 (Task 3)
5. 한 번만 나쁨: 장애는 아직 안 열렸는데 "열린 장애 없음"만 보여서 문제가 없는 것처럼 보이면 안 된다 (Task 5)

## File Structure

```text
backend/src/trueup/
├── api/status.py            토큰 확인, GET /api/v1/status
├── queries/status.py        DB에서 읽어 응답 모양으로 바꿈
├── notify/web.py            화면 갱신 요청
└── config.py, api/app.py, engine/worker.py   수정
web/
├── next.config.ts           보안 헤더, 빌드 제한 시간
├── src/app/                 layout.tsx, page.tsx, lab/page.tsx, api/revalidate/route.ts, globals.css
├── src/lib/                 types.ts, fetchStatus.ts, timeline.ts, summary.ts, format.ts
├── src/components/          SiteHeader, Dashboard, DashboardView, Tiles, LatencyChart,
│                            Incidents, EventLog, StatusTimeline, CheckTable, WakeChart (각 .tsx)
└── tests/                   fixtures.ts, 위 lib/컴포넌트 테스트, cache.integration.test.ts
```

---

### Task 1: 조회 API

**Files:**
- Create: `backend/src/trueup/queries/__init__.py`, `backend/src/trueup/queries/status.py`, `backend/src/trueup/api/status.py`
- Modify: `backend/src/trueup/config.py`, `backend/src/trueup/api/app.py`, `.env.example`
- Test: `backend/tests/api/test_status.py`, `backend/tests/test_config.py`

**Interfaces:**
- Consumes: `models.py`, `domain/schedule.py`의 `latest_slot`, `TOLERANCE`, `probes/registry.py`의 `parse_config`
- Produces: `Settings.web_token: SecretStr | None` (32자 이상, 빈 값은 None), `read_status(session: Session, now: datetime) -> dict[str, Any]`, 그리고 아래 응답

```jsonc
{
  "generatedAt": "…Z",
  "currentSlotAt": "…Z",      // 지금 바로 앞의 예약 시각. 시간 칸의 기준
  "startedSlotAt": "…Z",      // 가장 오래된 tick의 칸. 없으면 null
  "lastCheckedAt": "…Z",      // 켜진 검사의 가장 최근 결과 시각. 없으면 null
  "lastRun": { "startedAt": "…Z", "finishedAt": "…Z", "jobCount": 10 },  // 끝난 tick 중 작업이 1개 이상인 최근 것. 없으면 null
  "services": [{
    "slug": "onque", "name": "OnQue",
    "checks": [{
      "slug": "home", "name": "첫 화면", "kind": "http", "intervalSeconds": 3600,
      "latest": { "status": "ok", "reason": "…", "latencyMs": 280, "wakeMs": null, "httpStatus": 200, "isDeployPending": false, "checkedAt": "…Z" },  // 없으면 null
      "isUnknownStreak": false,   // 최근 3번이 모두 unknown
      "points": [{ "slotAt": "…Z", "status": "ok", "latencyMs": 280, "wakeMs": null, "checkedAt": "…Z" }],  // 최근 25시간, 오래된 순
      "incident": { "severity": "down", "openedAt": "…Z", "reason": "…", "evidence": { "name": "status_code", "expected": "200", "actual": "404" } }  // 열린 것만. 없으면 null
    }]
  }]
}
```

정한 것:
- `slotAt`은 `latest_slot(tick.created_at + TOLERANCE)`. 결과 시각으로 계산하면 오래 걸린 검사가 다음 시간 칸으로 넘어간다. 같은 칸에 결과가 여러 개면 마지막 것만 남긴다
- 꺼진 검사는 뺀다. 켜진 검사가 없는 서비스도 뺀다. 순서는 id 순
- 장애의 `reason`과 `evidence`는 그 검사의 가장 최근 `degraded` 또는 `down` 결과에서 만든다
- `evidence`는 두 경우만 만들고 나머지는 null: http 검사에서 `http_status != expected_status`, json_rule에서 `observed`가 `규칙의 path=`로 시작할 때. 비교가 `eq`가 아니면 expected 앞에 `다름 `, `이상 `, `이하 `를 붙이고, 값이 없는 비교(`not_empty`)는 `비어 있지 않음`
- 화면 서버만 부르므로 `Authorization: Bearer <WEB_TOKEN>`을 확인한다. `WEB_TOKEN`이 없으면 항상 401. 이유는 설계 11절

- [ ] **Step 1: 실패하는 테스트 작성** (`make_check`, `make_job`을 쓰고 tick의 `created_at`을 직접 정한다)

```python
def test_status_needs_web_token(client): ...            # 토큰 없음, 틀림, tick 토큰 → 401 AUTH_TOKEN_INVALID
def test_status_is_401_when_web_token_is_not_set(...): ...
def test_empty_db_returns_nulls(client):
    assert data["services"] == [] and data["lastCheckedAt"] is None and data["lastRun"] is None
def test_slow_job_stays_in_its_own_slot(...):           # tick 06:10, 결과 06:20
    assert points[0]["slotAt"] == "2026-12-17T05:17:00Z"
def test_tick_a_few_seconds_early_counts_as_next_slot(...):  # tick 06:16:50
    assert points[0]["slotAt"] == "2026-12-17T06:17:00Z"
def test_last_result_in_a_slot_wins(...): assert len(points) == 1 and points[0]["status"] == "ok"
def test_results_older_than_25_hours_are_only_in_latest(...):
    assert check["points"] == [] and check["latest"]["status"] == "ok"
def test_disabled_check_is_hidden(...): assert data["services"] == []
def test_three_unknowns_in_a_row_are_flagged(...):      # 2번이면 False, 3번이면 True
def test_http_incident_has_evidence(...):
    assert incident["evidence"] == {"name": "status_code", "expected": "200", "actual": "404"}
def test_json_rule_incident_has_evidence(...):
    assert incident["evidence"] == {"name": "narrationDegraded", "expected": "false", "actual": "true"}
def test_incident_keeps_bad_reason_after_unknown(...):  # down 다음 unknown이 와도 reason은 down의 것
def test_config_never_leaks(client, ...):               # config에 "json": {"secret": "do-not-leak"}
    assert "do-not-leak" not in response.text and "config" not in response.text
```

- [ ] **Step 2: 실패 확인** `cd backend && .venv/bin/pytest -q tests/api/test_status.py` → 404로 FAIL
- [ ] **Step 3: 구현.** `latest`와 `isUnknownStreak`은 `row_number()`로 검사마다 최근 3개를 한 번에 읽는다. 토큰 확인은 `hmac.compare_digest`. `tests/conftest.py`에 `os.environ["WEB_TOKEN"] = "w" * 40`, `.env.example`에 `WEB_TOKEN`, `WEB_URL`을 설명과 함께 넣는다
- [ ] **Step 4: 통과 확인** `.venv/bin/pytest -q && .venv/bin/ruff check . && .venv/bin/ruff format --check .`
- [ ] **Step 5: 커밋** `feat: 공개 화면용 조회 API`

### Task 2: 검사가 끝나면 화면 갱신 요청

**Files:**
- Create: `backend/src/trueup/notify/web.py`
- Modify: `backend/src/trueup/config.py`, `backend/src/trueup/engine/worker.py`, `backend/src/trueup/api/app.py`
- Test: `backend/tests/notify/test_web.py`, `backend/tests/engine/test_worker.py`

**Interfaces:**
- Consumes: `Settings.web_token`
- Produces: `Settings.web_url: str | None`, `class Refresher(Protocol): def refresh(self) -> None`, `WebRefresher(web_url: str, token: str)`, `Worker(..., refresher: Refresher | None = None)`. Task 3의 `POST /api/revalidate`를 부른다

정한 것:
- `POST {web_url}/api/revalidate`(Bearer 토큰)가 성공하면 이어서 `GET {web_url}/`를 부른다. Next.js의 `revalidateTag`는 "오래됐다"는 표시만 하고 다음 방문 때 새로 만든다. 서버가 먼저 열어야 첫 방문자가 옛 화면을 보지 않는다
- 각 요청 제한 시간 10초, `trust_env=False`. 실패하면 경고 로그만 남긴다. 화면 갱신이 안 돼도 검사와 알림은 성공한 것이다
- 워커는 `finish_tick_if_done` 다음에 부른다. 먼저 부르면 마지막 실행이 빠진 화면이 만들어진다
- `web_url`과 `web_token`이 둘 다 있을 때만 만든다. 운영에서 없어도 서버는 시작한다. 화면을 배포하기 전에 이 코드가 먼저 올라가기 때문이다

- [ ] **Step 1: 실패하는 테스트 작성** (로컬 `http.server`를 띄워 요청을 기록한다)

```python
def test_refresh_posts_token_then_opens_the_page(server):
    WebRefresher(server.url, "w" * 40).refresh()
    assert server.requests == [("POST", "/api/revalidate", "Bearer " + "w" * 40), ("GET", "/", None)]
def test_rejected_refresh_does_not_open_the_page(server): ...   # 401이면 GET 없음, 예외 없음
def test_unreachable_web_is_only_logged(caplog): ...            # 닫힌 포트. 예외 없음, 로그에 토큰 없음
def test_worker_refreshes_after_the_tick_is_finished(sessions): ...  # refresh() 안에서 DB를 읽으면 finished_at이 있음
def test_worker_survives_a_broken_refresher(sessions): ...      # refresh가 예외를 던져도 다음 start()가 작업을 처리함
```

- [ ] **Step 2: 실패 확인** `.venv/bin/pytest -q tests/notify/test_web.py tests/engine/test_worker.py`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** 전체 pytest와 ruff
- [ ] **Step 5: 커밋** `feat: 검사가 끝나면 화면 갱신 요청`

### Task 3: Next.js 뼈대와 미리 만든 페이지

이 계획에서 가장 불확실한 부분이라 화면을 꾸미기 전에 먼저 확인한다.

**Files:**
- Create: `web/package.json`, `web/package-lock.json`, `web/tsconfig.json`, `web/eslint.config.mjs`, `web/vitest.config.ts`, `web/next.config.ts`, `web/.env.example`, `web/src/app/{layout,page}.tsx`, `web/src/app/api/revalidate/route.ts`, `web/src/lib/{types,fetchStatus}.ts`
- Modify: `.gitignore` (`.next/`, `next-env.d.ts`, `*.tsbuildinfo`)
- Test: `web/tests/fixtures.ts`, `web/tests/cache.integration.test.ts`

**Interfaces:**
- Produces: Task 1 응답과 같은 모양의 타입 `StatusData`, `Service`, `Check`, `Point`, `CheckIncident`, `Evidence`, `Status`. `STATUS_TAG = "status"`, `fetchStatus(): Promise<StatusData>`. `fixtures.ts`의 `makeStatus(overrides?: Partial<StatusData>): StatusData`, `makeCheck(overrides?: Partial<Check>): Check`
- 환경변수: `TRUEUP_API_URL`, `WEB_TOKEN`

정한 것:
- `fetch(`${TRUEUP_API_URL}/api/v1/status`, { headers, next: { tags: [STATUS_TAG], revalidate: 3600 } })`. 응답이 200이 아니거나 `success`가 true가 아니면 예외를 던진다. 그래야 Next.js가 마지막으로 성공한 화면을 계속 쓴다
- `revalidate: 3600`은 갱신 요청이 실패했을 때를 위한 예비다
- `POST /api/revalidate`는 `crypto.timingSafeEqual`로 토큰을 비교하고(길이가 다르면 먼저 거절), 맞으면 `revalidateTag(STATUS_TAG, "max")`. 두 번째 인자가 없으면 다음 방문자가 새 화면이 만들어질 때까지 기다린다. `WEB_TOKEN`이 없거나 틀리면 401 봉투
- `staticPageGenerationTimeout: 180`. 빌드할 때 Render가 자고 있으면 깨는 데 1분쯤 걸린다
- 페이지에서 `searchParams`를 쓰지 않는다. 쓰면 미리 만든 페이지가 아니라 요청마다 만드는 페이지가 된다
- 보안 헤더: `Content-Security-Policy`(`default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'self'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`. 미리 만든 페이지라 요청마다 바뀌는 nonce를 넣을 수 없어서 `'unsafe-inline'`을 쓴다. 개발 모드에서만 `'unsafe-eval'`을 더한다

- [ ] **Step 1: 뼈대 만들기.** `next@16.5`, `react@19.3`, `react-dom@19.3`, `pretendard`, 개발용 `typescript`, `eslint`, `eslint-config-next`, `vitest@5.1`, `@types/*`. 스크립트: `dev`, `build`, `start`, `lint`, `typecheck`(`tsc --noEmit`), `test`, `test:integration`. 첫 `page.tsx`는 `lastCheckedAt`만 글자로 보여준다
- [ ] **Step 2: 통합 테스트 작성.** 가짜 API 서버를 띄우고 실제로 `next build`, `next start`를 돌린다

```ts
test("API가 꺼져 있어도 페이지가 바로 열린다", …)          // 가짜 API를 끈 뒤 GET / → 200, 1초 안, 옛 값
test("토큰이 없거나 틀리면 갱신할 수 없다", …)              // 401, 가짜 API 호출 수 그대로
test("갱신 요청 뒤 한 번 열면 그다음 방문자는 새 값을 본다", …)  // 값 변경 → POST → GET → 10초 안에 GET이 새 값
test("새로 만들다 실패하면 마지막 화면이 남는다", …)        // 가짜 API가 500 → POST → GET 여러 번 → 계속 200과 옛 값
test("다시 살아나면 새 값으로 돌아온다", …)                 // 실패 뒤 200 → 40초 안에 새 값
test("페이지와 자바스크립트에 토큰이 없다", …)              // HTML과 .next/static에 WEB_TOKEN 값 없음
```

- [ ] **Step 3: 실패 확인** `cd web && npm run test:integration`
- [ ] **Step 4: 구현하고 통과 확인.** 네 번째나 다섯 번째 테스트가 문서와 다르게 움직이면 화면 작업으로 넘어가지 말고 원인부터 찾는다
- [ ] **Step 5: 커밋** `feat: 미리 만든 공개 페이지와 갱신 주소`

### Task 4: 시간 계산과 요약

**Files:**
- Create: `web/src/lib/timeline.ts`, `web/src/lib/summary.ts`, `web/src/lib/format.ts`
- Test: `web/tests/timeline.test.ts`, `web/tests/summary.test.ts`, `web/tests/format.test.ts`

**Interfaces:**
- Consumes: Task 3의 타입과 fixture
- Produces (모두 순수 함수. 현재 시각은 항상 `now: Date`로 받는다):

```ts
type CellState = Status | "missed" | "noResult" | "notDue" | "beforeStart"
interface Cell { slotAt: string; state: CellState; point: Point | null }
interface RunStats { done: number; expected: number; missedSlots: string[] }
interface Tile { key: string; label: string; value: string; unit: string; note: string; tone: "normal" | "down" | "degraded" | "stale" }
interface LogEvent { at: string; text: string; tone: "ok" | "degraded" | "down" | "neutral" }

isStopped(lastCheckedAt: string | null, now: Date): boolean
buildSlots(data: StatusData, now: Date): string[]            // 24칸, 오래된 순
buildCells(check: Check, slots: string[], data: StatusData, stats: RunStats): Cell[]
runStats(data: StatusData, slots: string[]): RunStats
filterSite(data: StatusData, site: string | null): StatusData // 없는 slug면 전체
buildTiles(view: StatusData, stats: RunStats, now: Date): Tile[]
buildLog(view: StatusData, stats: RunStats, now: Date): LogEvent[]  // 최신순 최대 8개
latencyScale(values: number[]): { max: number; ticks: number[] }    // 눈금 5개
formatKst(iso: string, now: Date): string   // 오늘 "21:28", 어제 "어제 21:28", 그 전 "12.15 21:28"
formatElapsed(from: string, now: Date): string  // "5시간 12분"
formatMs(ms: number | null): string         // "280ms", 10초부터 "51초", null은 "없음"
checkValue(check: Check): string            // deploy_lag는 최신/다름/모름, 깨는 시간이 있으면 그 값, 아니면 응답 시간, 없으면 상태 코드
```

정한 것:
- 시간 칸의 기준은 API가 준 `currentSlotAt`이다. 예약 시각 17분을 화면 코드에 또 적지 않는다. 여기서 1시간씩 앞뒤로 만든다
- 마지막 칸은 예약 시각에서 60분이 지났거나 결과가 이미 있는 칸이다. 이번 시간 검사가 아직 안 왔으면 그 칸은 만들지 않는다
- 어떤 검사든 결과가 하나라도 있는 칸은 "실행됨"이다. 실행되지 않은 칸은 1시간 주기 검사에서만 `missed`, 실행됐는데 이 검사 결과만 없으면 `noResult`(화면에는 "결과 없음"), 주기가 더 길면 `notDue`
- `startedSlotAt`보다 앞은 `beforeStart`이고 `expected`에서 뺀다
- `lastCheckedAt`이 null이면 멈춘 것으로 본다
- 타일은 순서대로 고장, 주의, 접속됨(`home` 검사의 상태 코드가 200), 제대로 됨(모든 검사의 최신 결과가 ok), 24시간 검사 실행, 마지막 실행. 멈췄으면 앞 4개는 `stale`에 "21:28 기준. 지금은 모름", 마지막은 "마지막 검사 / 5시간 12분 전"
- 24시간 검사 실행은 사이트를 골라도 전체 기준이다. 그래서 `stats`는 거르기 전 데이터로 만든다

- [ ] **Step 1: 실패하는 테스트 작성**

```ts
// timeline
expect(isStopped("2026-12-17T10:00:00Z", at("13:00:00"))).toBe(false)  // 정확히 3시간
expect(isStopped("2026-12-17T10:00:00Z", at("13:00:01"))).toBe(true)
expect(isStopped(null, now)).toBe(true)
test("켠 지 3시간이면 3/3이고 빠짐이 없다")        // expected 3, 앞 21칸은 beforeStart
test("예약이 50분 늦어도 아직 빠짐이 아니다")      // now = 예약 시각 + 50분 → missedSlots 비어 있음
test("61분이 지나면 빠짐이다")                    // missedSlots 1개
test("5시간 멈추면 마지막 칸들이 빠짐이다")        // done 18, expected 24 (그 전 1칸 빠짐 포함)
test("6시간 주기 검사는 사이 칸이 notDue다")
test("실행은 됐는데 한 검사 결과만 없으면 notDue다")
// summary
test("unknown은 접속됨에는 들어갈 수 있어도 제대로 됨에는 안 들어간다")
test("멈추면 앞 타일 4개가 stale이다")
test("사이트를 고르면 타일과 기록이 그 사이트 것만 남고 실행 횟수는 전체다")
test("없는 사이트 이름이면 전체를 보여준다")
test("상태가 바뀐 때만 기록에 남는다")             // ok ok degraded ok → 2건, "정상 → 주의", "주의 → 정상"
test("연속으로 빠진 검사는 한 줄로 묶는다")        // "예약 실행이 5번 연속 빠짐"
expect(latencyScale([]).max).toBe(1000)
expect(latencyScale([1040]).max).toBe(1200)
// format: 한국 시간 자정 앞뒤로 "어제"가 맞는지, 10초 경계
```

- [ ] **Step 2: 실패 확인** `npm test`
- [ ] **Step 3: 구현.** `latencyScale`은 최댓값 이상인 첫 값을 400, 600, 800, 1000, 1200, 1600, 2000, 3000, 4000, 6000, 8000, 10000, 20000, 30000에서 고르고 4등분한다
- [ ] **Step 4: 통과 확인** `npm test && npm run typecheck && npm run lint`
- [ ] **Step 5: 커밋** `feat: 멈춤, 빠진 검사, 요약 계산`

### Task 5: 상태 화면

**Files:**
- Create: `web/src/components/*.tsx`와 같은 이름의 `.module.css`, `web/src/app/globals.css`
- Modify: `web/src/app/layout.tsx`, `web/src/app/page.tsx`
- Test: `web/tests/dashboard.test.tsx` (`react-dom/server`의 `renderToStaticMarkup`)

**Interfaces:**
- Consumes: Task 4 함수 전부
- Produces: `SiteHeader({ current: "status" | "lab" })`, `Dashboard({ data }: { data: StatusData })`(브라우저 상태 담당), `DashboardView({ data, now, site, onSiteChange })`(그리기만)

정한 것:
- 모양은 `docs/mockups/status.png`와 `stopped.png`를 따른다
- 색(`globals.css` 변수): 배경 `#111217`, 패널 `#181b1f`, 선 `#2b2f36`, 글자 `#d9dbe0`, 흐린 글자 `#9a9fa9`, 정상 글자 `#73bf69`, 정상 막대 `#2f6f41`, 주의 `#ff9830`, 고장 `#ff6473`, 확인 불가 `#8a8f99`, 선택 표시 `#ff9830`, 포커스 `#6e9fff`
- 선 색은 사이트에 고정한다: tripmate `#c98500`, zoner `#9085e9`, onque `#199e70`, profile `#3987e5`, truthlens `#d55181`. 색약 구분 검사를 통과한 묶음이다. 목록에 없는 사이트는 `#9a9fa9`
- 글자: Pretendard는 `pretendard` 패키지의 dynamic-subset CSS, 숫자 코드와 시각은 `next/font/google`의 Roboto Mono. 본문 14px, 패널 제목 14px 600, 타일 숫자 34px, 모서리 3px, 패널 간격 8px
- `Dashboard`의 첫 `now`는 `data.generatedAt`이다. 화면이 열리면 현재 시각으로 바꾸고 1분마다 다시 계산한다. 서버와 브라우저의 첫 그림이 같아야 React 오류가 안 난다
- 사이트 선택은 화면이 열린 뒤 `window.location.search`에서 읽고 `history.replaceState`로 쓴다
- 그래프는 정상이나 주의인 결과만 그린다. 빠진 칸에서 선을 끊고, 앞뒤가 빈 값은 점으로 찍는다. 마우스와 왼쪽/오른쪽 화살표 키로 칸을 옮기며 값을 본다
- 깨는 시간 패널은 최근 24시간에 `wakeMs`가 있는 검사가 있을 때만 나온다
- 멈추면 배너에 `role="alert"`, 검사 목록의 상태는 모두 "알 수 없음", 지금 값은 "모름", 장애 패널 제목은 "마지막으로 본 장애"
- 390px에서 페이지 전체는 옆으로 밀리지 않고, 검사 상태와 검사 목록만 자기 칸 안에서 옆으로 밀린다
- 상태는 색만으로 구분하지 않고 글자를 같이 쓴다. `prefers-reduced-motion`이면 움직임을 끈다

- [ ] **Step 1: 실패하는 테스트 작성**

```tsx
test("고장은 확인한 값, 기준, 실제를 보여준다")        // status_code, 200, 404
test("evidence가 없으면 이유 문장을 보여준다")
test("한 번만 나쁘면 아직 장애가 아니라고 알려준다")   // "열린 장애 없음. 다음 검사에서도 나쁘면 열림"
test("모두 정상이면 열린 장애 없음만 보여준다")
test("멈추면 정상이라는 글자가 검사 목록에 없다")      // "검사가 멈춘 것 같음"과 "알 수 없음"이 있음
test("3번 연속 확인 불가면 따로 표시한다")             // "확인 불가 3번 연속"
test("결과가 없는 검사는 아직 검사 안 함이다")
test("결과가 하나뿐이면 점으로 보인다")                // <circle> 1개
test("서버가 보낸 이유에 든 HTML은 글자로만 나온다")   // "<img" 대신 "&lt;img"
```

- [ ] **Step 2: 실패 확인** `npm test`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 눈으로 확인.** 가짜 API로 평소, 멈춤, 켠 지 3시간, 모두 정상 네 가지를 띄우고 320, 390, 768, 1440px로 찍어 시안과 비교한다. 거르기, 새로고침 뒤 `?site=` 유지, 화살표 키, 콘솔 오류 없음을 브라우저에서 확인한다
- [ ] **Step 5: 통과 확인** `npm test && npm run typecheck && npm run lint && npm run test:integration`
- [ ] **Step 6: 커밋** `feat: 상태 화면`

### Task 6: 고장 실험 화면 (준비 중)

**Files:**
- Create: `web/src/app/lab/page.tsx`, `web/src/app/lab/lab.module.css`, `web/src/app/not-found.tsx`
- Test: `web/tests/lab.test.tsx`

정한 것: `docs/mockups/lab.png`에서 숫자 타일, 막대, "놓친 것"을 뺀다. 위쪽 알림은 "아직 실험 전 / 실험이 끝나면 두 방식이 잡은 횟수가 여기에 나온다". 표는 번호, 일부러 낼 고장, 실험 전 예상 세 칸이고 내용은 설계 12절 F1~F10 그대로다. 오른쪽은 실험 방법 4줄이다. 없는 주소는 같은 머리글과 "없는 화면"을 보여준다.

- [ ] **Step 1: 실패하는 테스트 작성**

```tsx
test("고장 10개와 예상을 보여준다")          // tbody 행 10개
test("아직 재지 않은 숫자를 보여주지 않는다") // /\d+\s*\/\s*(10|30|100)/ 과 일치하는 글자 없음
```

- [ ] **Step 2: 구현하고 통과 확인** `npm test && npm run build` → `/`와 `/lab`이 미리 만든 페이지로 표시됨
- [ ] **Step 3: 커밋** `feat: 고장 실험 화면 자리`

### Task 7: CI와 배포

**Files:**
- Modify: `.github/workflows/ci.yml`, `render.yaml`, `README.md`, `docs/ADR.md`

- [ ] **Step 1: CI에 `web` 작업 추가.** Node 22, `npm ci`, `lint`, `typecheck`, `test`, `test:integration`. 제한 시간 15분
- [ ] **Step 2: 문서.** `render.yaml`에 `WEB_URL`, `WEB_TOKEN`(`sync: false`). README의 "배포는 다음 순서" 문구를 지금 상태로 고치고 화면 실행 방법을 넣는다. ADR에 두 가지를 쓴다: 화면을 미리 만들고 서버가 한 번 열어 두는 이유, 조회 API에 토큰을 건 이유
- [ ] **Step 3: 전체 검증 후 새 검토자에게 브랜치 전체 검토를 맡기고, 나온 문제를 고친다**
- [ ] **Step 4: 사용자 확인 후 push와 PR.** CI가 통과하면 다시 확인받고 합친다
- [ ] **Step 5: 사용자가 할 일 안내.** 비밀값은 대화에 붙여넣지 않는다
  1. `openssl rand -hex 32`로 화면 토큰을 만든다
  2. Render에 `WEB_TOKEN`을 넣고 다시 배포한다. Vercel이 빌드할 때 조회 API가 먼저 있어야 한다
  3. Vercel에서 저장소를 가져오고 Root Directory를 `web`으로, 환경변수 `TRUEUP_API_URL`과 `WEB_TOKEN`을 넣는다
  4. 나온 화면 주소를 Render의 `WEB_URL`에 넣는다
- [ ] **Step 6: 운영 확인.** 로컬에서 확인한 것과 Vercel에서 확인한 것을 나눠 적는다
  - tick을 한 번 돌린 뒤 첫 방문에 새 검사 시각이 보인다
  - 15분 넘게 기다려 Render가 잠든 뒤 화면을 열어 걸린 시간을 잰다. 화면을 여는 것으로 Render가 깨지 않았는지 로그로 본다
  - 휴대폰 폭, `?site=` 주소 공유, 토큰 없는 `/api/v1/status`와 `/api/revalidate`가 401인지 본다
