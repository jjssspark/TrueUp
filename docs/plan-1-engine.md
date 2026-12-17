# TrueUp 1: 검사 엔진과 배포 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 1시간마다 깨어나 포트폴리오 사이트를 검사하고, 결과를 저장하고, 장애를 디스코드로 알리는 서버를 0원으로 운영한다.

**Architecture:** GitHub Actions가 `POST /api/v1/ticks`로 서버를 깨운다. 서버는 시간이 된 검사를 Postgres 작업 큐에 넣고, 같은 프로세스의 워커 스레드가 실행한다. 판정 로직(`domain/`)은 DB와 네트워크를 모르는 순수 함수다.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2(동기), Alembic, psycopg 3, httpx, pydantic-settings, pytest, Docker Compose(Postgres), Render, Neon, GitHub Actions

**Spec:** `/Users/tina/Project/TruthLens/docs/superpowers/specs/2026-12-17-trueup-design.md` (Task 1에서 새 저장소 `docs/`로 복사)

**범위:** 설계 14절의 1, 2단계. 이후 계획: 2 공개 화면과 관리자(화면 갱신 요청, 관리자 로그인, 조회 API 포함), 3 고장 실험(same_answer, 파일 첨부, 두 단계 요청 포함), 4 산출물. 이 계획에서 검사 등록은 seed 파일로 한다.

## Global Constraints

- 새 저장소 위치: `/Users/tina/Project/TrueUp`. TruthLens 등 다른 저장소는 수정하지 않는다
- 운영비 0원. Redis, Celery, 유료 플랜을 쓰지 않는다
- 상태값은 `ok`, `degraded`, `down`, `unknown` 네 개. `unknown`을 정상으로 치지 않는다
- 작업 하나는 240초 안에 끝난다. 점유 시간은 300초다
- 동시에 최대 3개, 같은 서비스의 검사는 하나씩 실행한다
- 응답은 2MB까지만 읽고, 확인한 값은 200자까지만 저장한다. 본문 전체는 저장하지 않는다
- 요청 User-Agent는 `TrueUp-Monitor`. 이메일 등 개인정보를 넣지 않는다
- 비밀값은 환경변수에만 둔다. 로그, 응답, 커밋에 남기지 않는다
- 응답은 `{"success", "data", "error"}` 봉투, 로그는 traceId가 있는 JSON 한 줄
- 시각은 모두 UTC `TIMESTAMPTZ`
- 테스트는 실제 사이트와 GitHub, 디스코드를 부르지 않는다. 커버리지 80% 이상
- 외부 계정 만들기, 저장소 공개, push, 배포는 그때마다 사용자에게 확인한다

## Review Focus

1. 예약이 몇 초 일찍 도착함: 1시간 검사가 통째로 한 번 건너뛰면 안 된다 (Task 2)
2. 200이지만 JSON이 아니거나 값이 없음: 예외로 죽지 않고 고장으로 기록한다 (Task 5)
3. 워커가 점유를 잃은 뒤 늦게 끝남: 늦은 결과가 새 결과와 겹쳐 저장되면 안 된다 (Task 4)
4. 응답이 조금씩 끝없이 옴: 읽기 제한이 매번 초기화되어 240초를 넘기면 안 된다 (Task 3)
5. 검사 설정 하나가 잘못됨: 그 검사만 `unknown`이 되고 나머지 검사는 계속 된다 (Task 6)

## File Structure

```text
TrueUp/
├── docker-compose.yml            개발용 Postgres (5433 포트)
├── render.yaml
├── .env.example
├── .github/workflows/            ci.yml, tick.yml
├── docs/                         설계안, 계획
├── scripts/run_tick.sh           깨우고 끝날 때까지 기다림
└── backend/
    ├── pyproject.toml, alembic.ini, migrations/
    ├── seed/services.json        1차 검사 대상
    ├── src/trueup/
    │   ├── config.py, db.py, models.py, logging.py
    │   ├── domain/               status.py, rules.py, schedule.py, incidents.py
    │   ├── probes/               safe_http.py, http_probe.py, json_rule.py, deploy_lag.py, registry.py
    │   ├── engine/               queue.py, recorder.py, worker.py
    │   ├── notify/discord.py
    │   ├── api/                  app.py, ticks.py
    │   └── seed.py
    └── tests/                    위 구조와 같은 이름
```

---

### Task 1: 저장소, 설정, 데이터 모델

