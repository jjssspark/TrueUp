import { fetchStatus } from "@/lib/fetchStatus";

export default async function Page() {
  const data = await fetchStatus();
  return <main>{data.lastCheckedAt}</main>;
}
