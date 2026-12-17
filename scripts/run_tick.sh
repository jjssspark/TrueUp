#!/usr/bin/env bash
# 서버를 깨워 검사를 시작시키고, 끝날 때까지 기다린다.
# 여기서 실패해야 GitHub가 메일을 보낸다. 감시 도구가 멈춘 것을 아는 방법 중 하나다.
set -uo pipefail

: "${TRUEUP_URL:?}" "${TICK_TOKEN:?}"
WAKE_LIMIT_SECONDS="${WAKE_LIMIT_SECONDS:-180}"
FINISH_LIMIT_SECONDS="${FINISH_LIMIT_SECONDS:-900}"
POLL_SECONDS="${POLL_SECONDS:-15}"

body="$(mktemp)"
trap 'rm -f "$body"' EXIT

# 토큰이 프로세스 목록에 보이지 않게 헤더는 표준 입력으로 넘긴다
call() {
  printf 'Authorization: Bearer %s\n' "$TICK_TOKEN" |
    curl -sS -o "$body" -w '%{http_code}' --max-time 90 -H @- -X "$1" "${TRUEUP_URL%/}$2" || true
}

fail() {
  echo "::error::$1"
  exit 1
}

deadline=$((SECONDS + WAKE_LIMIT_SECONDS))
while true; do
  code="$(call POST /api/v1/ticks)"
  case "$code" in
    202) break ;;
    4*) [ "$code" = 429 ] || fail "서버가 요청을 거절함 (status=$code)" ;;
  esac
  [ "$SECONDS" -ge "$deadline" ] && fail "서버가 깨어나지 않음 (status=$code)"
  echo "기다리는 중 (status=$code)"
  sleep "$POLL_SECONDS"
done

tick_id="$(jq -r '.data.tickId // empty' "$body" 2>/dev/null)"
[[ "$tick_id" =~ ^[0-9]+$ ]] || fail "예상과 다른 응답"
echo "시작함: tick=$tick_id, 검사 $(jq -r '.data.jobCount' "$body")개"

deadline=$((SECONDS + FINISH_LIMIT_SECONDS))
while true; do
  code="$(call GET "/api/v1/ticks/$tick_id")"
  if [ "$code" = 200 ] && [ "$(jq -r '.data.finished' "$body" 2>/dev/null)" = true ]; then
    unknown="$(jq -r '.data.unknownCount // 0' "$body")"
    unsent="$(jq -r '.data.unsentAlertCount // 0' "$body")"
    [ "$unknown" != 0 ] && echo "::warning::확인하지 못한 검사가 ${unknown}개 있음"
    [ "$unsent" != 0 ] && fail "보내지 못한 알림이 ${unsent}개 있음. 디스코드 설정을 확인할 것"
    echo "끝남"
    exit 0
  fi
  [ "$SECONDS" -ge "$deadline" ] && fail "검사가 제시간에 끝나지 않음 (status=$code)"
  sleep "$POLL_SECONDS"
done
