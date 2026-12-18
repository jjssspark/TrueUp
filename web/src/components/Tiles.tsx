import type { Tile } from "@/lib/summary";
import styles from "./dashboard.module.css";

const LONG_VALUE = 4;

export function Tiles({ tiles }: { tiles: Tile[] }) {
  return (
    <dl className={styles.tiles}>
      {tiles.map((tile) => (
        <div key={tile.key} className={styles.tile}>
          <dt>{tile.label}</dt>
          <dd
            className={styles.value}
            data-tone={tile.tone}
            data-long={tile.value.length > LONG_VALUE || undefined}
          >
            {tile.value}
            <small>{tile.unit}</small>
          </dd>
          <dd className={styles.note}>{tile.note}</dd>
        </div>
      ))}
    </dl>
  );
}
