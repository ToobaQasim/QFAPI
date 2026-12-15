#!/usr/bin/env bash
set -euo pipefail
export LD_LIBRARY_PATH=/opt/openssl-3.6-pqc/lib64:/opt/openssl-3.6-pqc/lib:${LD_LIBRARY_PATH:-}
export PATH=/opt/openssl-3.6-pqc/bin:$PATH

CERTS_DIR="certs"
OUT_DIR="csv"
NGINX_CONF="/opt/nginx-pqc/conf/nginx.conf"
NGINX_BIN="/opt/nginx-pqc/sbin/nginx"
CURVE_LINE=47
TOKEN_URL="https://localhost:8444/api/token"
CLIENT_ID="${FAPI_CLIENT_ID:-YOUR_CLIENT_ID}"
MAKE_ASSERTION="./make_assertion.py"
PCAP_DIR="pcap"
PYTHON="${FAPI_PYTHON:-python}"
mkdir -p "$PCAP_DIR" "$OUT_DIR"

declare -A CERT_DIRS=([classical]="classical" [mldsa44]="mldsa44" [mldsa65]="ml-dsa-65" [mldsa87]="mldsa87")
declare -A TLS_CURVES=([classical]="X25519" [mldsa44]="MLKEM768" [mldsa65]="MLKEM768" [mldsa87]="MLKEM768")
declare -A NGINX_CURVES=([classical]="X25519:secp256r1" [mldsa44]="MLKEM768" [mldsa65]="MLKEM768" [mldsa87]="MLKEM768")
MODES=("classical" "mldsa44" "mldsa65" "mldsa87")

declare -A REFRESH_TOKENS=(
  [classical]="${1:-SKIP}"
  [mldsa44]="${2:-SKIP}"
  [mldsa65]="${3:-SKIP}"
  [mldsa87]="${4:-SKIP}"
)

echo "mode,handshake_bytes,total_bytes" > "$OUT_DIR/bandwidth.csv"

for MODE in "${MODES[@]}"; do
  CERT_PATH="$CERTS_DIR/${CERT_DIRS[$MODE]}"
  CURVE="${TLS_CURVES[$MODE]}"
  NGINX_CURVE="${NGINX_CURVES[$MODE]}"
  PCAP="$PCAP_DIR/${MODE}_bw.pcap"
  RT="${REFRESH_TOKENS[$MODE]}"

  echo ""
  echo "=== $MODE ==="

  if [[ -z "$RT" || "$RT" == "SKIP" ]]; then
    echo "  Skipping $MODE"
    continue
  fi

  sed -i "s|ssl_certificate /home.*nginx_server.crt;|ssl_certificate $CERT_PATH/nginx_server.crt;|" "$NGINX_CONF"
  sed -i "s|ssl_certificate_key /home.*nginx_server.key;|ssl_certificate_key $CERT_PATH/nginx_server.key;|" "$NGINX_CONF"
  sed -i "s|ssl_client_certificate /home.*ca.crt;|ssl_client_certificate $CERT_PATH/ca.crt;|" "$NGINX_CONF"
  sed -i "${CURVE_LINE}s/.*/        ssl_ecdh_curve ${NGINX_CURVE};/" "$NGINX_CONF"
  "$NGINX_BIN" -s reload
  sleep 2
  echo "  [nginx] reloaded | curve=$NGINX_CURVE"

  rm -f "$PCAP"
  tcpdump -i lo -w "$PCAP" port 8444 &
  TCPDUMP_PID=$!
  sleep 0.5

  ASSERTION=$("$PYTHON" "$MAKE_ASSERTION" token "$TOKEN_URL")
  curl -k -s -o /dev/null \
    --tlsv1.3 --curves "$CURVE" \
    --cert "$CERT_PATH/client.crt" \
    --key  "$CERT_PATH/client.key" \
    "$TOKEN_URL" \
    -d grant_type=refresh_token \
    -d "refresh_token=$RT" \
    -d client_id="$CLIENT_ID" \
    -d "client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
    -d "client_assertion=$ASSERTION"

  sleep 0.5
  kill $TCPDUMP_PID 2>/dev/null
  wait $TCPDUMP_PID 2>/dev/null
  sleep 0.5

  HANDSHAKE=$(tshark -r "$PCAP" -Y "tls.handshake" -T fields -e frame.len 2>/dev/null | awk '{s+=$1} END {print s+0}')
  TOTAL=$(tshark -r "$PCAP" -T fields -e frame.len 2>/dev/null | awk '{s+=$1} END {print s+0}')

  echo "  handshake_bytes=$HANDSHAKE  total_bytes=$TOTAL"
  echo "$MODE,$HANDSHAKE,$TOTAL" >> "$OUT_DIR/bandwidth.csv"
done

echo ""
echo "=== RESULTS ==="
cat "$OUT_DIR/bandwidth.csv"