**Files:**
- Create: `docker-compose.yml`, `.env.example`, `.gitignore`, `.github/workflows/ci.yml`, `backend/pyproject.toml`, `backend/alembic.ini`, `backend/migrations/`, `backend/src/trueup/{config,db,models}.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_config.py`, `backend/tests/test_models.py`

**Interfaces:**
- Produces: `Settings(environment, database_url, tick_token, discord_webhook_url: str | None, github_token: str | None, allow_private_targets: bool = False)`, `get_settings()`, `session_factory() -> sessionmaker[Session]`, 모델 `Service, Check, Tick, Job, CheckResult, Incident, Notification`, pytest fixture `db`(테스트마다 빈 테이블)

모델 컬럼 (모두 `id`, `created_at`, `updated_at` 포함):

| 모델 | 컬럼 |
|---|---|
| Service | slug(유일), name, url, repo(null 가능) |
| Check | service_id, slug, name, kind, config JSONB, interval_seconds, next_run_at, is_enabled. (service_id, slug) 유일 |
| Tick | finished_at(null 가능), job_count |
| Job | tick_id, check_id, scheduled_for, status(`pending/running/done`), attempt 기본 0, lease_until. (check_id, scheduled_for) 유일 |
| CheckResult | job_id(유일), check_id, status, reason, latency_ms, wake_ms, http_status, observed |
| Incident | check_id, severity, opened_at, closed_at. `closed_at IS NULL`인 행은 check_id당 1개(부분 유일 인덱스) |
| Notification | incident_id, kind(`opened/worsened/closed`), sent_at, failure_count |

- [ ] **Step 1:** `git init -b main`으로 저장소를 만들고 설계안과 이 계획을 `docs/`로 복사한다. Context7로 FastAPI, SQLAlchemy 2, Alembic의 현재 버전을 확인해 `pyproject.toml`에 고정한다
- [ ] **Step 2: 실패하는 테스트 작성**

```python
def test_production_refuses_private_targets():
    with pytest.raises(ValidationError):
        Settings(environment="production", allow_private_targets=True, **REQUIRED)

def test_tick_token_must_be_at_least_32_chars():
    with pytest.raises(ValidationError):
        Settings(**{**REQUIRED, "tick_token": "short"})

def test_same_check_and_time_is_unique(db): ...      # 같은 (check_id, scheduled_for) Job 2개 → IntegrityError
def test_only_one_open_incident_per_check(db): ...   # 열린 Incident 2개 → IntegrityError, 하나를 닫으면 추가 가능
```

- [ ] **Step 3:** `docker compose up -d && cd backend && pytest`로 실패를 확인한다
- [ ] **Step 4:** 설정, 모델, 첫 마이그레이션(down 포함)을 만든다. 상태와 종류는 `TEXT` + `CHECK` 제약으로 둔다. `conftest.py`는 `alembic upgrade head`로 테이블을 만든다
- [ ] **Step 5:** `pytest`와 `alembic downgrade base && alembic upgrade head`가 통과하는지 확인한다
- [ ] **Step 6:** `ci.yml`에 Postgres 서비스, ruff, `pytest --cov=trueup --cov-fail-under=80`을 넣는다
- [ ] **Step 7:** 커밋 `feat: 프로젝트 뼈대와 데이터 모델`

### Task 2: 판정 로직 (순수 함수)

**Files:**
- Create: `backend/src/trueup/domain/{status,rules,schedule,incidents}.py`
- Test: `backend/tests/domain/test_{rules,schedule,incidents}.py`

**Interfaces:**
- Produces:
  - `class Status(StrEnum)`: `OK, DEGRADED, DOWN, UNKNOWN`
  - `@dataclass(frozen=True) Outcome(status, reason: str, latency_ms: int | None = None, wake_ms: int | None = None, http_status: int | None = None, observed: str | None = None)`
  - `Rule(path: str, op: Literal["eq","ne","exists","not_empty","gte","lte"], value: Any = None, on_fail: Literal["degraded","down"])`
  - `evaluate_rules(payload: Any, rules: Sequence[Rule]) -> Outcome` (가장 나쁜 결과를 돌려줌)
  - `is_due(next_run_at, now) -> bool`, `advance(next_run_at, interval_seconds, now) -> datetime`
  - `decide(open_severity: Status | None, recent: Sequence[Status], threshold: int) -> IncidentAction | None`, `IncidentAction(kind: "opened"|"worsened"|"closed", severity: Status)`, `threshold_for(interval_seconds) -> int`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# rules: path는 "data.items.0.name" 형식
