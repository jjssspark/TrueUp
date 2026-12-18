import { formatTime } from "@/lib/format";
import styles from "./dashboard.module.css";

const LABEL_EVERY = 3;

/** 칸 가운데의 가로 위치(%) */
export function slotCenter(index: number, count: number): number {
  return ((index + 0.5) / count) * 100;
}

export function TimeAxis({ slots }: { slots: string[] }) {
  return (
    <div className={styles.xAxis} aria-hidden="true">
      {slots.map((slot, i) =>
        i % LABEL_EVERY === 1 ? (
          <span key={slot} style={{ left: `${slotCenter(i, slots.length)}%` }}>
            {formatTime(slot)}
          </span>
        ) : null,
      )}
    </div>
  );
}

/** 그래프와 상태 줄이 같은 시각을 함께 가리킨다 */
export function Crosshair({ index, count }: { index: number; count: number }) {
  return <div className={styles.cross} style={{ left: `${slotCenter(index, count)}%` }} />;
}

export function tipSide(index: number, count: number): { left: string } | { right: string } {
  const center = slotCenter(index, count);
  return center > 55 ? { right: `${101 - center}%` } : { left: `${center + 1}%` };
}

export function slotAtPointer(event: React.PointerEvent<HTMLElement>, count: number): number {
  const box = event.currentTarget.getBoundingClientRect();
  const index = Math.floor(((event.clientX - box.left) / box.width) * count);
  return Math.max(0, Math.min(count - 1, index));
}
