import { expect, test } from "vitest";
import { buildLog, buildTiles, checkRows, filterSite, latencyScale } from "@/lib/summary";
import { buildSlots, runStats } from "@/lib/timeline";
import type { StatusData } from "@/lib/types";
import { makeCheck, makeLatest, makePoint, makePoints, makeStatus } from "./fixtures";

const NOW = new Date("2026-12-17T12:30:00Z");
const LATER = new Date("2026-12-17T17:40:00Z");

const data = makeStatus({
  services: [
    { slug: "onque", name: "OnQue", checks: [makeCheck({ points: makePoints(24, [7]) })] },
    {
      slug: "zoner",
      name: "Zoner",
      checks: [
        makeCheck({ points: makePoints(24, [7]) }),
        makeCheck({ slug: "deploy", name: "배포", latest: makeLatest({ status: "unknown" }) }),
      ],
    },
    {
      slug: "truthlens",
      name: "TruthLens",
      checks: [makeCheck({ latest: makeLatest({ status: "down", httpStatus: 404 }), points: [] })],
    },
  ],
});

function tiles(view: StatusData, now = NOW) {
  const stats = runStats(data, buildSlots(data, now));
  return Object.fromEntries(buildTiles(view, stats, now).map((t) => [t.key, t]));
}

function log(view: StatusData, now = NOW): string[] {
  return buildLog(view, runStats(view, buildSlots(view, now)), now).map((event) => event.text);
}

test("확인 불가는 접속됨에는 들어가도 제대로 됨에는 안 들어간다", () => {
  const all = tiles(data);
  expect([all.reachable!.value, all.reachable!.unit]).toEqual(["2", "/3"]);
  expect([all.healthy!.value, all.healthy!.unit]).toEqual(["1", "/3"]);
  expect([all.down!.value, all.down!.note, all.down!.tone]).toEqual([
    "1",
    "TruthLens 첫 화면",
    "down",
  ]);
  expect([all.degraded!.value, all.degraded!.note, all.degraded!.tone]).toEqual([
    "0",
    "없음",
    "normal",
  ]);
  expect([all.lastRun!.value, all.lastRun!.unit]).toEqual(["45", "초"]);
});

test("빠진 검사를 알려준다", () => {
  const { runs } = tiles(data);
  expect([runs!.value, runs!.unit, runs!.note]).toEqual(["23", "/24", "14:17 예약 실행이 빠짐"]);
});

test("멈추면 앞 타일 4개는 옛 값이라고 표시한다", () => {
  const all = tiles(data, LATER);
  for (const key of ["down", "degraded", "reachable", "healthy"]) {
    expect([all[key]!.tone, all[key]!.note]).toEqual(["stale", "어제 21:18 기준. 지금은 모름"]);
  }
  expect([all.lastRun!.label, all.lastRun!.value, all.lastRun!.unit, all.lastRun!.tone]).toEqual([
    "마지막 검사",
    "5시간 22분",
    " 전",
    "down",
  ]);
  expect(all.runs!.note).toBe("어제 22:17부터 4번 연속 빠짐");
});

test("한 번도 검사하지 않았어도 깨지지 않는다", () => {
  const empty = makeStatus({
    startedSlotAt: null,
    lastCheckedAt: null,
    lastRun: null,
    services: [],
  });
  const stats = runStats(empty, buildSlots(empty, NOW));
  const result = buildTiles(empty, stats, NOW);
  expect(result.find((t) => t.key === "runs")!.note).toBe("아직 실행 전");
  expect(result.find((t) => t.key === "lastRun")!.value).toBe("없음");
  expect(buildLog(empty, stats, NOW)).toEqual([]);
});

test("사이트를 고르면 타일은 그 사이트 것만 남고 실행 횟수는 전체다", () => {
  const all = tiles(filterSite(data, "onque"));
  expect([all.down!.value, all.reachable!.unit]).toEqual(["0", "/1"]);
  expect([all.runs!.value, all.runs!.unit]).toEqual(["23", "/24"]);
});

test("없는 사이트 이름이면 전체를 보여준다", () => {
  expect(filterSite(data, "nope").services).toHaveLength(3);
  expect(filterSite(data, null).services).toHaveLength(3);
});

test("상태가 바뀐 때만 기록에 남는다", () => {
  const statuses = ["ok", "ok", "degraded", "ok"] as const;
  const points = statuses.map((status, i) => makePoint(3 - i, { status }));
  const view = makeStatus({
    startedSlotAt: points[0]!.slotAt,
    services: [{ slug: "onque", name: "OnQue", checks: [makeCheck({ points })] }],
  });
  expect(log(view)).toEqual([
    "끝남. 검사 10개, 45초",
    "OnQue 첫 화면: 주의 → 정상",
    "검사 시작",
    "OnQue 첫 화면: 정상 → 주의",
  ]);
});

test("연속으로 빠진 검사는 한 줄로 묶는다", () => {
  expect(log(data, LATER)).toEqual([
    "예약 실행이 4번 연속 빠짐",
    "끝남. 검사 10개, 45초",
    "검사 시작",
    "예약 실행이 빠짐",
  ]);
});

test("기록은 8개까지만 보여준다", () => {
  const points = makePoints(24).map((p, i) => ({ ...p, status: i % 2 ? "ok" : "down" }) as const);
  const services = [{ slug: "a", name: "A", checks: [makeCheck({ points })] }];
  expect(log(makeStatus({ services }))).toHaveLength(8);
});

test("그래프 눈금은 최댓값을 덮는다", () => {
  expect(latencyScale([])).toEqual({ max: 1000, ticks: [0, 250, 500, 750, 1000] });
  expect(latencyScale([1040]).max).toBe(1200);
  expect(latencyScale([1200]).max).toBe(1200);
  expect(latencyScale([31_000]).max).toBe(40_000);
});

test("장애가 열린 채 확인 불가가 오면 고장으로 계속 센다", () => {
  const incident = {
    severity: "down" as const,
    openedAt: "2026-12-17T08:00:00Z",
    reason: "404",
    evidence: null,
  };
  const broken = makeCheck({ latest: makeLatest({ status: "unknown" }), incident });
  const view = makeStatus({
    services: [
      { slug: "a", name: "A", checks: [makeCheck()] },
      { slug: "b", name: "B", checks: [broken] },
    ],
  });
  const down = tiles(view).down!;
  expect([down.value, down.note, down.tone]).toEqual(["1", "B 첫 화면", "down"]);
  expect(checkRows(view)[0]!.service.name).toBe("B");
});

test("24시간 내내 빠졌으면 시작 시각을 지어내지 않는다", () => {
  const view = makeStatus({
    services: [{ slug: "a", name: "A", checks: [makeCheck({ points: [] })] }],
  });
  const stats = runStats(view, buildSlots(view, LATER));
  expect(buildTiles(view, stats, LATER).find((t) => t.key === "runs")!.note).toBe(
    "24시간 내내 빠짐",
  );
  expect(log(view, LATER)).toContain("예약 실행이 24시간 내내 빠짐");
});
