import type { Check, Status } from "./types";

const KST_OFFSET_MS = 9 * 3_600_000;
const DAY_MS = 24 * 3_600_000;

export const STATUS_NAME: Record<Status, string> = {
  ok: "정상",
  degraded: "주의",
  down: "고장",
  unknown: "확인 불가",
};

export function formatKst(iso: string, now: Date): string {
  // 한국은 서머타임이 없어서 9시간을 더하면 된다
  const kst = Date.parse(iso) + KST_OFFSET_MS;
  const text = new Date(kst).toISOString();
  const time = text.slice(11, 16);
  const daysAgo = Math.floor((now.getTime() + KST_OFFSET_MS) / DAY_MS) - Math.floor(kst / DAY_MS);
  if (daysAgo <= 0) return time;
  if (daysAgo === 1) return `어제 ${time}`;
  return `${text.slice(5, 10).replace("-", ".")} ${time}`;
}

export function formatTime(iso: string): string {
  return new Date(Date.parse(iso) + KST_OFFSET_MS).toISOString().slice(11, 16);
}

export function formatElapsed(from: string, now: Date): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - Date.parse(from)) / 60_000));
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (days > 0) return join(`${days}일`, hours % 24, "시간");
  if (hours > 0) return join(`${hours}시간`, minutes % 60, "분");
  return `${minutes}분`;
}

export function formatMs(ms: number | null): string {
  if (ms === null) return "없음";
  return ms < 10_000 ? `${ms}ms` : `${Math.round(ms / 1000)}초`;
}

export function checkValue({ kind, latest }: Check): string {
  if (latest === null) return "없음";
  if (kind === "deploy_lag") {
    if (latest.status === "ok") return latest.isDeployPending ? "대기 중" : "최신";
    return latest.status === "degraded" ? "다름" : "모름";
  }
  if (latest.status === "down") return latest.httpStatus?.toString() ?? "없음";
  return formatMs(latest.status === "ok" ? (latest.wakeMs ?? latest.latencyMs) : latest.latencyMs);
}

export function checkReason({ kind, latest, isUnknownStreak, incident }: Check): string {
  if (latest === null) return "아직 검사 안 함";
  if (isUnknownStreak) return `확인 불가 3번 연속. ${latest.reason}`;
  if (kind === "json_rule" && incident?.evidence && latest.reason === incident.reason) {
    const { name, expected, actual } = incident.evidence;
    return `${name} 값이 ${actual} (기준: ${expected})`;
  }
  if (latest.status !== "ok" || latest.isDeployPending) return latest.reason;
  return latest.wakeMs === null ? "" : "자다 깨는 데 걸린 시간";
}

function join(first: string, rest: number, unit: string): string {
  return rest === 0 ? first : `${first} ${rest}${unit}`;
}
