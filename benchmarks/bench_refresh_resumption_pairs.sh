#!/usr/bin/env bash
set -euo pipefail

RUNS="${1:-200}"
LABEL="${2:-C}"                 # C | H768 | P768 etc.
OUT="${3:-resumption_pairs.csv}"
GROUP="${4:-}"                  # e.g., x25519 | X25519MLKEM768 | MLKEM768 (optional)

TOKEN_URL="https://localhost:8444/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"
REFRESH_TOKEN="${FAPI_REFRESH_TOKEN:-YOUR_REFRESH_TOKEN}"
MAKE_ASSERTION_PATH="./make_assertion.py"

# Extra curl flags for forcing a TLS 1.3 group when needed
CURL_EXTRA=()
if [[ -n "${GROUP}" ]]; then
  CURL_EXTRA+=(--tlsv1.3 --curves "${GROUP}")
fi

echo "run,label,req,tls_sec,total_sec" > "$OUT"

for i in $(seq 1 "$RUNS"); do
  # Generate assertion once for the pair (same app-layer payload)
  ASSERTION=$(python "$MAKE_ASSERTION_PATH" token "$TOKEN_URL")

  # Two requests in ONE curl process:
  # req=1: full handshake
  # req=2: new connection that should resume (session ticket) within same curl process
  curl -k -s -o /dev/null --http1.1 --no-keepalive "${CURL_EXTRA[@]}" \
    -w "1,%{time_appconnect},%{time_total}\n" \
    "$TOKEN_URL" \
    -d grant_type=refresh_token \
    -d refresh_token="$REFRESH_TOKEN" \
    -d client_id="$CLIENT_ID" \
    -d client_assertion_type="urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    -d client_assertion="$ASSERTION" \
    --next \
    -k -s -o /dev/null --http1.1 --no-keepalive "${CURL_EXTRA[@]}" \
    -w "2,%{time_appconnect},%{time_total}\n" \
    "$TOKEN_URL" \
    -d grant_type=refresh_token \
    -d refresh_token="$REFRESH_TOKEN" \
    -d client_id="$CLIENT_ID" \
    -d client_assertion_type="urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    -d client_assertion="$ASSERTION" \
    > /tmp/pair_times.txt

  # Save both lines: run,label,req,tls,total
  while IFS= read -r line; do
    echo "$i,$LABEL,$line" >> "$OUT"
  done < /tmp/pair_times.txt
done

echo "Done: $OUT"
echo "Check: req=2 should have smaller tls_sec than req=1 (resumption)."
