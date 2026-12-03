# Q-FAPI: A Quantum-Secure Financial-grade API Architecture for Open Banking

This repository contains the implementation, experimental scripts and results for **Q-FAPI**, a quantum-secure Open Banking framework that integrates post-quantum cryptography (PQC) across all layers of a FAPI 2.0 authorization workflow.

## Overview

Q-FAPI evaluates the impact of replacing classical cryptography with post-quantum alternatives (ML-KEM, ML-DSA) in a production-grade FAPI 2.0 deployment. The framework introduces a **session-anchored dual-signature scheme** that provides quantum-safe integrity for all FAPI tokens while keeping per-token overhead near classical levels.

### Key Contributions

1. **Production-grade quantum-secure FAPI 2.0 framework** integrating ML-KEM (key exchange) and ML-DSA (signatures) across transport and application layers
2. **Session-anchored dual-signature scheme** — one ML-DSA signature per session, ES256 per token with HMAC-SHA256 binding, achieving 85–92% token size reduction vs full ML-DSA signing
3. **End-to-end performance evaluation** across TLS handshake, mTLS authentication, and JWT signing under controlled network conditions
4. **PQC migration cost model** quantifying overhead across all protocol layers
5. **Security analysis** under a quantum adversary model

## Testbed

| Component | Version | Notes |
|-----------|---------|-------|
| Host | HP ZBook Studio G5, Intel Xeon E-2176M 2.70 GHz, 32 GB RAM | |
| VM | VMware Linux, 4 vCPUs, 16 GB RAM, kernel 6.8.0-90-generic | Ubuntu |
| OpenSSL | 3.6.0 (OQS-enabled) | ML-KEM + ML-DSA in default provider |
| NGINX | 1.24.0 | Compiled against OQS OpenSSL, TLS termination |
| Authorization Server | Authlete Java OAuth Server on Jetty, OpenJDK 21.0.9 | FAPI 2.0 profile |
| liboqs | 0.16.0 | For session-anchoring benchmarks |
| Client | curl linked against OQS OpenSSL | TLS 1.3 with PQC key exchange |

## Repository Structure

```
Q-FAPI/
├── testbed/                    # Testbed configuration
│   ├── nginx/                  # NGINX PQC TLS configuration
│   ├── certs/                  # Certificate generation scripts
│   ├── authlete/               # Authlete setup and FAPI flow instructions
│   └── proxy/                  # PQC JWT verification proxy
├── experiments/                # Benchmark scripts
│   ├── tls_handshake/          # TLS key exchange benchmarks
│   ├── mtls/                   # mTLS authentication benchmarks
│   ├── jwt_signing/            # Application-layer JWT signing benchmarks
│   ├── session_anchoring/      # Session-anchored scheme implementation and benchmarks
│   └── cert_compression/       # RFC 8879 certificate compression measurements
└── results/                    # Processed results and LaTeX tables
```

## Session-Anchored Dual-Signature Scheme

The session-anchored scheme separates the post-quantum signing cost from individual token issuance:

1. **Session Anchor (Step 1):** The authorization server creates an ML-DSA-signed JWT containing the session identifier, client identifier, subject and public key thumbprint. This is the single ML-DSA signature for the entire session.

2. **Token Issuance (Step 2):** Each subsequent token (access, ID, refresh) is signed with ES256 and carries two private claims:
   - `qfapi_anchor_hash`: SHA-256 hash of the session anchor
   - `qfapi_token_binding`: HMAC-SHA256 computed over the token hash using an anchor-derived key

3. **Verification (Step 3):** Two paths are supported:
   - *Classical path:* Verifies only the ES256 signature (no changes to existing resource servers)
   - *Quantum-safe path:* Additionally verifies the ML-DSA anchor and validates the binding claims

### Results (100 runs, 10 tokens/session)

| Configuration | Sign Time (ms/token) | Token Size (B) | Size Reduction | Session BW (KB) |
|--------------|---------------------|----------------|----------------|-----------------|
| ES256 (classical) | 0.30±0.22 | 323 | — | 3.2 |
| Full ML-DSA-44 | 0.38±0.26 | 3,470 | — | 34.7 |
| Full ML-DSA-65 | 1.28±0.57 | 4,655 | — | 46.6 |
| Full ML-DSA-87 | 1.15±0.83 | 6,413 | — | 64.1 |
| Anchored-44 | 0.30±0.22† | 502 | 85.5% | 8.5 |
| Anchored-65 | 0.30±0.22† | 502 | 89.2% | 9.7 |
| Anchored-87 | 0.30±0.22† | 502 | 92.2% | 11.4 |

†Per-token signing uses ES256; ML-DSA anchor signed once per session.

## Architecture

The Q-FAPI testbed consists of five components arranged in a reverse-proxy architecture:

```
curl (PQC TLS 1.3) → NGINX (TLS termination) → Verification Proxy → Jetty AS (HTTP) → Authlete SaaS
```

1. **Authlete SaaS** — Cloud-hosted OAuth 2.0 / FAPI 2.0 backend that handles authorization, token issuance and refresh. You must create a free Authlete developer account, create an organisation and a service, then register a **confidential client** configured for the FAPI 2.0 security profile. The resulting `client_id` is embedded in the JWT client assertions used throughout the experiments.

2. **Java Jetty Authorization Server** (`java-oauth-server/`) — Authlete's open-source reference implementation. It exposes the authorization and token endpoints over HTTP (localhost:8080) and delegates all OAuth logic to the Authlete SaaS API.

