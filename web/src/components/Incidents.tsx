import { formatElapsed, formatKst, STATUS_NAME } from "@/lib/format";
import type { CheckIncident } from "@/lib/types";
import type { CheckRow } from "@/lib/summary";
import styles from "./dashboard.module.css";
import { Panel } from "./Panel";

interface Props {
  rows: CheckRow[];
  now: Date;
  stopped: boolean;
}

export function Incidents({ rows, now, stopped }: Props) {
  const open = rows.flatMap(({ service, check }) =>
    check.incident ? [{ service, check, incident: check.incident }] : [],
  );
  const isWaiting = rows.some(({ check }) => isBad(check.latest?.status) && !check.incident);
  return (
    <Panel title={stopped ? "마지막으로 본 장애" : "열린 장애"}>
      {open.map(({ service, check, incident }) => (
        <article key={`${service.slug}/${check.slug}`} className={styles.incident}>
          <div className={styles.incidentHead}>
            <span>
              <strong>{service.name}</strong> {check.name}
            </span>
            <strong data-tone={incident.severity}>{STATUS_NAME[incident.severity]}</strong>
          </div>
          <div className={styles.note}>
            {formatKst(incident.openedAt, now)}부터
            {stopped ? "" : ` ${formatElapsed(incident.openedAt, now)}째`}
          </div>
          <Evidence incident={incident} />
        </article>
      ))}
      {open.length === 0 && (
        <p className={styles.empty}>
          열린 장애 없음{isWaiting && !stopped ? ". 다음 검사에서도 나쁘면 열림" : ""}
        </p>
      )}
    </Panel>
  );
}

function Evidence({ incident }: { incident: CheckIncident }) {
  if (!incident.evidence) return <p className={styles.reason}>{incident.reason}</p>;
  const { name, expected, actual } = incident.evidence;
  return (
    <table className={styles.evidence}>
      <thead>
        <tr>
          <th scope="col">확인한 값</th>
          <th scope="col">기준</th>
          <th scope="col">실제</th>
        </tr>
      </thead>
      <tbody className="mono">
        <tr>
          <td>{name}</td>
          <td>{expected}</td>
          <td data-tone={incident.severity}>{actual}</td>
        </tr>
      </tbody>
    </table>
  );
}

function isBad(status: string | undefined): boolean {
  return status === "down" || status === "degraded";
}
