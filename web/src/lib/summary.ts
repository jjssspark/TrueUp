import { formatElapsed, formatKst, STATUS_NAME } from "./format";
import { HOUR_MS, isStopped, type RunStats, SLOT_COUNT } from "./timeline";
import type { Check, Service, Status, StatusData } from "./types";

const MAX_LOG = 8;
const MAX_NAMES = 2;
const SCALE_STEPS = [
  400, 600, 800, 1000, 1200, 1600, 2000, 3000, 4000, 6000, 8000, 10_000, 20_000, 30_000,
];

export interface Tile {
  key: string;
  label: string;
  value: string;
  unit: string;
  note: string;
  tone: "normal" | "down" | "degraded" | "stale";
}

export interface LogEvent {
  at: string;
  text: string;
  tone: Status | "neutral";
}

export interface CheckRow {
  service: Service;
  check: Check;
}

/** 나쁜 검사를 위로 올린다. 나머지는 등록한 순서 그대로다 */
export function checkRows(view: StatusData): CheckRow[] {
  const rank = ({ check }: CheckRow) =>
    ({ down: 0, degraded: 1, unknown: 2, ok: 2 })[currentStatus(check) ?? "ok"];
  return view.services
    .flatMap((service) => service.checks.map((check) => ({ service, check })))
    .sort((a, b) => rank(a) - rank(b));
}

export function filterSite(data: StatusData, site: string | null): StatusData {
  const services = data.services.filter((service) => service.slug === site);
  return services.length === 0 ? data : { ...data, services };
}

/** stats는 사이트를 거르기 전 데이터로 만든다. 검사 실행은 모든 사이트가 같이 돈다 */
export function buildTiles(view: StatusData, stats: RunStats, now: Date): Tile[] {
  const total = `/${view.services.length}`;
  const state: Tile[] = [
    countTile(view, "down", "고장"),
    countTile(view, "degraded", "주의"),
    {
      key: "reachable",
      label: "접속됨",
      value: String(view.services.filter(isReachable).length),
      unit: total,
      note: "첫 화면이 200인 사이트",
      tone: "normal",
    },
    {
      key: "healthy",
      label: "제대로 됨",
      value: String(view.services.filter(isHealthy).length),
      unit: total,
      note: "모든 검사를 통과한 사이트",
      tone: "normal",
    },
  ];
  const { lastCheckedAt } = view;
  const stopped = isStopped(lastCheckedAt, now);
  const staleNote = lastCheckedAt
    ? `${formatKst(lastCheckedAt, now)} 기준. 지금은 모름`
    : "아직 검사 전";
  return [
    ...(stopped ? state.map((tile) => ({ ...tile, note: staleNote, tone: "stale" as const })) : state),
    {
      key: "runs",
      label: "24시간 검사 실행",
      value: String(stats.done),
      unit: `/${stats.expected}`,
      note: runsNote(stats, now),
      tone: stopped ? "down" : "normal",
    },
    stopped ? lastCheckTile(lastCheckedAt, now) : lastRunTile(view),
  ];
}

export function buildLog(view: StatusData, stats: RunStats, now: Date): LogEvent[] {
  const changes = view.services.flatMap((service) =>
    service.checks.flatMap((check) => statusChanges(service, check)),
  );
  const missed = missedGroups(stats.missedSlots).map((group): LogEvent => {
    return { at: group[0]!, text: `예약 실행이 ${missedText(group)}`, tone: "down" };
  });
  return [...changes, ...missed, ...runEvents(view)]
    .filter((event) => now.getTime() - Date.parse(event.at) <= 25 * HOUR_MS)
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
    .slice(0, MAX_LOG);
}

export function latencyScale(values: number[]): { max: number; ticks: number[] } {
  const highest = Math.max(0, ...values);
  const max =
    highest === 0
      ? 1000
      : (SCALE_STEPS.find((step) => step >= highest) ?? Math.ceil(highest / 10_000) * 10_000);
  return { max, ticks: [0, 0.25, 0.5, 0.75, 1].map((ratio) => max * ratio) };
}

/** 사이트 첫 화면을 보는 검사 */
export function homeCheck(service: Service): Check | undefined {
  return service.checks.find((check) => check.slug === "home");
}

