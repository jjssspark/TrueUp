import type { Check, StatusData } from "@/lib/types";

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
    startedAt: "2026-12-10T00:17:30Z",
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
