# Authlete Setup Instructions for Q-FAPI

This guide explains how to set up the Authlete authorization server backend used in the Q-FAPI testbed.

## Overview

Q-FAPI uses [Authlete](https://www.authlete.com/) as the OAuth 2.0 / FAPI 2.0 backend. Authlete is a cloud-hosted authorization engine that handles token issuance, client management and FAPI 2.0 compliance. The on-premise component is Authlete's open-source **Java OAuth Server**, which runs on Jetty and exposes the authorization and token endpoints over HTTP.

## Step 1: Create an Authlete Account

1. Go to [https://www.authlete.com/](https://www.authlete.com/) and sign up for a free developer account.
2. Log in to the Authlete management console at [https://so.authlete.com/](https://so.authlete.com/).
3. Create an **organisation** (any name, e.g. `OpenBanking-PQC`).
4. Create a **service** within the organisation. Note down the **Service API Key** and **Service API Secret** — these are needed by the Java OAuth Server.

## Step 2: Configure FAPI 2.0 Security Profile

In the Authlete management console, configure the service for FAPI 2.0:

1. Navigate to your service settings.
2. Under **Authorization**, enable:
   - Pushed Authorization Requests (PAR)
   - JWT-Secured Authorization Requests (JAR)
   - PKCE (required for FAPI 2.0)
3. Under **Token**, enable:
   - mTLS certificate-bound access tokens
   - `private_key_jwt` client authentication
4. Under **Security**, set the FAPI profile to **FAPI 2.0 Security Profile**.

## Step 3: Register a Confidential Client

Create a client in the Authlete console with these settings:

| Setting | Value |
|---------|-------|
| Client Type | Confidential |
| Client Authentication | `private_key_jwt` |
| Token Endpoint Auth Signing Algorithm | ES256 (classical) or as needed |
| Redirect URI | `https://oidcdebugger.com/debug` |
| Grant Types | `authorization_code`, `refresh_token` |
| Response Types | `code` |
| PKCE | S256 (required) |
| TLS Client Certificate Bound Access Tokens | Enabled |

After registration, note the **`client_id`** — this is used in the benchmark scripts via the `FAPI_CLIENT_ID` environment variable.

## Step 4: Set Up the Java OAuth Server

The Java OAuth Server is Authlete's open-source reference implementation that acts as the authorization and token endpoint.

1. Clone the repository:
   ```bash
   git clone https://github.com/authlete/java-oauth-server.git
   cd java-oauth-server
   ```

2. Configure the Authlete API credentials. Create or edit `authlete.properties`:
   ```properties
   base_url = https://api.authlete.com
   service.api_key = YOUR_SERVICE_API_KEY
   service.api_secret = YOUR_SERVICE_API_SECRET
   ```

3. Build and start the server:
   ```bash
   mvn jetty:run
   ```
   The server starts on `http://localhost:8080` by default.

4. Verify it is running:
   ```bash
   curl http://localhost:8080/.well-known/openid-configuration
   ```

## Step 5: Obtain an Authorization Code

FAPI 2.0 requires an authorization code obtained through the browser-based flow. This is a one-time manual step:

1. Open a browser and navigate to the authorization endpoint:
   ```
   https://localhost:8443/api/authorization?
     response_type=code&
     client_id=YOUR_CLIENT_ID&
     redirect_uri=https://oidcdebugger.com/debug&
     scope=openid&
     code_challenge=YOUR_CODE_CHALLENGE&
     code_challenge_method=S256&
     state=YOUR_STATE&
     nonce=YOUR_NONCE
   ```

2. Log in with the test credentials (default: `john` / `john`).

3. Grant consent. The browser redirects to `oidcdebugger.com` with the authorization code in the URL.

4. Use the code in the token request to obtain access and refresh tokens. The refresh token can then be used repeatedly for the benchmark scripts.

## Step 6: Configure Environment Variables

Set the following environment variables before running the benchmark scripts:

```bash
export FAPI_CLIENT_ID="your_client_id_from_step_3"
export FAPI_REFRESH_TOKEN="your_refresh_token_from_step_5"
```

## Step 7: Connect NGINX

NGINX sits in front of the Java OAuth Server as a TLS termination reverse proxy:

```
curl (PQC TLS 1.3) → NGINX :8443/:8444/:8445 → Jetty :8080 (HTTP)
```

1. Copy the NGINX configuration:
   ```bash
   cp config/nginx.conf /opt/nginx-pqc/conf/
   ```

2. Generate PQC certificates (if not already done):
   ```bash
   cd certs/
   bash generate_certs.sh
   ```

3. Start NGINX:
   ```bash
   /opt/nginx-pqc/sbin/nginx
   ```

4. Verify the PQC TLS connection:
   ```bash
   curl -k --cert certs/classical/client.crt --key certs/classical/client.key \
     https://localhost:8443/api/token
   ```

## Notes

- The Authlete free tier is sufficient for running all experiments.
- The Java OAuth Server communicates with the Authlete SaaS API over HTTPS. It does not store tokens or client data locally.
- Refresh tokens obtained in Step 5 remain valid until explicitly revoked, so a single authorization flow is sufficient for all benchmark runs.
- The PQC verification proxy (`scripts/pqc_verify_proxy.py`) sits between NGINX and Jetty to translate ML-DSA-signed client assertions into ES256 assertions that Authlete can verify.