/** 확인 불가는 장애를 닫지 않는다. 열린 장애가 있으면 그 상태로 센다 */
function currentStatus({ latest, incident }: Check): Status | undefined {
  return latest?.status === "unknown" && incident ? incident.severity : latest?.status;
}

function isReachable(service: Service): boolean {
  return homeCheck(service)?.latest?.httpStatus === 200;
}

function isHealthy(service: Service): boolean {
  return service.checks.every((check) => check.latest?.status === "ok");
}

function countTile(view: StatusData, status: "down" | "degraded", label: string): Tile {
  const names = view.services.flatMap((service) =>
    service.checks
      .filter((check) => currentStatus(check) === status)
      .map((check) => `${service.name} ${check.name}`),
  );
  const rest = names.length - MAX_NAMES;
  const listed = names.slice(0, MAX_NAMES).join(", ") + (rest > 0 ? ` 외 ${rest}개` : "");
  return {
    key: status,
    label,
    value: String(names.length),
    unit: "건",
    note: listed || "없음",
    tone: names.length > 0 ? status : "normal",
  };
}

function runsNote({ expected, missedSlots }: RunStats, now: Date): string {
  if (expected === 0) return "아직 실행 전";
  const last = missedGroups(missedSlots).at(-1);
  if (!last) return "빠진 실행 없음";
  if (last.length === SLOT_COUNT) return missedText(last);
  const since = formatKst(last[0]!, now);
  if (last.length > 1) return `${since}부터 ${missedText(last)}`;
  return missedSlots.length === 1 ? `${since} 예약 실행이 빠짐` : `${missedSlots.length}번 빠짐`;
}

function lastCheckTile(lastCheckedAt: string | null, now: Date): Tile {
  return {
    key: "lastRun",
    label: "마지막 검사",
    value: lastCheckedAt ? formatElapsed(lastCheckedAt, now) : "없음",
    unit: lastCheckedAt ? " 전" : "",
    note: "정상이면 1시간마다 돌아감",
    tone: "down",
  };
}

function lastRunTile({ lastRun }: StatusData): Tile {
  return {
    key: "lastRun",
    label: "마지막 실행",
    value: lastRun ? String(seconds(lastRun)) : "없음",
    unit: lastRun ? "초" : "",
    note: lastRun ? `검사 ${lastRun.jobCount}개, 동시에 최대 3개` : "아직 끝난 실행이 없음",
    tone: "normal",
  };
}

function runEvents({ lastRun }: StatusData): LogEvent[] {
  if (!lastRun) return [];
  const text = `끝남. 검사 ${lastRun.jobCount}개, ${seconds(lastRun)}초`;
  return [
    { at: lastRun.finishedAt, text, tone: "neutral" },
    { at: lastRun.startedAt, text: "검사 시작", tone: "neutral" },
  ];
}

function statusChanges(service: Service, check: Check): LogEvent[] {
  return check.points.flatMap((point, i) => {
    const before = check.points[i - 1];
    if (!before || before.status === point.status) return [];
    const change = `${STATUS_NAME[before.status]} → ${STATUS_NAME[point.status]}`;
    const text = `${service.name} ${check.name}: ${change}`;
    return [{ at: point.checkedAt, text, tone: point.status }];
  });
}

function missedText(group: string[]): string {
  // 화면은 24시간만 보므로 그 전에 언제부터 빠졌는지는 알 수 없다
  if (group.length === SLOT_COUNT) return "24시간 내내 빠짐";
  return group.length > 1 ? `${group.length}번 연속 빠짐` : "빠짐";
}

function missedGroups(slots: string[]): string[][] {
  return slots.reduce<string[][]>((groups, slot) => {
    const group = groups.at(-1);
    const isNext = group && Date.parse(slot) - Date.parse(group.at(-1)!) === HOUR_MS;
    return isNext ? [...groups.slice(0, -1), [...group, slot]] : [...groups, [slot]];
  }, []);
}

function seconds(run: { startedAt: string; finishedAt: string }): number {
  return Math.round((Date.parse(run.finishedAt) - Date.parse(run.startedAt)) / 1000);
}