3. **NGINX 1.24.0** (PQC-compiled, `/opt/nginx-pqc/`) — The TLS termination layer, compiled against OQS-enabled OpenSSL 3.6.0. Handles ML-KEM key exchange and ML-DSA certificate authentication on the external boundary. The connection between NGINX and Jetty is plaintext HTTP on the loopback interface (standard reverse-proxy deployment). Token endpoint with mTLS is on port 8443.

4. **PQC Verification Proxy** — A lightweight component between NGINX and Jetty that validates ML-DSA-signed JWT client assertions and forwards equivalent ES256 assertions to Authlete, which does not support PQC signing natively.

5. **curl client** — Linked against OQS-enabled OpenSSL (`/opt/openssl-3.6-pqc/`), enabling selection of PQC TLS 1.3 key exchange groups (X25519, hybrid X25519+ML-KEM-768, pure ML-KEM-512/768/1024).

### Client Authentication Flow

Client authentication uses a signed JWT assertion (`private_key_jwt` method):

```bash
# Generate ML-DSA-signed client assertion (embeds client_id from Authlete registration)
ASSERTION=$(python3 make_assertion.py)

# Token request with mTLS and PQC client assertion
curl -k \
  --cert certs/mldsa65/client.crt \
  --key certs/mldsa65/client.key \
  -d "grant_type=authorization_code" \
  -d "code=${CODE}" \
  -d "redirect_uri=https://oidcdebugger.com/debug" \
  -d "code_verifier=${CODE_VERIFIER}" \
  -d "client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer" \
  -d "client_assertion=${ASSERTION}" \
  https://localhost:8443/api/token
```

### Environment Setup

Required each time a new terminal is opened:

```bash
export LD_LIBRARY_PATH=/opt/openssl-3.6-pqc/lib64:/opt/openssl-3.6-pqc/lib:$LD_LIBRARY_PATH
export PATH=/opt/openssl-3.6-pqc/bin:$PATH
hash -r
openssl version  # Should show OpenSSL 3.6.0
```

### Certificate Structure

Certificates are organised by algorithm under `testbed/certs/`:

```
certs/
├── classical/          # ECDSA P-256 (baseline)
│   ├── ca.key, ca.crt
│   ├── nginx_server.key, nginx_server.crt
│   └── client.key, client.crt
├── mldsa44/            # ML-DSA-44
├── mldsa65/            # ML-DSA-65 (recommended)
└── mldsa87/            # ML-DSA-87
```

## Reproducing the Experiments

### Prerequisites

- Ubuntu 22.04+ VM (recommended: 4 vCPUs, 16 GB RAM)
- OpenSSL 3.6.0 compiled with OQS provider
- NGINX 1.24.0 compiled against OQS OpenSSL
- Python 3.10+ with `liboqs-python`, `PyJWT`, `cryptography`
- Authlete developer account (free tier available at [authlete.com](https://www.authlete.com/))

### Setup

1. **Build OQS-enabled OpenSSL:**
   ```bash
   # See testbed/README.md for detailed build instructions
   ```

2. **Configure NGINX for PQC TLS:**
   ```bash
   cp testbed/nginx/nginx.conf /opt/nginx-pqc/conf/
   /opt/nginx-pqc/sbin/nginx
   ```

3. **Set up Authlete and the authorization server:**
   - Create an Authlete account and organisation at [authlete.com](https://www.authlete.com/)
   - Create a service with FAPI 2.0 security profile enabled
   - Register a confidential client (note the `client_id` for use in `make_assertion.py`)
   - Start the Jetty authorization server:
     ```bash
     cd java-oauth-server && mvn jetty:run
     ```
   - See `testbed/authlete/setup_instructions.md` for detailed steps

4. **Generate PQC certificates:**
   ```bash
   cd testbed/certs/
   bash generate_certs.sh
   ```

### Running Benchmarks

**TLS Handshake and mTLS Benchmarks:**

```bash
cd experiments/mtls/

# Latency benchmark (N=500 refresh-token requests per algorithm)
bash bench_mtls_all_modes.sh

# Bandwidth benchmark
bash bench_mtls_bandwidth_v2.sh

# Generate plots
python3 plot_latency.py
python3 plot_bandwidth.py
python3 plot_cpu.py
```

**Session-Anchoring Benchmarks:**

```bash
cd experiments/session_anchoring/

# Generate keys
python3 generate_anchor.py --mode keygen

# Run full demo (keygen + anchor + tokens + verify)
python3 generate_anchor.py --mode full-demo

# Run benchmarks (100 runs, 10 tokens/session, all ML-DSA variants)
python3 bench_session_anchored_v2.py

# Analyse results
python3 analyse_results.py
```

## Cryptographic Algorithms

| Layer | Classical | Post-Quantum |
|-------|-----------|-------------|
| TLS Key Exchange | X25519 | ML-KEM-512/768/1024, X25519+ML-KEM-768 (hybrid) |
| mTLS Client Auth | ECDSA P-256 | ML-DSA-44/65/87 |
| JWT Signing | ES256 | ML-DSA-44/65/87 (full) or ES256+anchor (session-anchored) |

## Citation

If you use this work, please cite:

```bibtex
@article{qasim2026qfapi,
  title={Q-FAPI: A Quantum-Secure Financial-grade API Architecture for Open Banking},
  author={Qasim, Tooba and Rajarajan, Muttukrishnan and Ruj, Sushmita and Biswas, Sujit},
  journal={IEEE Transactions on Emerging Topics in Computing},
  year={2026}
}
```

## License

This project is provided for academic research purposes. See [LICENSE](LICENSE) for details.
