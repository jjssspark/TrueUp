import type { KeyboardEvent } from "react";
import { formatKst, formatMs } from "@/lib/format";
import { homeCheck, latencyScale } from "@/lib/summary";
import type { Service } from "@/lib/types";
import styles from "./dashboard.module.css";
import { Panel } from "./Panel";
import { Crosshair, slotAtPointer, slotCenter, TimeAxis, tipSide } from "./TimeAxis";

const WIDTH = 2400;
const HEIGHT = 1000;
const OTHER_COLOR = "#9a9fa9";
// 색은 순위가 아니라 사이트에 붙는다. 거르기를 해도 색이 바뀌지 않는다
const SITE_COLOR: Record<string, string> = {
  tripmate: "#c98500",
  zoner: "#9085e9",
  onque: "#199e70",
  profile: "#3987e5",
  truthlens: "#d55181",
};

interface Props {
  services: Service[];
  slots: string[];
  now: Date;
  stopped: boolean;
  hovered: number | null;
  showTip: boolean;
  onHover: (index: number | null) => void;
}

interface Line {
  slug: string;
  name: string;
  color: string;
  values: (number | null)[];
}

export function LatencyChart({ services, slots, now, stopped, hovered, showTip, onHover }: Props) {
  const lines = services.map((service) => toLine(service, slots)).filter(hasValue);
  const excluded = services.filter((service) => homeCheck(service)?.latest?.status === "down");
  const { max, ticks } = latencyScale(lines.flatMap((line) => numbers(line.values)));

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    const next = hovered === null ? slots.length - 1 : hovered + step;
    onHover(Math.max(0, Math.min(slots.length - 1, next)));
  }

  const aside = excluded.length > 0 && (
    <span className={styles.note}>고장이라 뺌: {excluded.map((s) => s.name).join(", ")}</span>
  );
  return (
    <Panel title="첫 화면 응답 시간" aside={aside} className={styles.wide}>
      <div className={styles.chart}>
        <div className={styles.yAxis} aria-hidden="true">
          {ticks.map((tick) => (
            <span key={tick} style={{ bottom: `${(tick / max) * 100}%` }}>
              {tick === max ? `${tick / 1000}초` : tick / 1000}
            </span>
          ))}
        </div>
        <div
          className={styles.plot}
          tabIndex={0}
          role="group"
          aria-label="첫 화면 응답 시간 24시간 선 그래프. 왼쪽, 오른쪽 화살표로 시각을 옮김"
          onPointerMove={(event) => onHover(slotAtPointer(event, slots.length))}
          onPointerLeave={() => onHover(null)}
          onBlur={() => onHover(null)}
          onKeyDown={onKeyDown}
        >
          {ticks.map((tick) => (
            <div
              key={tick}
              className={styles.gridLine}
              style={{ bottom: `${(tick / max) * 100}%` }}
            />
          ))}
          <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
            {lines.map((line) => (
              <LinePaths key={line.slug} line={line} max={max} />
            ))}
          </svg>
          {lines.length === 0 && <div className={styles.noData}>그릴 응답 시간이 없음</div>}
          {hovered !== null && <Crosshair index={hovered} count={slots.length} />}
          {hovered !== null && showTip && (
            <div
              className={styles.tip}
              role="status"
              style={{ top: 8, ...tipSide(hovered, slots.length) }}
            >
              <div>{formatKst(slots[hovered]!, now)}</div>
              {lines.map((line) => (
                <div key={line.slug} className={styles.tipRow}>
                  <span>
                    <LineKey color={line.color} />
                    {line.name}
                  </span>
                  <span>{formatMs(line.values[hovered] ?? null)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
        <div />
        <TimeAxis slots={slots} />
      </div>
      <table className={styles.legend}>
        <thead>
          <tr>
            <th scope="col">사이트</th>
            <th scope="col">지금</th>
            <th scope="col">평균</th>
            <th scope="col">최대</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => {
            const values = numbers(line.values);
            const average = Math.round(values.reduce((sum, v) => sum + v, 0) / values.length);
            return (
              <tr key={line.slug}>
                <th scope="row">
                  <LineKey color={line.color} />
                  {line.name}
                </th>
                <td>{stopped ? "모름" : formatMs(line.values.at(-1) ?? null)}</td>
                <td>{formatMs(average)}</td>
                <td>{formatMs(Math.max(...values))}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}

function LineKey({ color }: { color: string }) {
  return <span className={styles.lineKey} style={{ background: color }} aria-hidden="true" />;
}

function LinePaths({ line, max }: { line: Line; max: number }) {
  const x = (index: number) => (slotCenter(index, line.values.length) / 100) * WIDTH;
  const y = (value: number) => HEIGHT - (value / max) * HEIGHT;
  return runs(line.values).map((run) => {
    const d = run.map(([i, v], k) => `${k === 0 ? "M" : "L"}${x(i)} ${y(v).toFixed(1)}`).join(" ");
    // 길이 0인 선에 둥근 끝을 주면 가로세로 비율이 달라도 점이 찌그러지지 않는다
    return run.length === 1 ? (
      <path key={d} d={`${d} h0.01`} stroke={line.color} data-dot="" />
    ) : (
      <path key={d} d={d} stroke={line.color} />
    );
  });
}

function toLine(service: Service, slots: string[]): Line {
  const points = new Map(homeCheck(service)?.points.map((point) => [point.slotAt, point]));
  return {
    slug: service.slug,
    name: service.name,
    color: SITE_COLOR[service.slug] ?? OTHER_COLOR,
    values: slots.map((slot) => {
      const point = points.get(slot);
      return point?.status === "ok" || point?.status === "degraded" ? point.latencyMs : null;
    }),
  };
}

/** 값이 이어진 구간끼리 묶는다. 빠진 칸은 선으로 잇지 않는다 */
function runs(values: (number | null)[]): [number, number][][] {
  return values.reduce<[number, number][][]>((groups, value, i) => {
    if (value === null) return groups;
    const last = groups.at(-1);
    const isNext = last?.at(-1)?.[0] === i - 1;
    return isNext ? [...groups.slice(0, -1), [...last!, [i, value]]] : [...groups, [[i, value]]];
  }, []);
}

function numbers(values: (number | null)[]): number[] {
  return values.filter((value) => value !== null);
}

function hasValue(line: Line): boolean {
  return numbers(line.values).length > 0;
}
