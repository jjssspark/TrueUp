export type Status = "ok" | "degraded" | "down" | "unknown";

export interface Point {
  slotAt: string;
  status: Status;
  latencyMs: number | null;
  wakeMs: number | null;
  checkedAt: string;
}

export interface LatestResult {
  status: Status;
  reason: string;
  latencyMs: number | null;
  wakeMs: number | null;
  httpStatus: number | null;
  /** 새 커밋이 배포되기를 기다리는 중. 아직 주의는 아니다 */
  isDeployPending: boolean;
  checkedAt: string;
}

export interface Evidence {
  name: string;
  expected: string;
  actual: string;
}

export interface CheckIncident {
  severity: "degraded" | "down";
  openedAt: string;
  reason: string;
  evidence: Evidence | null;
}

export interface Check {
  slug: string;
  name: string;
  kind: "http" | "json_rule" | "deploy_lag";
  intervalSeconds: number;
  latest: LatestResult | null;
  isUnknownStreak: boolean;
  points: Point[];
  incident: CheckIncident | null;
}

export interface Service {
  slug: string;
  name: string;
  checks: Check[];
}

export interface StatusData {
  generatedAt: string;
  /** 지금 시각 바로 앞의 예약 시각. 시간 칸의 기준 */
  currentSlotAt: string;
  /** TrueUp이 처음 실행된 칸 */
  startedSlotAt: string | null;
  lastCheckedAt: string | null;
  lastRun: { startedAt: string; finishedAt: string; jobCount: number } | null;
  services: Service[];
}
