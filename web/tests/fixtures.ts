import type { Check, LatestResult, Point, StatusData } from "@/lib/types";

export function makeCheck(overrides: Partial<Check> = {}): Check {
  return {
    slug: "home",
    name: "첫 화면",
    kind: "http",
    intervalSeconds: 3600,
    latest: {
      status: "ok",
      reason: "기준을 모두 통과",
      latencyMs: 280,
      wakeMs: null,
      httpStatus: 200,
      isDeployPending: false,
      checkedAt: "2026-12-17T12:18:00Z",
    },
    isUnknownStreak: false,
    points: [
      {
        slotAt: "2026-12-17T12:17:00Z",
        status: "ok",
        latencyMs: 280,
        wakeMs: null,
        checkedAt: "2026-12-17T12:18:00Z",
      },
    ],
    incident: null,
    ...overrides,
  };
}

export function makeStatus(overrides: Partial<StatusData> = {}): StatusData {
  return {
    generatedAt: "2026-12-17T12:18:30Z",
    currentSlotAt: "2026-12-17T12:17:00Z",
    startedSlotAt: "2026-12-10T00:17:00Z",
    lastCheckedAt: "2026-12-17T12:18:00Z",
    lastRun: {
      startedAt: "2026-12-17T12:17:30Z",
      finishedAt: "2026-12-17T12:18:15Z",
      jobCount: 10,
    },
    services: [{ slug: "onque", name: "OnQue", checks: [makeCheck()] }],
    ...overrides,
  };
}

export const HOUR = 3_600_000;

export function iso(ms: number): string {
  return new Date(ms).toISOString().replace(".000Z", "Z");
}

/** "2026-12-17T12:17:00Z"에서 hoursAgo시간 앞 칸 */
export function slot(hoursAgo: number): string {
  return iso(Date.parse("2026-12-17T12:17:00Z") - hoursAgo * HOUR);
}

export function makePoint(hoursAgo: number, overrides: Partial<Point> = {}): Point {
  const slotAt = slot(hoursAgo);
  return {
    slotAt,
    status: "ok",
    latencyMs: 280,
    wakeMs: null,
    checkedAt: iso(Date.parse(slotAt) + 60_000),
    ...overrides,
  };
}

/** 최근 hours칸에 모두 결과가 있다. skip에 든 칸만 빠진다 */
export function makePoints(hours: number, skip: number[] = []): Point[] {
  return Array.from({ length: hours }, (_, i) => hours - 1 - i)
    .filter((hoursAgo) => !skip.includes(hoursAgo))
    .map((hoursAgo) => makePoint(hoursAgo));
}

export function makeLatest(overrides: Partial<LatestResult> = {}): LatestResult {
  return { ...makeCheck().latest!, ...overrides };
}
