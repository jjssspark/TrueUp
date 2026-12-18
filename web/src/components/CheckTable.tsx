import { checkReason, checkValue, STATUS_NAME } from "@/lib/format";
import type { CheckRow } from "@/lib/summary";
import type { LatestResult } from "@/lib/types";
import styles from "./dashboard.module.css";
import { Panel } from "./Panel";

const COLUMNS = [
  ["사이트", 14],
  ["검사", 15],
  ["종류", 12],
  ["상태", 10],
  ["값", 10],
  ["이유", 29],
  ["주기", 10],
] as const;

export function CheckTable({ rows, stopped }: { rows: CheckRow[]; stopped: boolean }) {
  return (
    <Panel title="검사 목록" className={styles.wide}>
      <div className={styles.scroll} tabIndex={0} role="group" aria-label="검사 목록 표">
        <table className={styles.table}>
          <thead>
            <tr>
              {COLUMNS.map(([name, width]) => (
                <th
                  key={name}
                  scope="col"
                  style={{ width: `${width}%` }}
                  className={name === "값" || name === "주기" ? styles.right : undefined}
                >
                  {name === "값" && stopped ? "마지막 값" : name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ service, check }) => (
              <tr key={`${service.slug}/${check.slug}`}>
                <th scope="row">{service.name}</th>
                <td>{check.name}</td>
                <td className={`mono ${styles.quiet}`}>{check.kind}</td>
                <td className={styles.state}>
                  <State latest={check.latest} stopped={stopped} />
                </td>
                <td className={styles.right}>{checkValue(check)}</td>
                <td className={styles.quiet}>{checkReason(check)}</td>
                <td className={`${styles.right} ${styles.quiet}`}>
                  {check.intervalSeconds / 3600}시간
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function State({ latest, stopped }: { latest: LatestResult | null; stopped: boolean }) {
  if (!latest) return <span data-tone="unknown">검사 전</span>;
  if (stopped) return <span data-tone="unknown">알 수 없음</span>;
  return <span data-tone={latest.status}>{STATUS_NAME[latest.status]}</span>;
}
