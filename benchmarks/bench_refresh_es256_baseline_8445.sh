#!/usr/bin/env bash
set -euo pipefail

RUNS="${1:-100}"
OUT="${2:-baseline_es256.csv}"

TOKEN_URL="https://localhost:8445/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"
MAKE_ASSERTION_PATH="./make_assertion.py"

RT_FILE="/tmp/rt.txt"
REFRESH_TOKEN="$(cat "$RT_FILE")"

echo "run,http_code,total_sec,jwt_bytes,refresh_rotated" > "$OUT"

for i in $(seq 1 "$RUNS"); do
  ASSERTION=$(python "$MAKE_ASSERTION_PATH" token "$TOKEN_URL")
  JWT_BYTES=$(printf "%s" "$ASSERTION" | wc -c | tr -d ' ')

  BODY=$(mktemp)
  OUTLINE=$(curl -k -s -o "$BODY" \
    -w "%{http_code},%{time_total}" \
    "$TOKEN_URL" \
    -d grant_type=refresh_token \
    -d refresh_token="$REFRESH_TOKEN" \
    -d client_id="$CLIENT_ID" \
    -d client_assertion_type="urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    -d client_assertion="$ASSERTION")

  HTTP_CODE=$(echo "$OUTLINE" | cut -d, -f1)
  TOTAL_SEC=$(echo "$OUTLINE" | cut -d, -f2)

  if [[ "$HTTP_CODE" != "200" ]]; then
    echo "$i,$HTTP_CODE,$TOTAL_SEC,$JWT_BYTES,0" >> "$OUT"
    rm -f "$BODY"
    break
  fi

  NEW_RT=$(python - <<PY
import json
try:
    d=json.load(open("$BODY"))
    print(d.get("refresh_token",""))
except Exception:
    print("")
PY
)
  ROTATED=0
  if [[ -n "$NEW_RT" && "$NEW_RT" != "$REFRESH_TOKEN" ]]; then
    REFRESH_TOKEN="$NEW_RT"
    ROTATED=1
  fi

  echo "$i,$HTTP_CODE,$TOTAL_SEC,$JWT_BYTES,$ROTATED" >> "$OUT"
  rm -f "$BODY"
done

echo "$REFRESH_TOKEN" > "$RT_FILE"
echo "Done: $OUT"
echo "Saved latest refresh token to $RT_FILE"
