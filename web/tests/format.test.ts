import { expect, test } from "vitest";
import { checkReason, checkValue, formatElapsed, formatKst, formatMs } from "@/lib/format";
import { makeCheck, makeLatest } from "./fixtures";

test("한국 날짜로 오늘, 어제, 그 전을 나눈다", () => {
  const now = new Date("2026-12-17T15:10:00Z"); // 한국 18일 00:10
  expect(formatKst("2026-12-17T15:00:00Z", now)).toBe("00:00");
  expect(formatKst("2026-12-17T14:59:00Z", now)).toBe("어제 23:59");
  expect(formatKst("2026-12-15T12:28:00Z", now)).toBe("12.15 21:28");
});

test("지난 시간을 쓴다", () => {
  const now = new Date("2026-12-17T12:00:00Z");
  expect(formatElapsed("2026-12-17T06:48:00Z", now)).toBe("5시간 12분");
  expect(formatElapsed("2026-12-17T09:00:00Z", now)).toBe("3시간");
  expect(formatElapsed("2026-12-17T11:48:30Z", now)).toBe("11분");
  expect(formatElapsed("2026-12-15T10:00:00Z", now)).toBe("2일 2시간");
  expect(formatElapsed("2026-12-17T12:00:30Z", now)).toBe("0분");
});

test("10초부터는 초로 쓴다", () => {
  expect([formatMs(280), formatMs(9999), formatMs(10_000), formatMs(51_240)]).toEqual([
    "280ms",
    "9999ms",
    "10초",
    "51초",
  ]);
  expect(formatMs(null)).toBe("없음");
});

test("검사 종류에 맞는 값을 고른다", () => {
  const value = (kind: "http" | "deploy_lag", latest: Parameters<typeof makeLatest>[0]) =>
    checkValue(makeCheck({ kind, latest: makeLatest(latest) }));
  expect(value("http", {})).toBe("280ms");
  expect(value("http", { status: "down", httpStatus: 404 })).toBe("404");
  expect(value("http", { status: "down", httpStatus: null, latencyMs: null })).toBe("없음");
  expect(value("http", { wakeMs: 51_240 })).toBe("51초");
  expect(value("http", { status: "degraded", wakeMs: 51_240, latencyMs: 12_000 })).toBe("12초");
  expect(value("deploy_lag", { status: "ok" })).toBe("최신");
  expect(value("deploy_lag", { status: "ok", isDeployPending: true })).toBe("대기 중");
  expect(value("deploy_lag", { status: "degraded" })).toBe("다름");
  expect(value("deploy_lag", { status: "unknown" })).toBe("모름");
  expect(checkValue(makeCheck({ latest: null }))).toBe("없음");
});

test("장애의 이유는 기호 대신 읽을 수 있는 기준으로 쓴다", () => {
  const check = makeCheck({
    kind: "json_rule",
    latest: makeLatest({ status: "degraded", reason: "count 값이 1 (기준: gte 3)" }),
    incident: {
      severity: "degraded",
      openedAt: "2026-12-17T12:18:00Z",
      reason: "count 값이 1 (기준: gte 3)",
      evidence: { name: "count", expected: "3 이상", actual: "1" },
    },
  });
  expect(checkReason(check)).toBe("count 값이 1 (기준: 3 이상)");
  expect(checkReason({ ...check, kind: "http" })).toBe("count 값이 1 (기준: gte 3)");
  // 장애가 열린 뒤 확인 불가가 오면 지금 이유는 확인 불가 쪽이다
  const unknown = makeLatest({ status: "unknown", reason: "한도" });
  expect(checkReason({ ...check, kind: "json_rule", latest: unknown })).toBe("한도");
});

test("정상이면 이유를 비우고, 깨는 시간은 설명한다", () => {
  expect(checkReason(makeCheck())).toBe("");
  expect(checkReason(makeCheck({ latest: makeLatest({ wakeMs: 51_000 }) }))).toBe(
    "자다 깨는 데 걸린 시간",
  );
  const pending = makeLatest({ isDeployPending: true, reason: "새 커밋이 배포되기를 기다리는 중" });
  expect(checkReason(makeCheck({ kind: "deploy_lag", latest: pending }))).toBe(
    "새 커밋이 배포되기를 기다리는 중",
  );
  expect(checkReason(makeCheck({ latest: null }))).toBe("아직 검사 안 함");
  const unknown = { latest: makeLatest({ status: "unknown", reason: "한도" }) } as const;
  expect(checkReason(makeCheck(unknown))).toBe("한도");
  expect(checkReason(makeCheck({ ...unknown, isUnknownStreak: true }))).toBe(
    "확인 불가 3번 연속. 한도",
  );
});
