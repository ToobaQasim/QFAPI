#!/usr/bin/env bash
set -euo pipefail

RUNS="${1:-100}"
ALG="${2:-MLDSA65}"
KEY="${3:-certs/ml-dsa-65/client.key}"
OUT="${4:-pqc_${ALG}.csv}"

TOKEN_URL="https://localhost:8444/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"

RT_FILE="/tmp/rt.txt"
REFRESH_TOKEN="$(cat "$RT_FILE")"

echo "run,http_code,total_sec,verify_ms,jwt_bytes,refresh_rotated" > "$OUT"

for i in $(seq 1 "$RUNS"); do
  ASSERTION=$(./make_assertion_pqc.py token "$TOKEN_URL" "$ALG" "$KEY")
  JWT_BYTES=$(printf "%s" "$ASSERTION" | wc -c | tr -d ' ')

  HDRS=$(mktemp)
  BODY=$(mktemp)

  OUTLINE=$(curl -k -s -D "$HDRS" -o "$BODY" \
    -w "%{http_code},%{time_total}" \
    "$TOKEN_URL" \
    -d grant_type=refresh_token \
    -d refresh_token="$REFRESH_TOKEN" \
    -d client_id="$CLIENT_ID" \
    -d client_assertion_type="urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    -d client_assertion="$ASSERTION")

  HTTP_CODE=$(echo "$OUTLINE" | cut -d, -f1)
  TOTAL_SEC=$(echo "$OUTLINE" | cut -d, -f2)
  VERIFY_MS=$(grep -i '^x-pqc-verify-ms:' "$HDRS" | awk '{print $2}' | tr -d '\r' || echo "NA")

  if [[ "$HTTP_CODE" != "200" ]]; then
    echo "$i,$HTTP_CODE,$TOTAL_SEC,$VERIFY_MS,$JWT_BYTES,0" >> "$OUT"
    rm -f "$HDRS" "$BODY"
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

  echo "$i,$HTTP_CODE,$TOTAL_SEC,$VERIFY_MS,$JWT_BYTES,$ROTATED" >> "$OUT"
  rm -f "$HDRS" "$BODY"
done

echo "$REFRESH_TOKEN" > "$RT_FILE"
echo "Done: $OUT"
echo "Saved latest refresh token to $RT_FILE"
