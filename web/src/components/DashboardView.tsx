"use client";

import { useState } from "react";
import { formatElapsed, formatKst, formatTime } from "@/lib/format";
import { buildLog, buildTiles, checkRows, filterSite } from "@/lib/summary";
import { buildCells, buildSlots, isStopped, nextSlot, runStats } from "@/lib/timeline";
import type { StatusData } from "@/lib/types";
import { CheckTable } from "./CheckTable";
import styles from "./dashboard.module.css";
import { EventLog } from "./EventLog";
import { Incidents } from "./Incidents";
import { LatencyChart } from "./LatencyChart";
import { StatusTimeline } from "./StatusTimeline";
import { Tiles } from "./Tiles";
import { WakeChart, wakes } from "./WakeChart";

interface Props {
  data: StatusData;
  now: Date;
  site: string | null;
  onSiteChange: (site: string | null) => void;
}

export function DashboardView({ data, now, site, onSiteChange }: Props) {
  const [hover, setHover] = useState<{ index: number | null; row: number | null }>({
    index: null,
    row: null,
  });
  const { lastCheckedAt } = data;
  const stopped = isStopped(lastCheckedAt, now);
  const slots = buildSlots(data, now);
  const stats = runStats(data, slots);
  const view = filterSite(data, site);
  const selected = view === data ? null : site;
  const rows = checkRows(view);
  const rowsWithCells = rows.map((row) => ({
    ...row,
    cells: buildCells(row.check, slots, data, stats),
  }));
  const wakeRows = rows.filter((row) => wakes(row).length > 0);

  function selectSite(next: string | null) {
    setHover({ index: null, row: null });
    onSiteChange(next);
  }

  return (
    <>
      {lastCheckedAt === null && (
        <div className={styles.banner} data-kind="note">
          <strong>아직 검사한 적이 없음</strong>
          <span>첫 검사가 끝나면 결과가 나온다.</span>
        </div>
      )}
      {lastCheckedAt !== null && stopped && (
        <div className={styles.banner} role="alert">
          <strong>검사가 멈춘 것 같음</strong>
          <span>
            마지막 검사가 {formatElapsed(lastCheckedAt, now)} 전이다. 아래는 그때 본 결과이고, 지금
            상태는 알 수 없다.
          </span>
        </div>
      )}
      <main className={styles.main}>
        <div className={styles.toolbar}>
          <div className={styles.filters} role="group" aria-label="사이트 거르기">
            <button type="button" aria-pressed={selected === null} onClick={() => selectSite(null)}>
              전체
            </button>
            {data.services.map(({ slug, name }) => (
              <button
                key={slug}
                type="button"
                aria-pressed={selected === slug}
                onClick={() => selectSite(slug)}
              >
                {name}
              </button>
            ))}
          </div>
          <div className={styles.times}>
            <span>지난 24시간</span>
            {lastCheckedAt && (
              <span>
                마지막 검사 <strong>{formatKst(lastCheckedAt, now)}</strong>
              </span>
            )}
            {!stopped && (
              <span>
                다음 <strong>{formatTime(nextSlot(data, now))}</strong>
              </span>
            )}
          </div>
        </div>
        <Tiles tiles={buildTiles(view, stats, now)} />
        <div className={styles.row}>
          <LatencyChart
            services={view.services}
            slots={slots}
            now={now}
            stopped={stopped}
            hovered={hover.index}
            showTip={hover.row === null}
            onHover={(index) => setHover({ index, row: null })}
          />
          <div className={styles.side}>
            <Incidents rows={rows} now={now} stopped={stopped} />
            <EventLog events={buildLog(view, stats, now)} now={now} />
          </div>
        </div>
        <div className={styles.row}>
          <div className={styles.full}>
            <StatusTimeline
              rows={rowsWithCells}
              slots={slots}
              now={now}
              hovered={hover.index}
              hoveredRow={hover.row}
              onHover={(index, row) => setHover({ index, row })}
            />
          </div>
        </div>
        <div className={styles.row}>
          <CheckTable rows={rows} stopped={stopped} />
          {wakeRows.length > 0 && (
            <div className={styles.side}>
              {wakeRows.map((row) => (
                <WakeChart key={`${row.service.slug}/${row.check.slug}`} row={row} />
              ))}
            </div>
          )}
        </div>
      </main>
    </>
  );
}
