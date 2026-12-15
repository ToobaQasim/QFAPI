#!/usr/bin/env bash
set -euo pipefail

RUNS="${1:-100}"
OUT="${2:-pqc_sig_mldsa65_rotate.csv}"

TOKEN_URL="https://localhost:8444/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"

# Start with a valid refresh token (obtain from your authorization server)
REFRESH_TOKEN="${FAPI_REFRESH_TOKEN:-YOUR_REFRESH_TOKEN}"

MAKE_ASSERTION_PQC="./make_assertion_pqc.py"

echo "run,http_code,total_sec,verify_ms,jwt_bytes,refresh_rotated,error_snip" > "$OUT"

for i in $(seq 1 "$RUNS"); do
  ASSERTION=$($MAKE_ASSERTION_PQC token "$TOKEN_URL")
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

  # If non-200, log an error snippet and continue
  if [[ "$HTTP_CODE" != "200" ]]; then
    ERR=$(head -c 200 "$BODY" | tr '\n' ' ' | sed 's/"/""/g')
    echo "$i,$HTTP_CODE,$TOTAL_SEC,$VERIFY_MS,$JWT_BYTES,0,\"$ERR\"" >> "$OUT"
    rm -f "$HDRS" "$BODY"
    continue
  fi

  # If 200, extract refresh_token from body (rotation)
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

  echo "$i,$HTTP_CODE,$TOTAL_SEC,$VERIFY_MS,$JWT_BYTES,$ROTATED," >> "$OUT"

  rm -f "$HDRS" "$BODY"
done

echo "Done: $OUT"
