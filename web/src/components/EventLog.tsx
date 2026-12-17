import { formatKst } from "@/lib/format";
import type { LogEvent } from "@/lib/summary";
import styles from "./dashboard.module.css";
import { Panel } from "./Panel";

export function EventLog({ events, now }: { events: LogEvent[]; now: Date }) {
  return (
    <Panel title="기록" className={styles.grow}>
      {events.length === 0 && <p className={styles.empty}>아직 기록 없음</p>}
      <ul className={styles.log}>
        {events.map((event) => (
          <li key={event.at + event.text}>
            <time className="mono" dateTime={event.at}>
              {formatKst(event.at, now)}
            </time>
            <span className={styles.dot} data-tone={event.tone} aria-hidden="true" />
            <span>{event.text}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
