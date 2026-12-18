import logging
import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from trueup.domain.status import Outcome, Status
from trueup.engine.queue import ClaimedJob, claim_job, finish_tick_if_done
from trueup.engine.recorder import delete_old_records, record
from trueup.models import Check
from trueup.notify.discord import Sender, send_pending
from trueup.notify.web import Refresher
from trueup.probes.registry import ProbeDeps, run_probe

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
DB_RETRY_DELAYS = (1, 5)


class Worker:
    """큐가 빌 때까지 검사하고 스스로 멈춘다. 쉬는 동안 DB를 조회하지 않는다."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        deps: ProbeDeps,
        sender: Sender | None,
        concurrency: int = 3,
        refresher: Refresher | None = None,
    ):
        self._sessions = sessions
        self._deps = deps
        self._sender = sender
        self._concurrency = concurrency
        self._refresher = refresher
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._is_running = False
        self._has_new_work = False

    def start(self) -> None:
        with self._lock:
            self._has_new_work = True
            if self._is_running:
                return
            self._is_running = True
            self._thread = threading.Thread(target=self._run, name="worker", daemon=True)
            self._thread.start()

    def join(self, timeout: float) -> bool:
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()

    def _run(self) -> None:
        try:
            while self._take_new_work():
                self._drain()
                self._clean_up()
        except Exception:
            logger.exception("워커가 멈춤", extra={"event": "worker.stopped"})
            with self._lock:
                self._is_running = False

    def _take_new_work(self) -> bool:
        # 멈출지 정하는 일과 start()가 같은 잠금을 써야 그 사이에 온 tick을 놓치지 않는다
        with self._lock:
            if not self._has_new_work:
                self._is_running = False
                return False
            self._has_new_work = False
            return True

    def _drain(self) -> None:
        with ThreadPoolExecutor(self._concurrency, thread_name_prefix="probe") as pool:
            running: set[Future] = set()
            while True:
                while len(running) < self._concurrency and (claimed := self._claim()):
                    running.add(pool.submit(self._process, claimed))
                if not running:
                    return
                _, running = wait(running, return_when=FIRST_COMPLETED)

    def _claim(self) -> ClaimedJob | None:
        return self._in_transaction(lambda session: claim_job(session, self._deps.now()))

    def _in_transaction[T](self, work: Callable[[Session], T]) -> T:
        """연결이 잠깐 끊긴 것 때문에 한 시간치 검사를 잃지 않도록 몇 번 다시 한다."""
        for delay in DB_RETRY_DELAYS:
            try:
                with self._sessions.begin() as session:
                    return work(session)
            except DBAPIError as error:
                logger.warning(
                    "DB 작업을 다시 시도함: %s", type(error).__name__, extra={"event": "db.retry"}
                )
                self._deps.sleep(delay)
        with self._sessions.begin() as session:
            return work(session)

    def _process(self, claimed: ClaimedJob) -> None:
        try:
            check = self._in_transaction(lambda s: s.get_one(Check, claimed.check_id))
            outcome = self._probe(check, claimed.attempt)
            is_saved = self._in_transaction(
                lambda session: record(session, claimed, outcome, self._deps.now())
            )
        except Exception:
            # 점유 시간이 지나면 다음 tick이 다시 실행한다
            logger.exception("검사 결과 저장 실패", extra={"event": "job.failed"})
            return
        logger.info(
            "검사 끝" if is_saved else "점유를 잃어 결과를 버림",
            extra={
                "event": "check.finished" if is_saved else "check.discarded",
                "checkId": claimed.check_id,
                "status": outcome.status,
                "durationMs": outcome.latency_ms,
            },
        )

    def _probe(self, check: Check, attempt: int) -> Outcome:
        if attempt > MAX_ATTEMPTS:
            return Outcome(Status.UNKNOWN, f"검사가 {MAX_ATTEMPTS}번 중간에 끊김")
        try:
            return run_probe(check.kind, check.config, self._deps)
        except ValidationError:
            return Outcome(Status.UNKNOWN, "검사 설정이 잘못됨")
        except Exception as error:
            logger.exception("검사 중 오류", extra={"event": "probe.crashed"})
            return Outcome(Status.UNKNOWN, f"TrueUp 내부 오류 ({type(error).__name__})")

    def _clean_up(self) -> None:
        with self._sessions() as session:
            send_pending(session, self._sender, self._deps.now())
        self._in_transaction(lambda session: delete_old_records(session, self._deps.now()))
        self._in_transaction(lambda session: finish_tick_if_done(session, self._deps.now()))
        # 먼저 부르면 이번 실행이 끝나지 않은 화면이 만들어진다
        if self._refresher is not None:
            self._refresher.refresh()