def test_matching_value_is_ok(): evaluate({"narrationDegraded": False}, eq False) → OK
def test_violation_uses_on_fail_status(): True, on_fail="degraded" → DEGRADED, reason에 경로와 실제 값 포함
def test_missing_path_is_down(): 값이 없으면 on_fail과 무관하게 DOWN
def test_false_and_one_are_not_equal(): eq True에 1이 오면 위반
def test_gte_on_text_is_violation_not_exception()
def test_observed_is_cut_to_200_chars()

# schedule: 허용 오차 5분
def test_tick_arriving_20_seconds_early_is_still_due(): is_due(10:17:00, 10:16:40) is True
def test_advance_skips_missed_slots_once(): advance(10:17, 3600, now=13:40) == 14:17
def test_early_run_moves_to_next_hour(): advance(10:17:00, 3600, now=10:16:40) == 11:17:00

# incidents: recent는 최신이 앞
def test_one_bad_result_does_not_open(): decide(None, [DOWN, OK], 2) is None
def test_two_bad_results_open(): decide(None, [DOWN, DEGRADED], 2) == opened/DOWN
def test_unknown_neither_counts_nor_resets(): decide(None, [DOWN, UNKNOWN, DOWN], 2) == opened/DOWN
def test_latest_unknown_changes_nothing(): decide(DOWN, [UNKNOWN, OK], 2) is None
def test_worsened_once(): decide(DEGRADED, [DOWN], 2) == worsened/DOWN; decide(DOWN, [DOWN], 2) is None
def test_improving_to_degraded_is_silent(): decide(DOWN, [DEGRADED], 2) is None
def test_single_ok_closes(): decide(DOWN, [OK], 2).kind == "closed"
def test_daily_check_opens_on_first_failure(): threshold_for(86400) == 1; threshold_for(21600) == 2
```

- [ ] **Step 2:** `pytest tests/domain`이 실패하는지 확인한다
- [ ] **Step 3:** 위 함수를 구현한다. `domain/`은 sqlalchemy, httpx, fastapi를 import하지 않는다. `is_due`는 `next_run_at <= now + 5분`, `advance`는 `now + 5분`보다 뒤인 첫 시각이다
- [ ] **Step 4:** `pytest tests/domain`이 통과하는지 확인한다
- [ ] **Step 5:** 커밋 `feat: 규칙 판정, 다음 실행 시각, 장애 판단`

### Task 3: 안전한 HTTP 요청

**Files:**
- Create: `backend/src/trueup/probes/safe_http.py`
- Test: `backend/tests/probes/test_safe_http.py` (로컬 테스트 서버 사용)

**Interfaces:**
- Produces: `SafeHttpClient(allow_private: bool)`의 `request(method, url, *, timeout: float, json=None, form=None, headers=None) -> HttpReply`, `HttpReply(status_code: int, body: bytes, elapsed_ms: int, headers)`, 예외 `BlockedTarget`, `TargetTimeout`, `TargetUnreachable`, `ReplyTooLarge` (모두 `ProbeError`의 하위)

- [ ] **Step 1: 실패하는 테스트 작성**

```python
@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://10.0.0.1/", "http://169.254.169.254/", "http://[::1]/", "http://[::ffff:127.0.0.1]/"])
def test_private_ip_is_blocked(url): ...            # BlockedTarget
def test_non_http_scheme_is_blocked(): ...          # file:///etc/passwd → BlockedTarget
def test_hostname_resolving_to_private_is_blocked(): ...
def test_redirect_to_private_is_blocked(): ...
def test_more_than_5_redirects_fails(): ...
def test_body_over_2mb_stops_reading(): ...         # ReplyTooLarge
def test_slow_drip_is_cut_by_total_deadline(): ...  # 0.2초마다 1바이트, timeout=1 → 2초 안에 TargetTimeout
def test_user_agent_is_trueup_monitor(): ...
```

- [ ] **Step 2:** 실패를 확인한다
- [ ] **Step 3:** 구현한다. 검사한 IP와 실제 연결 IP가 달라지지 않도록, 이름을 한 번만 풀어 전부 공인 IP인지 확인하고 그 IP로 연결한다(httpcore NetworkBackend 교체, TLS 이름 확인은 원래 호스트로 유지). 리다이렉트는 직접 따라가며 매번 다시 검사한다. `timeout`은 전체 시간 제한이라 본문을 나눠 읽을 때마다 남은 시간을 확인한다. `trust_env=False`로 둔다
- [ ] **Step 4:** 통과를 확인한다
- [ ] **Step 5:** 커밋 `feat: 내부 주소를 막는 HTTP 클라이언트`

### Task 4: 작업 큐

**Files:**
- Create: `backend/src/trueup/engine/queue.py`
- Test: `backend/tests/engine/test_queue.py` (실제 Postgres, 스레드 사용)

**Interfaces:**
- Consumes: Task 1 모델, Task 2 `is_due`, `advance`
- Produces: `start_tick(session, now) -> Tick`, `claim_job(session, now) -> ClaimedJob | None`, `ClaimedJob(job_id, check_id, attempt)`, `finish_job(session, claimed, now) -> bool`, `finish_tick_if_done(session, now) -> bool`

규칙:
- `start_tick`은 끝나지 않은 옛 작업의 `tick_id`를 새 tick으로 옮기고, 작업이 없으면 바로 끝난 tick으로 만든다
- `claim_job`은 `pg_advisory_xact_lock`을 잡은 다음 문장에서 `FOR UPDATE SKIP LOCKED`로 하나를 고른다. 고를 수 있는 것은 `pending`이거나 점유가 끝난 `running`이며, 같은 서비스에 점유 중인 작업이 있으면 제외한다. 꺼낼 때 `attempt += 1`, `lease_until = now + 300초`
- `finish_job`은 `attempt`가 그대로일 때만 `done`으로 바꾸고 True를 준다

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_two_simultaneous_ticks_create_one_job(): ...   # 스레드 2개, Job 1개
def test_missed_hours_create_one_job(): ...
def test_disabled_check_is_not_queued(): ...
def test_two_workers_never_claim_same_job(): ...        # 작업 20개, 스레드 4개, 중복 0
def test_same_service_runs_one_at_a_time(): ...
def test_expired_lease_is_claimed_again(): ...          # attempt == 2
def test_late_worker_cannot_finish_lost_job(): ...      # 옛 attempt로 finish_job → False
def test_new_tick_adopts_unfinished_jobs(): ...
def test_tick_without_due_checks_is_already_finished(): ...
```

