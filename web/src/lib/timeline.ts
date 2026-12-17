import type { Check, Point, Status, StatusData } from "./types";

export const HOUR_MS = 3_600_000;
export const SLOT_COUNT = 24;
const STOPPED_AFTER_MS = 3 * HOUR_MS;
const REFRESH_EVERY_MS = 5 * 60_000;

/**
 * missed: 실행 자체가 빠짐. noResult: 실행은 됐는데 이 검사 결과만 없음.
 * notDue: 원래 검사할 시간이 아님. beforeStart: TrueUp을 켜기 전
 */
export type CellState = Status | "missed" | "noResult" | "notDue" | "beforeStart";

export interface Cell {
  slotAt: string;
  state: CellState;
  point: Point | null;
}

export interface RunStats {
  done: number;
  expected: number;
  missedSlots: string[];
}

export function isStopped(lastCheckedAt: string | null, now: Date): boolean {
  return lastCheckedAt === null || now.getTime() - Date.parse(lastCheckedAt) > STOPPED_AFTER_MS;
}

/** 열어 둔 화면이 옛 결과만 보고 검사가 멈췄다고 하지 않도록, 새 결과가 나올 때쯤 다시 가져온다 */
export function shouldRefresh(lastCheckedAt: string | null, fetchedAt: number, now: Date): boolean {
  const isDue = lastCheckedAt === null || now.getTime() - Date.parse(lastCheckedAt) >= HOUR_MS;
  return isDue && now.getTime() - fetchedAt >= REFRESH_EVERY_MS;
}

export function buildSlots(data: StatusData, now: Date): string[] {
  const base = Date.parse(data.currentSlotAt);
  const current = base + Math.floor((now.getTime() - base) / HOUR_MS) * HOUR_MS;
  // 이번 시간 검사는 늦게 올 수 있다. 결과가 오거나 1시간이 지나기 전에는 칸을 만들지 않는다
  const newest = Math.max(current - HOUR_MS, ...resultSlots(data).map((slot) => Date.parse(slot)));
  return Array.from({ length: SLOT_COUNT }, (_, i) =>
    toIso(newest - (SLOT_COUNT - 1 - i) * HOUR_MS),
  );
}

export function nextSlot(data: StatusData, now: Date): string {
  const base = Date.parse(data.currentSlotAt);
  return toIso(base + (Math.floor((now.getTime() - base) / HOUR_MS) + 1) * HOUR_MS);
}

export function runStats(data: StatusData, slots: string[]): RunStats {
  const ran = new Set(resultSlots(data));
  const due = slots.filter((slot) => !isBeforeStart(slot, data));
  const missedSlots = due.filter((slot) => !ran.has(slot));
  return { done: due.length - missedSlots.length, expected: due.length, missedSlots };
}

export function buildCells(
  check: Check,
  slots: string[],
  data: StatusData,
  stats: RunStats,
): Cell[] {
  const points = new Map(check.points.map((point) => [point.slotAt, point]));
  const isHourly = check.intervalSeconds * 1000 <= HOUR_MS;
  return slots.map((slotAt) => {
    const point = points.get(slotAt) ?? null;
    if (point) return { slotAt, state: point.status, point };
    if (isBeforeStart(slotAt, data)) return { slotAt, state: "beforeStart", point };
    if (!isHourly) return { slotAt, state: "notDue", point };
    return { slotAt, state: stats.missedSlots.includes(slotAt) ? "missed" : "noResult", point };
  });
}

function resultSlots(data: StatusData): string[] {
  return data.services.flatMap((service) =>
    service.checks.flatMap((check) => check.points.map((point) => point.slotAt)),
  );
}

function isBeforeStart(slotAt: string, data: StatusData): boolean {
  return data.startedSlotAt === null || Date.parse(slotAt) < Date.parse(data.startedSlotAt);
}

function toIso(ms: number): string {
  // API는 초까지만 준다. 글자가 같아야 칸을 맞춰 볼 수 있다
  return new Date(ms).toISOString().replace(".000Z", "Z");
}
