import type { StatusData } from "./types";

export const STATUS_TAG = "status";

/** 실패하면 예외를 던진다. 그래야 Next.js가 마지막으로 성공한 화면을 계속 보여준다. */
export async function fetchStatus(): Promise<StatusData> {
  const response = await fetch(`${process.env.TRUEUP_API_URL}/api/v1/status`, {
    headers: { Authorization: `Bearer ${process.env.WEB_TOKEN}` },
    // 1시간은 갱신 요청이 실패했을 때를 위한 예비다
    next: { tags: [STATUS_TAG], revalidate: 3600 },
  });
  if (!response.ok) throw new Error(`상태 조회 실패: ${response.status}`);
  const body: { success: boolean; data: StatusData } = await response.json();
  if (!body.success) throw new Error("상태 조회 실패");
  return body.data;
}
