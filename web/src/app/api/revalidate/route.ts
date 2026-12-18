import { timingSafeEqual } from "node:crypto";
import { revalidateTag } from "next/cache";
import { STATUS_TAG } from "@/lib/fetchStatus";

export function POST(request: Request): Response {
  if (!hasValidToken(request)) {
    const error = { code: "AUTH_TOKEN_INVALID", message: "토큰이 올바르지 않습니다", field: null };
    return Response.json({ success: false, data: null, error }, { status: 401 });
  }
  // "max"여야 새 화면을 만드는 동안 방문자가 기다리지 않고 옛 화면을 바로 본다
  revalidateTag(STATUS_TAG, "max");
  return Response.json({ success: true, data: { revalidated: true }, error: null });
}

function hasValidToken(request: Request): boolean {
  const token = process.env.WEB_TOKEN;
  if (!token) return false;
  const given = Buffer.from(request.headers.get("authorization") ?? "");
  const expected = Buffer.from(`Bearer ${token}`);
  return given.length === expected.length && timingSafeEqual(given, expected);
}
