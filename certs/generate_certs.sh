#!/usr/bin/env bash
# generate_certs.sh — Generate CA, server, and client certificates
# for Q-FAPI mTLS experiments across classical and PQC algorithms.
#
# Requires: OQS-enabled OpenSSL 3.x (e.g., /opt/openssl-3.6-pqc/bin/openssl)
#
# Usage:
#   ./generate_certs.sh [OPENSSL_BIN]
#
# Example:
#   ./generate_certs.sh /opt/openssl-3.6-pqc/bin/openssl

set -euo pipefail

OPENSSL="${1:-openssl}"
DAYS=3650  # 10-year validity

CERT_BASE="certs"

# Algorithm configurations: directory_name  key_algorithm  ca_cn  signature_flag
declare -a CONFIGS=(
    "classical|ec|-pkeyopt ec_paramgen_curve:P-256|Classical-CA"
    "mldsa44|mldsa44||PQC-CA"
    "ml-dsa-65|mldsa65||PQC-CA"
    "mldsa87|mldsa87||PQC-CA"
)

for entry in "${CONFIGS[@]}"; do
    IFS='|' read -r dir_name alg extra_opts ca_cn <<< "$entry"

    out="$CERT_BASE/$dir_name"
    mkdir -p "$out"

    echo "=== Generating certs for $dir_name ($alg) ==="

    # Determine organization name
    if [[ "$dir_name" == "classical" ]]; then
        ORG="OpenBanking"
    else
        ORG="OpenBanking-PQC"
    fi

    # --- 1. CA (self-signed) ---
    if [[ "$alg" == "ec" ]]; then
        "$OPENSSL" req -x509 -new \
            -newkey "$alg" $extra_opts \
            -keyout "$out/ca.key" -out "$out/ca.crt" \
            -subj "/CN=$ca_cn/O=$ORG" \
            -days "$DAYS" -nodes 2>/dev/null
    else
        "$OPENSSL" req -x509 -new \
            -newkey "$alg" \
            -keyout "$out/ca.key" -out "$out/ca.crt" \
            -subj "/CN=$ca_cn/O=$ORG" \
            -days "$DAYS" -nodes 2>/dev/null
    fi
    echo "  CA cert:    $out/ca.crt"

    # --- 2. Server cert (CN=localhost) ---
    if [[ "$alg" == "ec" ]]; then
        "$OPENSSL" req -new \
            -newkey "$alg" $extra_opts \
            -keyout "$out/nginx_server.key" -out "$out/nginx_server.csr" \
            -subj "/CN=localhost/O=OpenBanking-Server" \
            -nodes 2>/dev/null
    else
        "$OPENSSL" req -new \
            -newkey "$alg" \
            -keyout "$out/nginx_server.key" -out "$out/nginx_server.csr" \
            -subj "/CN=localhost/O=OpenBanking-Server" \
            -nodes 2>/dev/null
    fi
    "$OPENSSL" x509 -req \
        -in "$out/nginx_server.csr" \
        -CA "$out/ca.crt" -CAkey "$out/ca.key" -CAcreateserial \
        -out "$out/nginx_server.crt" \
        -days "$DAYS" 2>/dev/null
    echo "  Server cert: $out/nginx_server.crt"

    # --- 3. Client cert (CN=fapi-client) ---
    if [[ "$alg" == "ec" ]]; then
        "$OPENSSL" req -new \
            -newkey "$alg" $extra_opts \
            -keyout "$out/client.key" -out "$out/client.csr" \
            -subj "/CN=fapi-client/O=OpenBanking-Client" \
            -nodes 2>/dev/null
    else
        "$OPENSSL" req -new \
            -newkey "$alg" \
            -keyout "$out/client.key" -out "$out/client.csr" \
            -subj "/CN=fapi-client/O=OpenBanking-Client" \
            -nodes 2>/dev/null
    fi
    "$OPENSSL" x509 -req \
        -in "$out/client.csr" \
        -CA "$out/ca.crt" -CAkey "$out/ca.key" -CAcreateserial \
        -out "$out/client.crt" \
        -days "$DAYS" 2>/dev/null
    echo "  Client cert: $out/client.crt"

    echo ""
done

echo "All certificates generated under $CERT_BASE/"
echo "Directories: classical/ mldsa44/ ml-dsa-65/ mldsa87/"
