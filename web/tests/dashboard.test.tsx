import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { DashboardView } from "@/components/DashboardView";
import type { Check, CheckIncident, StatusData } from "@/lib/types";
import { makeCheck, makeLatest, makePoint, makePoints, makeStatus } from "./fixtures";

const NOW = new Date("2026-12-17T12:30:00Z");
const LATER = new Date("2026-12-17T17:40:00Z");
const DOWN = makeLatest({ status: "down", httpStatus: 404, reason: "상태 코드가 404 (기준: 200)" });
const INCIDENT: CheckIncident = {
  severity: "down",
  openedAt: "2026-12-17T10:30:00Z",
  reason: "이유 문장",
  evidence: { name: "status_code", expected: "200", actual: "404" },
};

function render(check: Partial<Check>, now = NOW, data: Partial<StatusData> = {}): string {
  const services = [
    { slug: "onque", name: "OnQue", checks: [makeCheck({ points: makePoints(24), ...check })] },
  ];
  return renderToStaticMarkup(
    <DashboardView
      data={makeStatus({ services, ...data })}
      now={now}
      site={null}
      onSiteChange={() => {}}
    />,
  );
}

function section(html: string, title: string): string {
  const found = html.split("<section").find((part) => part.includes(`>${title}</h2>`));
  if (!found) throw new Error(`${title} 패널이 없음`);
  return found;
}

test("고장은 확인한 값, 기준, 실제를 보여준다", () => {
  const panel = section(render({ latest: DOWN, incident: INCIDENT }), "열린 장애");
  for (const text of ["status_code", ">200<", ">404<", "고장", "19:30부터 2시간째"]) {
    expect(panel).toContain(text);
  }
});

test("evidence가 없으면 이유 문장을 보여준다", () => {
  const html = render({ latest: DOWN, incident: { ...INCIDENT, evidence: null } });
  expect(section(html, "열린 장애")).toContain("이유 문장");
});

test("한 번만 나쁘면 아직 장애가 아니라고 알려준다", () => {
  expect(section(render({ latest: DOWN }), "열린 장애")).toContain(
    "열린 장애 없음. 다음 검사에서도 나쁘면 열림",
  );
});

test("모두 정상이면 열린 장애 없음만 보여준다", () => {
  const panel = section(render({}), "열린 장애");
  expect(panel).toContain("열린 장애 없음");
  expect(panel).not.toContain("다음 검사");
});

test("멈추면 지금 상태를 안다고 하지 않는다", () => {
  const html = render({ incident: INCIDENT }, LATER);
  expect(html).toContain('role="alert"');
  expect(html).toContain("검사가 멈춘 것 같음");
  const table = section(html, "검사 목록");
  expect(table).toContain("알 수 없음");
  expect(table).not.toContain("정상");
  expect(section(html, "첫 화면 응답 시간")).toContain("모름");
  expect(section(html, "마지막으로 본 장애")).toContain("어제 19:30부터");
});

test("한 번도 검사하지 않았으면 멈췄다고 하지 않고 아직 검사 전이라고 한다", () => {
  const never = { lastCheckedAt: null, lastRun: null, startedSlotAt: null };
  const html = render({ latest: null, points: [] }, NOW, never);
  expect(html).not.toContain("검사가 멈춘 것 같음");
  expect(html).toContain("아직 검사한 적이 없음");
});

test("평소에는 멈춤 알림이 없다", () => {
  expect(render({})).not.toContain('role="alert"');
});

test("3번 연속 확인 불가면 따로 표시한다", () => {
  const latest = makeLatest({ status: "unknown", reason: "요청 한도에 걸림 (429)" });
  expect(section(render({ latest, isUnknownStreak: true }), "검사 목록")).toContain(
    "확인 불가 3번 연속",
  );
});

test("결과가 없는 검사는 아직 검사 안 함이다", () => {
  expect(section(render({ latest: null, points: [] }), "검사 목록")).toContain("아직 검사 안 함");
});

test("결과가 하나뿐이면 점으로 보이고, 이어진 값은 선으로만 보인다", () => {
  const dots = (html: string) => html.match(/data-dot/g)?.length ?? 0;
  expect(dots(render({ points: [makePoint(0)] }))).toBe(1);
  expect(dots(render({ points: makePoints(24) }))).toBe(0);
  expect(dots(render({ points: makePoints(24, [2]).filter((_, i) => i !== 20) }))).toBe(0);
});

test("고장일 때의 응답 시간은 그래프에 그리지 않는다", () => {
  const html = render({ latest: DOWN, points: [makePoint(0, { status: "down" })] });
  const panel = section(html, "첫 화면 응답 시간");
  expect(panel).toContain("그릴 응답 시간이 없음");
  expect(panel).toContain("고장이라 뺌: OnQue");
});

test("깨는 시간 패널은 깬 기록이 있을 때만 나온다", () => {
  expect(render({})).not.toContain("깨는 시간</h2>");
  const html = render({ points: [makePoint(6, { wakeMs: 51_240 }), makePoint(0)] });
  expect(section(html, "OnQue 첫 화면 깨는 시간")).toContain("51초");
});

test("서버가 보낸 이유에 든 HTML은 글자로만 나온다", () => {
  const reason = '<img src=x onerror="alert(1)">';
  const html = render({ latest: { ...DOWN, reason }, incident: { ...INCIDENT, evidence: null, reason } });
  expect(html).not.toContain("<img");
  expect(html).toContain("&lt;img");
});