- [ ] **Step 2:** 실패를 확인한다
- [ ] **Step 3:** 구현한다
- [ ] **Step 4:** `pytest tests/engine/test_queue.py`를 5번 연속 돌려 모두 통과하는지 확인한다
- [ ] **Step 5:** 커밋 `feat: Postgres 작업 큐`

### Task 5: 검사 세 종류

**Files:**
- Create: `backend/src/trueup/probes/{http_probe,json_rule,deploy_lag,registry}.py`
- Test: `backend/tests/probes/test_{http_probe,json_rule,deploy_lag}.py` (가짜 클라이언트 사용)

**Interfaces:**
- Consumes: `SafeHttpClient`, `Outcome`, `evaluate_rules`
- Produces: `run_probe(kind: str, config: dict, deps: ProbeDeps) -> Outcome`, `ProbeDeps(http, sleep, now, github_token)`, pydantic 설정 모델:
  - `HttpConfig(url, expected_status=200, must_contain: str | None, slow_ms=10000)`
  - `JsonRuleConfig(url, method="POST", json: dict | None, form: dict | None, rules, slow_ms=10000, timeout=60)`
  - `DeployLagConfig(repo, environment, branch="main", grace_seconds=3600)`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# http_probe
def test_cold_start_is_measured_again(): ...     # 첫 요청 51초, 두 번째 0.3초 → OK, wake_ms=51000, latency_ms=300
def test_still_slow_after_wake_is_degraded(): ...
def test_5xx_retries_once_after_10_seconds(): ...  # 503 뒤 200 → OK, sleep(10) 1번
def test_404_is_down_without_retry(): ...
def test_missing_text_is_down(): ...
def test_worst_case_stays_under_240_seconds(): ... # 시간 제한과 대기의 합
# json_rule
def test_degraded_flag_is_degraded(): ...        # narrationDegraded=true
def test_429_is_unknown(): ...
def test_500_is_down_without_retry(): ...        # 요청 1번
def test_200_with_html_body_is_down(): ...
# deploy_lag
def test_same_commit_is_ok(): ...
def test_old_head_not_deployed_is_degraded(): ...
def test_head_newer_than_one_hour_is_ok(): ...
def test_failed_deployment_is_not_counted(): ... # 최신 배포 실패, 그 전 성공 커밋이 옛것 → DEGRADED
def test_no_deployment_is_unknown(): ...
def test_github_403_or_429_is_unknown(): ...
```

- [ ] **Step 2:** 실패를 확인한다
- [ ] **Step 3:** 구현한다. http 시간 제한은 첫 요청 90초, 다시 잴 때와 재시도는 30초다. `BlockedTarget`은 `unknown`, 나머지 `ProbeError`는 `down`이다. deploy_lag는 `environment`로 거른 최근 배포 10개에서 상태 기록에 `success`가 있는 첫 배포를 찾고, GitHub 요청 제한은 10초다. `github_token`은 있을 때만 붙인다
- [ ] **Step 4:** 통과를 확인한다
- [ ] **Step 5:** 커밋 `feat: http, json_rule, deploy_lag 검사`

### Task 6: 결과 저장, 장애, 알림, 워커

**Files:**
- Create: `backend/src/trueup/engine/{recorder,worker}.py`, `backend/src/trueup/notify/discord.py`
- Test: `backend/tests/engine/test_{recorder,worker}.py`, `backend/tests/notify/test_discord.py`

**Interfaces:**
- Consumes: Task 2 `decide`, `threshold_for`; Task 4 전부; Task 5 `run_probe`
- Produces: `record(session, claimed, outcome, now) -> bool`, `send_pending(session, sender, now) -> int`, `DiscordSender(webhook_url).send(message: str) -> None`, `Worker(session_factory, deps, sender, concurrency=3).start() -> None`(이미 돌고 있으면 아무것도 안 함), `Worker.join(timeout) -> bool`

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_result_incident_and_notification_are_saved_together(): ...
def test_lost_lease_saves_nothing(): ...               # record → False, CheckResult 0개
def test_third_claim_attempt_failure_becomes_unknown(): ... # attempt > 3이면 검사하지 않고 UNKNOWN 저장
def test_bad_config_is_unknown_and_others_continue(): ...
def test_probe_exception_is_unknown_not_crash(): ...
def test_at_most_3_probes_run_together(): ...
def test_start_twice_runs_once(): ...
def test_worker_stops_and_finishes_tick_when_queue_is_empty(): ...
def test_failed_discord_send_is_retried_next_time(): ... # failure_count 1, sent_at null → 다음 호출에서 전송
def test_message_has_service_check_reason_but_no_config(): ...
def test_webhook_url_never_appears_in_logs(): ...
def test_results_older_than_90_days_are_deleted_but_incidents_stay(): ...
```

