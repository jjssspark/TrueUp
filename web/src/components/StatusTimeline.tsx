import { formatKst, formatMs, STATUS_NAME } from "@/lib/format";
import type { CheckRow } from "@/lib/summary";
import type { Cell, CellState } from "@/lib/timeline";
import styles from "./dashboard.module.css";
import { Panel } from "./Panel";
import { Crosshair, slotAtPointer, TimeAxis, tipSide } from "./TimeAxis";

const ROW_HEIGHT = 26;
const MIN_LABEL_CELLS = 3;
const LEGEND: CellState[] = ["ok", "degraded", "down", "unknown", "missed", "noResult"];
const STATE_NAME: Record<CellState, string> = {
  ...STATUS_NAME,
  missed: "검사 빠짐",
  noResult: "결과 없음",
  notDue: "검사할 시간 아님",
  beforeStart: "TrueUp을 켜기 전",
};

interface Props {
  rows: (CheckRow & { cells: Cell[] })[];
  slots: string[];
  now: Date;
  hovered: number | null;
  hoveredRow: number | null;
  onHover: (index: number | null, row: number | null) => void;
}

export function StatusTimeline({ rows, slots, now, hovered, hoveredRow, onHover }: Props) {
  const tip = hovered === null || hoveredRow === null ? null : rows[hoveredRow];
  const tipCell = tip && hovered !== null ? tip.cells[hovered] : null;
  const legend = (
    <ul className={styles.stateLegend}>
      {LEGEND.map((state) => (
        <li key={state}>
          <span className={styles.segment} data-state={state} aria-hidden="true" />
          {STATE_NAME[state]}
        </li>
      ))}
    </ul>
  );
  return (
    <Panel title="검사 상태" aside={legend}>
      <div className={styles.scroll} tabIndex={0} role="group" aria-label="검사별 24시간 상태">
        <div className={styles.timeline}>
          {rows.map(({ service, check, cells }, row) => (
            <div key={`${service.slug}/${check.slug}`} className={styles.timelineRow}>
              <div className={styles.timelineName}>
                <strong>{service.name}</strong> {check.name}
              </div>
              <div
                className={styles.track}
                role="img"
                aria-label={`${service.name} ${check.name}: ${summarize(cells)}`}
                onPointerMove={(event) => onHover(slotAtPointer(event, slots.length), row)}
                onPointerLeave={() => onHover(null, null)}
              >
                {segments(cells).map((segment) => (
                  <span
                    key={segment.start}
                    className={styles.segment}
                    data-state={segment.state}
                    style={{ width: `${(segment.length / cells.length) * 100}%` }}
                  >
                    {segment.length >= MIN_LABEL_CELLS && isResult(segment.state)
                      ? STATE_NAME[segment.state]
                      : ""}
                  </span>
                ))}
              </div>
            </div>
          ))}
          <div className={styles.overlay}>
            {hovered !== null && <Crosshair index={hovered} count={slots.length} />}
            {tip && tipCell && hovered !== null && hoveredRow !== null && (
              <div
                className={styles.tip}
                style={{
                  top: Math.max(0, (hoveredRow - 1) * ROW_HEIGHT),
                  ...tipSide(hovered, slots.length),
                }}
              >
                <div>{formatKst(tipCell.slotAt, now)}</div>
                <div>
                  {tip.service.name} {tip.check.name}
                </div>
                <strong>{STATE_NAME[tipCell.state]}</strong>
                {tipCell.point?.latencyMs ? ` ${formatMs(tipCell.point.latencyMs)}` : ""}
              </div>
            )}
          </div>
          <TimeAxis slots={slots} />
        </div>
      </div>
    </Panel>
  );
}

function segments(cells: Cell[]): { state: CellState; start: number; length: number }[] {
  return cells.reduce<{ state: CellState; start: number; length: number }[]>((done, cell, i) => {
    const last = done.at(-1);
    if (last?.state !== cell.state) return [...done, { state: cell.state, start: i, length: 1 }];
    return [...done.slice(0, -1), { ...last, length: last.length + 1 }];
  }, []);
}

function summarize(cells: Cell[]): string {
  const counts = LEGEND.map(
    (state) => [state, cells.filter((cell) => cell.state === state).length] as const,
  ).filter(([, count]) => count > 0);
  return counts.map(([state, count]) => `${STATE_NAME[state]} ${count}번`).join(", ") || "결과 없음";
}

function isResult(state: CellState): boolean {
  return state in STATUS_NAME;
}
