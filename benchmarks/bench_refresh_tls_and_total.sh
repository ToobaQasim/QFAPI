#!/usr/bin/env bash
set -euo pipefail

RUNS="${1:-500}"
LABEL="${2:-C}"                 # informational label (C, H768, P512, P768, P1024)
OUT="${3:-tls_total.csv}"
GROUP="${4:-}"                  # optional TLS group to force via curl --curves

TOKEN_URL="https://localhost:8444/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"
REFRESH_TOKEN="${FAPI_REFRESH_TOKEN:-YOUR_REFRESH_TOKEN}"
MAKE_ASSERTION_PATH="./make_assertion.py"

# If GROUP is provided, force client to use that TLS 1.3 group
CURL_EXTRA=()
if [[ -n "$GROUP" ]]; then
  CURL_EXTRA+=(--tlsv1.3 --curves "$GROUP")
fi

echo "run,tls_sec,total_sec" > "$OUT"
echo "[INFO] RUNS=$RUNS LABEL=$LABEL OUT=$OUT GROUP=${GROUP:-<default>}"

for i in $(seq 1 "$RUNS"); do
  ASSERTION=$(python "$MAKE_ASSERTION_PATH" token "$TOKEN_URL")

  LINE=$(
    curl -k -s -o /dev/null "${CURL_EXTRA[@]}" \
      -w "%{time_appconnect},%{time_total}" \
      "$TOKEN_URL" \
      -d grant_type=refresh_token \
      -d refresh_token="$REFRESH_TOKEN" \
      -d client_id="$CLIENT_ID" \
      -d client_assertion_type="urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
      -d client_assertion="$ASSERTION"
  )

  echo "$i,$LINE" >> "$OUT"
done

echo "Done: $OUT"