- [ ] **Step 2:** 실패를 확인한다
- [ ] **Step 3:** 구현한다. `record`는 `finish_job`이 True일 때만 결과, 장애, 알림 행을 한 트랜잭션으로 저장한다. 검사를 실행하는 동안 DB 연결을 잡고 있지 않는다. 워커는 큐가 비면 알림 전송, 90일 지난 결과 삭제, tick 종료 순서로 처리하고 멈춘다. 멈추는 순간 새 tick이 들어와도 작업이 남지 않게 시작과 종료 판단을 같은 잠금 안에서 한다. 디스코드 주소가 없으면 전송을 건너뛰고 WARN을 남긴다. 디스코드 메시지는 `allowed_mentions`를 비운다
- [ ] **Step 4:** 통과를 확인한다
- [ ] **Step 5:** 커밋 `feat: 워커, 장애 기록, 디스코드 알림`

### Task 7: API와 검사 대상 등록

**Files:**
- Create: `backend/src/trueup/api/{app,ticks}.py`, `backend/src/trueup/logging.py`, `backend/src/trueup/seed.py`, `backend/seed/services.json`
- Test: `backend/tests/api/test_ticks.py`, `backend/tests/test_seed.py`

**Interfaces:**
- Consumes: `start_tick`, `Worker`, 설정 모델 3개
- Produces: `create_app(settings=None, worker=None) -> FastAPI`, 명령 `python -m trueup.seed`
  - `POST /api/v1/ticks` (Bearer) → 202 `{"tickId", "jobCount"}`
  - `GET /api/v1/ticks/{id}` (Bearer) → 200 `{"tickId", "finished": bool, "jobCount", "remaining"}`
  - `GET /health` → 200, `GET /ready` → DB가 안 되면 503

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_tick_without_or_with_wrong_token_is_401(): ...  # 코드 AUTH_TOKEN_INVALID, Job 0개
def test_tick_returns_202_before_probes_finish(): ...
def test_tick_status_becomes_finished(): ...
def test_unknown_tick_is_404_envelope(): ...             # TICK_NOT_FOUND
def test_unexpected_error_hides_detail_and_gives_trace_id(): ...
def test_health_does_not_touch_db(): ...
def test_seed_twice_keeps_history_and_next_run_at(): ... # 중복 없음, 설정만 갱신
def test_seed_rejects_invalid_config(): ...              # 아무것도 저장하지 않음
def test_removed_check_is_disabled_not_deleted(): ...
```

- [ ] **Step 2:** 실패를 확인한다
- [ ] **Step 3:** 구현한다. 토큰은 `hmac.compare_digest`로 비교한다. `services.json`은 설계 9절의 대상과 주기를 그대로 넣는다. 배포 비교는 OnQue 화면 `Production`, OnQue 서버 `main - onque-backend`, Zoner `Production`으로 총 3개다. TripMate AI는 주기 86400, `slow_ms` 30000, 규칙은 `planContent` not_empty(down)와 `narrationDegraded` eq false(degraded)다. 입력은 `TripMate/server/itinerary/entry.ts`의 `parsePlanInput`이 받는 1박 2일 요청이며, 날짜가 필수라면 지난 날짜여도 되는지 그 코드에서 확인한다
- [ ] **Step 4:** 통과를 확인하고 `pytest --cov=trueup --cov-fail-under=80`을 돌린다
- [ ] **Step 5:** 로컬 서버로 실제 대상을 한 번 검사한다. TruthLens는 `down`, 나머지는 실제로 나온 값을 기록한다. StoveLens는 안전한 클라이언트로 200이 나오면 seed에 넣고, 아니면 뺀 이유를 `docs/ADR.md`에 적는다
- [ ] **Step 6:** 커밋 `feat: tick API와 검사 대상 등록`

### Task 8: 배포와 실제 운영 시작

**Files:**
- Create: `scripts/run_tick.sh`, `.github/workflows/tick.yml`, `render.yaml`, `README.md`
- Test: `backend/tests/test_run_tick_script.py` (로컬 가짜 서버)

**Interfaces:**
- Consumes: Task 7의 API
- Produces: `run_tick.sh` (환경변수 `TRUEUP_URL`, `TICK_TOKEN`, 테스트용 `WAKE_LIMIT_SECONDS=180`, `FINISH_LIMIT_SECONDS=900`, `POLL_SECONDS=15`). 성공 0, 실패 1

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_retries_until_server_wakes(): ...     # 503 두 번 뒤 202 → 종료 코드 0
def test_401_fails_immediately(): ...          # 요청 1번, 종료 코드 1
def test_unfinished_tick_fails(): ...          # 종료 코드 1
def test_token_is_not_printed(): ...
```

