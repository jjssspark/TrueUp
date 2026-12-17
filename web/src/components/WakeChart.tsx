import { formatMs, formatTime } from "@/lib/format";
import type { CheckRow } from "@/lib/summary";
import styles from "./dashboard.module.css";
import { Panel } from "./Panel";

const MAX_BAR_PERCENT = 85;

export function wakes({ check }: CheckRow): { slotAt: string; ms: number }[] {
  return check.points.flatMap(({ slotAt, wakeMs }) => (wakeMs ? [{ slotAt, ms: wakeMs }] : []));
}

export function WakeChart({ row }: { row: CheckRow }) {
  const bars = wakes(row);
  const longest = Math.max(...bars.map((bar) => bar.ms));
  return (
    <Panel
      title={`${row.service.name} ${row.check.name} 깨는 시간`}
      aside={<span className={styles.note}>{row.check.intervalSeconds / 3600}시간마다</span>}
      className={styles.grow}
    >
      <ul className={styles.bars}>
        {bars.map((bar) => (
          <li key={bar.slotAt}>
            <div className={styles.barArea}>
              <strong>{formatMs(bar.ms)}</strong>
              <div
                className={styles.bar}
                style={{ height: `${(bar.ms / longest) * MAX_BAR_PERCENT}%` }}
              />
            </div>
            <span className={styles.note}>{formatTime(bar.slotAt)}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
