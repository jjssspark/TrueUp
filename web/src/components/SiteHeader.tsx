import Link from "next/link";
import styles from "./SiteHeader.module.css";

const PAGES = [
  { key: "status", href: "/", name: "상태", title: "전체 상태" },
  { key: "lab", href: "/lab", name: "고장 실험", title: "고장 실험" },
] as const;

export function SiteHeader({ current }: { current: "status" | "lab" | null }) {
  return (
    <header className={styles.header}>
      <div className={styles.title}>
        <h1>TrueUp</h1>
        <span>{PAGES.find((page) => page.key === current)?.title}</span>
      </div>
      <nav className={styles.nav} aria-label="주 메뉴">
        {PAGES.map((page) => (
          <Link
            key={page.key}
            href={page.href}
            aria-current={page.key === current ? "page" : undefined}
          >
            {page.name}
          </Link>
        ))}
        <a href="https://github.com/jjssspark/TrueUp">GitHub</a>
      </nav>
    </header>
  );
}