- [ ] **Step 2:** 실패를 확인하고, 스크립트를 구현하고, 통과를 확인한다
- [ ] **Step 3:** `tick.yml`을 만든다. `cron: '17 * * * *'`와 `workflow_dispatch`, `permissions: contents: read`, `concurrency` 그룹 하나, `timeout-minutes: 20`. `render.yaml`은 무료 웹 서비스, 시작 명령은 `alembic upgrade head && python -m trueup.seed && uvicorn ...`(프로세스 1개)
- [ ] **Step 4: 사용자 확인 후 진행.** Render와 Neon이 카드 없이 되는지, OnQue와 같은 Render 계정인지 확인한다. 카드가 필요하면 멈추고 알린다
- [ ] **Step 5: 사용자 확인 후 진행.** 비밀값 검색을 한 뒤 공개 저장소를 만들어 push하고, 사용자가 Render, Neon, 디스코드, GitHub Secrets 값을 직접 넣는다
- [ ] **Step 6:** 확인한다. (1) 수동 실행 성공 (2) 20분 쉰 뒤 예약 실행 성공 (3) TruthLens 장애 알림이 2번째 검사에서 딱 1번 옴 (4) 24시간 뒤 실행 횟수와 빠진 횟수를 세어 README에 실제 숫자로 적음
- [ ] **Step 7:** 커밋 `feat: 배포 설정과 시간별 실행`
