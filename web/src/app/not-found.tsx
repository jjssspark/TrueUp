import Link from "next/link";
import dashboard from "@/components/dashboard.module.css";
import { SiteHeader } from "@/components/SiteHeader";

export default function NotFound() {
  return (
    <>
      <SiteHeader current={null} />
      <main className={dashboard.main}>
        <h2>없는 화면</h2>
        <p>
          주소를 다시 확인하거나 <Link href="/">전체 상태</Link>로 가면 된다.
        </p>
      </main>
    </>
  );
}
