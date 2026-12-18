import { expect, test } from "vitest";
import { buildCells, buildSlots, isStopped, runStats, shouldRefresh } from "@/lib/timeline";
import type { Check, StatusData } from "@/lib/types";
import { makeCheck, makePoint, makePoints, makeStatus, slot } from "./fixtures";

const at = (time: string) => new Date(`2026-12-17T${time}Z`);
const NOW = at("12:30:00");

function withCheck(check: Partial<Check>, data: Partial<StatusData> = {}): StatusData {
  return makeStatus({
    services: [{ slug: "onque", name: "OnQue", checks: [makeCheck(check)] }],
    ...data,
  });
}

function stateOf(data: StatusData, now = NOW, index = 0): string[] {
  const slots = buildSlots(data, now);
  const stats = runStats(data, slots);
  return buildCells(data.services[0]!.checks[index]!, slots, data, stats).map((c) => c.state);
}

test("3시간이 지나면 멈춘 것으로 본다", () => {
  expect(isStopped("2026-12-17T10:00:00Z", at("13:00:00"))).toBe(false);
  expect(isStopped("2026-12-17T10:00:00Z", at("13:00:01"))).toBe(true);
  expect(isStopped(null, NOW)).toBe(true);
});

test("24칸을 오래된 순으로 만든다", () => {
  const slots = buildSlots(withCheck({ points: makePoints(24) }), NOW);
  expect(slots).toHaveLength(24);
  expect([slots[0], slots[23]]).toEqual([slot(23), slot(0)]);
});

test("켠 지 3시간이면 3/3이고 빠짐이 없다", () => {
  const data = withCheck({ points: makePoints(3) }, { startedSlotAt: slot(2) });
  expect(runStats(data, buildSlots(data, NOW))).toEqual({ done: 3, expected: 3, missedSlots: [] });
  expect(stateOf(data)).toEqual([...Array(21).fill("beforeStart"), "ok", "ok", "ok"]);
});

test("한 번도 실행하지 않았으면 모두 켜기 전이다", () => {
  const data = withCheck({ points: [] }, { startedSlotAt: null, lastCheckedAt: null });
  expect(runStats(data, buildSlots(data, NOW))).toEqual({ done: 0, expected: 0, missedSlots: [] });
  expect(new Set(stateOf(data))).toEqual(new Set(["beforeStart"]));
});

test("예약이 50분 늦어도 아직 빠짐이 아니고, 1시간이 지나면 빠짐이다", () => {
  const data = withCheck({ points: makePoints(24) });
  const missedAt = (time: string) => runStats(data, buildSlots(data, at(time))).missedSlots;
  expect(missedAt("14:07:00")).toEqual([]);
  expect(missedAt("14:17:00")).toEqual(["2026-12-17T13:17:00Z"]);
});

test("5시간 멈추면 마지막 칸들이 빠짐이다", () => {
  const data = withCheck({ points: makePoints(24, [9]) });
  const now = at("17:40:00");
  const slots = buildSlots(data, now);
  const stats = runStats(data, slots);
  expect(slots[23]).toBe("2026-12-17T16:17:00Z");
  expect([stats.done, stats.expected]).toEqual([19, 24]);
  expect(stateOf(data, now).slice(-5)).toEqual(["ok", "missed", "missed", "missed", "missed"]);
});

test("하루 넘게 멈춘 뒤 만든 화면도 모두 빠짐으로 나온다", () => {
  const data = withCheck({ points: [] });
  const stats = runStats(data, buildSlots(data, NOW));
  expect([stats.done, stats.expected, stats.missedSlots.length]).toEqual([0, 24, 24]);
});

test("예약보다 조금 일찍 온 결과도 보인다", () => {
  const data = withCheck({ points: makePoints(24) }, { currentSlotAt: slot(1) });
  expect(buildSlots(data, at("12:16:58")).at(-1)).toBe(slot(0));
});

test("6시간 주기 검사는 사이 칸과 빠진 칸이 notDue다", () => {
  const data = makeStatus({
    services: [
      {
        slug: "onque",
        name: "OnQue",
        checks: [
          makeCheck({ points: makePoints(24, [3]) }),
          makeCheck({ intervalSeconds: 21_600, points: [makePoint(6), makePoint(0)] }),
        ],
      },
    ],
  });
  expect(stateOf(data, NOW, 1).slice(-7)).toEqual(["ok", ...Array(5).fill("notDue"), "ok"]);
  expect(stateOf(data, NOW, 0).slice(-4)).toEqual(["missed", "ok", "ok", "ok"]);
});

test("실행은 됐는데 한 검사 결과만 없으면 결과 없음이다", () => {
  const checks = [makeCheck({ points: makePoints(24) }), makeCheck({ points: makePoints(24, [2]) })];
  const data = makeStatus({ services: [{ slug: "a", name: "A", checks }] });
  expect(stateOf(data, NOW, 1).slice(-3)).toEqual(["noResult", "ok", "ok"]);
});

test("열어 둔 화면은 새 결과가 나올 때가 되면 5분마다 다시 가져온다", () => {
  const checked = "2026-12-17T12:00:00Z";
  const loaded = at("12:00:30").getTime();
  expect(shouldRefresh(checked, loaded, at("12:59:00"))).toBe(false);
  expect(shouldRefresh(checked, loaded, at("13:01:00"))).toBe(true);
  expect(shouldRefresh(checked, at("13:01:00").getTime(), at("13:05:00"))).toBe(false);
  expect(shouldRefresh(checked, at("13:01:00").getTime(), at("13:06:00"))).toBe(true);
  expect(shouldRefresh(null, loaded, at("12:06:00"))).toBe(true);
});
