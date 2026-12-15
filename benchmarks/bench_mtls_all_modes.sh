#!/usr/bin/env bash
set -euo pipefail
export LD_LIBRARY_PATH=/opt/openssl-3.6-pqc/lib64:/opt/openssl-3.6-pqc/lib:${LD_LIBRARY_PATH:-}
export PATH=/opt/openssl-3.6-pqc/bin:$PATH

# ── Configuration ────────────────────────────────────────────────
RUNS="${1:-100}"
TOKEN_URL="https://localhost:8444/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"
REFRESH_TOKEN="${FAPI_REFRESH_TOKEN:-YOUR_REFRESH_TOKEN}"
MAKE_ASSERTION="./make_assertion.py"
CERTS_DIR="certs"
OUT_DIR="csv"
NGINX_CONF="/opt/nginx-pqc/conf/nginx.conf"
NGINX_BIN="/opt/nginx-pqc/sbin/nginx"
CURVE_LINE=47
mkdir -p "$OUT_DIR"

declare -A CERT_DIRS=(
  [classical]="classical"
  [mldsa44]="mldsa44"
  [mldsa65]="ml-dsa-65"
  [mldsa87]="mldsa87"
)
declare -A TLS_CURVES=(
  [classical]="X25519"
  [mldsa44]="MLKEM768"
  [mldsa65]="MLKEM768"
  [mldsa87]="MLKEM768"
)
declare -A NGINX_CURVES=(
  [classical]="X25519:secp256r1"
  [mldsa44]="MLKEM768"
  [mldsa65]="MLKEM768"
  [mldsa87]="MLKEM768"
)
MODES=("classical" "mldsa44" "mldsa65" "mldsa87")

update_nginx() {
  local MODE=$1
  local CERT_PATH="$CERTS_DIR/${CERT_DIRS[$MODE]}"
  local NGINX_CURVE="${NGINX_CURVES[$MODE]}"
  sudo sed -i "s|ssl_certificate /home.*nginx_server.crt;|ssl_certificate $CERT_PATH/nginx_server.crt;|" "$NGINX_CONF"
  sudo sed -i "s|ssl_certificate_key /home.*nginx_server.key;|ssl_certificate_key $CERT_PATH/nginx_server.key;|" "$NGINX_CONF"
  sudo sed -i "s|ssl_client_certificate /home.*ca.crt;|ssl_client_certificate $CERT_PATH/ca.crt;|" "$NGINX_CONF"
  sudo sed -i "${CURVE_LINE}s/.*/        ssl_ecdh_curve ${NGINX_CURVE};/" "$NGINX_CONF"
  sudo "$NGINX_BIN" -s reload
  sleep 2
  echo "  [nginx] reloaded | mode=$MODE | curve=$NGINX_CURVE"
}

# ── Get fresh refresh token for this mode ────────────────────────
get_fresh_rt() {
  local CERT_PATH=$1
  local CURVE=$2
  local ASSERTION
  ASSERTION=$(python "$MAKE_ASSERTION" token "$TOKEN_URL")
  local RESPONSE
  RESPONSE=$(curl -k -s \
    --tlsv1.3 --curves "$CURVE" \
    --cert "$CERT_PATH/client.crt" \
    --key  "$CERT_PATH/client.key" \
    "$TOKEN_URL" \
    -d grant_type=refresh_token \
    -d "refresh_token=$REFRESH_TOKEN" \
    -d client_id="$CLIENT_ID" \
    -d "client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    -d "client_assertion=$ASSERTION")
  local NEW_RT
  NEW_RT=$(echo "$RESPONSE" | python -c \
    "import sys,json
try:
  print(json.load(sys.stdin).get('refresh_token',''))
except:
  print('')" 2>/dev/null || echo "")
  echo "$NEW_RT"
}

# ── Run benchmarks ────────────────────────────────────────────────
for MODE in "${MODES[@]}"; do
  CERT_PATH="$CERTS_DIR/${CERT_DIRS[$MODE]}"
  CURVE="${TLS_CURVES[$MODE]}"
  OUT="$OUT_DIR/${MODE}_latency.csv"

  echo ""
  echo "========================================="
  echo " MODE: $MODE | CURVE: $CURVE | RUNS: $RUNS"
  echo "========================================="

  update_nginx "$MODE"

  # Get a fresh RT for this mode's first request
  echo "  Getting fresh refresh token for $MODE..."
  CURRENT_RT=$(get_fresh_rt "$CERT_PATH" "$CURVE")
  if [[ -z "$CURRENT_RT" ]]; then
    echo "  [ERROR] Could not get fresh RT for $MODE — skipping"
    continue
  fi
  echo "  Got fresh RT: ${CURRENT_RT:0:20}..."
  # Update global for next mode
  REFRESH_TOKEN="$CURRENT_RT"

  echo "run,tls_sec,total_sec" > "$OUT"

  for i in $(seq 1 "$RUNS"); do
    ASSERTION=$(python "$MAKE_ASSERTION" token "$TOKEN_URL")
    TMP_BODY=$(mktemp)
    TMP_TIME=$(mktemp)

    curl -k -s \
      --tlsv1.3 --curves "$CURVE" \
      --cert "$CERT_PATH/client.crt" \
      --key  "$CERT_PATH/client.key" \
      -o "$TMP_BODY" \
      -w "%{time_appconnect},%{time_total}" \
      "$TOKEN_URL" \
      -d grant_type=refresh_token \
      -d "refresh_token=$CURRENT_RT" \
      -d client_id="$CLIENT_ID" \
      -d "client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
      -d "client_assertion=$ASSERTION" > "$TMP_TIME"

    LINE=$(cat "$TMP_TIME")
    BODY=$(cat "$TMP_BODY")

    # Rotate RT
    NEW_RT=$(echo "$BODY" | python -c \
      "import sys,json
try:
  print(json.load(sys.stdin).get('refresh_token',''))
except:
  print('')" 2>/dev/null || echo "")

    if [[ -n "$NEW_RT" ]]; then
      CURRENT_RT="$NEW_RT"
      REFRESH_TOKEN="$CURRENT_RT"
    else
      echo "  [WARN] run $i: rotation failed — $BODY"
    fi

    echo "$i,$LINE" >> "$OUT"
    rm -f "$TMP_BODY" "$TMP_TIME"
    [[ $((i % 10)) -eq 0 ]] && echo "  [$MODE] $i/$RUNS done"
  done
  echo "  Saved: $OUT"
done

echo ""
echo "========================================="
echo " All modes complete. CSVs in $OUT_DIR"
echo "========================================="
