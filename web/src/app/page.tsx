import { Dashboard } from "@/components/Dashboard";
import { SiteHeader } from "@/components/SiteHeader";
import { fetchStatus } from "@/lib/fetchStatus";

export default async function Page() {
  const data = await fetchStatus();
  return (
    <>
      <SiteHeader current="status" />
      <Dashboard data={data} />
    </>
  );
}
