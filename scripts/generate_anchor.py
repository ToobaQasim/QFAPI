#!/usr/bin/env python3
"""
Q-FAPI Session Anchor Generator and Token Binder

Generates an ML-DSA-signed session anchor and issues ES256 tokens
cryptographically bound to the anchor via HMAC-SHA256.

Requires: OpenSSL 3.6.0 (OQS-enabled) at /opt/openssl-3.6-pqc/
          PyJWT, cryptography

Install deps:
    pip3 install pyjwt cryptography --break-system-packages

Usage:
    python3 generate_anchor.py --mode anchor     # Generate session anchor
    python3 generate_anchor.py --mode token      # Issue bound ES256 token
    python3 generate_anchor.py --mode verify      # Verify token + anchor chain
    python3 generate_anchor.py --mode full-demo   # Run all three steps
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone, timedelta

# --- Configuration ---
OPENSSL = "/opt/openssl-3.6-pqc/bin/openssl"
KEYS_DIR = os.path.expanduser("~/qfapi_session_anchor/keys")
ANCHORS_DIR = os.path.expanduser("~/qfapi_session_anchor/anchors")
TOKENS_DIR = os.path.expanduser("~/qfapi_session_anchor/tokens")

ML_DSA_ALG = "ML-DSA-44"  # Also test with ML-DSA-65, ML-DSA-87


def ensure_dirs():
    for d in [KEYS_DIR, ANCHORS_DIR, TOKENS_DIR]:
        os.makedirs(d, exist_ok=True)


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(s: str) -> bytes:
    padding = 4 - len(s) % 4
    if padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s)


# ============================================================
# Step 0: Key Generation
# ============================================================
def generate_keys():
    """Generate ML-DSA key pair for anchor signing and ES256 key pair for tokens."""
    ensure_dirs()

    mldsa_priv = os.path.join(KEYS_DIR, "mldsa_private.pem")
    mldsa_pub = os.path.join(KEYS_DIR, "mldsa_public.pem")
    es256_priv = os.path.join(KEYS_DIR, "es256_private.pem")
    es256_pub = os.path.join(KEYS_DIR, "es256_public.pem")

    # ML-DSA key pair
    if not os.path.exists(mldsa_priv):
        print(f"[keygen] Generating {ML_DSA_ALG} key pair...")
        subprocess.run(
            [OPENSSL, "genpkey", "-algorithm", ML_DSA_ALG,
             "-out", mldsa_priv],
            check=True, capture_output=True
        )
        subprocess.run(
            [OPENSSL, "pkey", "-in", mldsa_priv, "-pubout",
             "-out", mldsa_pub],
            check=True, capture_output=True
        )
        print(f"[keygen] {ML_DSA_ALG} keys saved to {KEYS_DIR}")
    else:
        print(f"[keygen] {ML_DSA_ALG} keys already exist, skipping.")

    # ES256 key pair
    if not os.path.exists(es256_priv):
        print("[keygen] Generating ES256 (P-256) key pair...")
        subprocess.run(
            [OPENSSL, "ecparam", "-name", "prime256v1", "-genkey",
             "-noout", "-out", es256_priv],
            check=True, capture_output=True
        )
        subprocess.run(
            [OPENSSL, "ec", "-in", es256_priv, "-pubout",
             "-out", es256_pub],
            check=True, capture_output=True
        )
        print(f"[keygen] ES256 keys saved to {KEYS_DIR}")
    else:
        print("[keygen] ES256 keys already exist, skipping.")

    return mldsa_priv, mldsa_pub, es256_priv, es256_pub


# ============================================================
# Step 1: Session Anchor (ML-DSA signed)
# ============================================================
def create_session_anchor(mldsa_priv_path: str) -> dict:
    """
    Create an ML-DSA-signed session anchor JWT.
    Returns dict with anchor JWT, anchor hash, and timing info.
    """
    session_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    # Anchor payload (what gets signed)
    anchor_payload = {
        "type": "qfapi_session_anchor",
        "session_id": session_id,
        "client_id": "s6BhdRkqt3",  # FAPI test client ID
        "sub": "user-12345",
        "cnf": {
            "x5t#S256": "hash-of-client-cert-thumbprint"
        },
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }

    # Encode header + payload
    header = {"alg": ML_DSA_ALG, "typ": "JWT"}
    header_b64 = b64url_encode(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = b64url_encode(json.dumps(anchor_payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode()

    # Sign with ML-DSA via OpenSSL (must use temp files, not stdin)
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False, suffix=".dat") as df:
        df.write(signing_input)
        data_file = df.name
    sig_out = data_file + ".sig"

    t_start = time.perf_counter_ns()
    subprocess.run(
        [OPENSSL, "pkeyutl", "-sign",
         "-inkey", mldsa_priv_path,
         "-rawin",
         "-in", data_file,
         "-out", sig_out],
        capture_output=True,
        check=True
    )
    t_end = time.perf_counter_ns()
    sign_time_ms = (t_end - t_start) / 1_000_000

    with open(sig_out, "rb") as f:
        sig_bytes = f.read()
    os.unlink(data_file)
    os.unlink(sig_out)

    signature_b64 = b64url_encode(sig_bytes)
    anchor_jwt = f"{header_b64}.{payload_b64}.{signature_b64}"

    # Compute anchor hash (SHA-256 of full anchor JWT)
    anchor_hash = hashlib.sha256(anchor_jwt.encode()).digest()
    anchor_hash_b64 = b64url_encode(anchor_hash)

    # Derive binding key from anchor signing (HKDF-like: SHA-256 of signature)
    binding_key = hashlib.sha256(sig_bytes).digest()

    # Save anchor
    anchor_file = os.path.join(ANCHORS_DIR, f"anchor_{session_id}.json")
    anchor_data = {
        "anchor_jwt": anchor_jwt,
        "anchor_hash": anchor_hash_b64,
        "binding_key_b64": b64url_encode(binding_key),
        "session_id": session_id,
        "sign_time_ms": sign_time_ms,
        "anchor_size_bytes": len(anchor_jwt),
    }
    with open(anchor_file, "w") as f:
        json.dump(anchor_data, f, indent=2)

    print(f"[anchor] Session anchor created:")
    print(f"  Session ID:    {session_id}")
    print(f"  ML-DSA sign:   {sign_time_ms:.2f} ms")
    print(f"  Anchor size:   {len(anchor_jwt)} bytes")
    print(f"  Anchor hash:   {anchor_hash_b64[:32]}...")
    print(f"  Saved to:      {anchor_file}")

    return anchor_data


# ============================================================
# Step 2: Token Issuance (ES256 + binding claims)
# ============================================================
def issue_bound_token(anchor_data: dict, es256_priv_path: str,
                      token_type: str = "access_token") -> dict:
    """
    Issue an ES256-signed token with qfapi_anchor_hash and
    qfapi_token_binding claims.
    """
    import jwt as pyjwt
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    now = datetime.now(timezone.utc)

    # Token lifetimes per type
    lifetimes = {
        "access_token": timedelta(minutes=10),
        "id_token": timedelta(hours=1),
        "refresh_token": timedelta(days=7),
    }

    token_payload = {
        "iss": "https://as.example.com",
        "sub": "user-12345",
        "aud": "s6BhdRkqt3",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int((now + lifetimes.get(token_type, timedelta(minutes=10))).timestamp()),
        "token_type": token_type,
        # --- Q-FAPI binding claims (RFC 7519 private claims) ---
        "qfapi_anchor_hash": anchor_data["anchor_hash"],
    }

    # Compute token binding: HMAC-SHA256(binding_key, SHA256(token_without_binding))
    # First create token content hash (without the binding field itself)
    token_content = json.dumps(token_payload, separators=(",", ":")).encode()
    token_hash = hashlib.sha256(token_content).digest()

    binding_key = b64url_decode(anchor_data["binding_key_b64"])
    token_binding = hmac.new(binding_key, token_hash, hashlib.sha256).digest()
    token_payload["qfapi_token_binding"] = b64url_encode(token_binding)

    # Sign with ES256
    with open(es256_priv_path, "rb") as f:
        es256_key = load_pem_private_key(f.read(), password=None)

    t_start = time.perf_counter_ns()
    token_jwt = pyjwt.encode(token_payload, es256_key, algorithm="ES256")
    t_end = time.perf_counter_ns()
    sign_time_ms = (t_end - t_start) / 1_000_000

    # Save token
    token_file = os.path.join(
        TOKENS_DIR,
        f"token_{token_type}_{token_payload['jti'][:8]}.json"
    )
    token_data = {
        "token_jwt": token_jwt,
        "token_type": token_type,
        "sign_time_ms": sign_time_ms,
        "token_size_bytes": len(token_jwt),
        "session_id": anchor_data["session_id"],
    }
    with open(token_file, "w") as f:
        json.dump(token_data, f, indent=2)

    print(f"[token]  {token_type} issued:")
    print(f"  ES256 sign:    {sign_time_ms:.2f} ms")
    print(f"  Token size:    {len(token_jwt)} bytes")
    print(f"  Binding added: ~86 chars (anchor_hash + token_binding)")
    print(f"  Saved to:      {token_file}")

    return token_data


# ============================================================
# Step 3: Verification (classical + quantum-safe paths)
# ============================================================
def verify_token(token_jwt: str, anchor_data: dict,
                 es256_pub_path: str, mldsa_pub_path: str) -> dict:
    """
    Verify token through both paths:
    - Classical: ES256 signature only
    - Quantum-safe: ES256 + anchor ML-DSA + binding chain
    """
    import jwt as pyjwt
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    results = {}

    # --- Classical path: ES256 verify only ---
    with open(es256_pub_path, "rb") as f:
        es256_pub = load_pem_public_key(f.read())

    t_start = time.perf_counter_ns()
    decoded = pyjwt.decode(
        token_jwt, es256_pub, algorithms=["ES256"],
 audience="s6BhdRkqt3",
        options={"verify_exp": False}
    )
    t_end = time.perf_counter_ns()
    classical_ms = (t_end - t_start) / 1_000_000
    results["classical_verify_ms"] = classical_ms

    # --- Quantum-safe path: verify anchor + binding ---
    t_start = time.perf_counter_ns()

    # 3a. Verify ML-DSA anchor signature
    anchor_jwt = anchor_data["anchor_jwt"]
    parts = anchor_jwt.split(".")
    anchor_signing_input = f"{parts[0]}.{parts[1]}".encode()
    anchor_sig = b64url_decode(parts[2])

    import tempfile
    with tempfile.NamedTemporaryFile(delete=False, suffix=".sig") as sf:
        sf.write(anchor_sig)
        sig_file = sf.name
    with tempfile.NamedTemporaryFile(delete=False, suffix=".dat") as df:
        df.write(anchor_signing_input)
        data_file = df.name

    verify_result = subprocess.run(
        [OPENSSL, "pkeyutl", "-verify",
         "-pubin", "-inkey", mldsa_pub_path,
         "-rawin",
         "-sigfile", sig_file,
         "-in", data_file],
        capture_output=True,
    )
    os.unlink(sig_file)
    os.unlink(data_file)

    anchor_valid = verify_result.returncode == 0

    # 3b. Check anchor hash
    computed_anchor_hash = b64url_encode(
        hashlib.sha256(anchor_jwt.encode()).digest()
    )
    anchor_hash_valid = (decoded.get("qfapi_anchor_hash") == computed_anchor_hash)

    # 3c. Check token binding
    binding_key = b64url_decode(anchor_data["binding_key_b64"])
    # Reconstruct token content without the binding claim
    token_content_payload = {k: v for k, v in decoded.items()
                            if k != "qfapi_token_binding"}
    token_content = json.dumps(token_content_payload, separators=(",", ":")).encode()
    token_hash = hashlib.sha256(token_content).digest()
    expected_binding = b64url_encode(
        hmac.new(binding_key, token_hash, hashlib.sha256).digest()
    )
    binding_valid = (decoded.get("qfapi_token_binding") == expected_binding)

    t_end = time.perf_counter_ns()
    quantum_safe_ms = (t_end - t_start) / 1_000_000
    results["quantum_safe_verify_ms"] = quantum_safe_ms
    results["anchor_sig_valid"] = anchor_valid
    results["anchor_hash_valid"] = anchor_hash_valid
    results["binding_valid"] = binding_valid
    results["all_valid"] = anchor_valid and anchor_hash_valid and binding_valid

    print(f"[verify] Verification results:")
    print(f"  Classical (ES256):     {classical_ms:.2f} ms — PASS")
    print(f"  Quantum-safe (full):   {quantum_safe_ms:.2f} ms")
    print(f"    Anchor ML-DSA sig:   {'PASS' if anchor_valid else 'FAIL'}")
    print(f"    Anchor hash match:   {'PASS' if anchor_hash_valid else 'FAIL'}")
    print(f"    Token binding:       {'PASS' if binding_valid else 'FAIL'}")
    print(f"  Overall:               {'PASS' if results['all_valid'] else 'FAIL'}")

    return results


# ============================================================
# Full demo
# ============================================================
def full_demo():
    print("=" * 60)
    print("Q-FAPI Session-Anchored Dual-Signature Demo")
    print("=" * 60)

    # Step 0: Generate keys
    mldsa_priv, mldsa_pub, es256_priv, es256_pub = generate_keys()

    print()
    # Step 1: Create session anchor
    anchor_data = create_session_anchor(mldsa_priv)

    print()
    # Step 2: Issue bound tokens
    tokens = []
    for ttype in ["access_token", "id_token", "refresh_token"]:
        td = issue_bound_token(anchor_data, es256_priv, ttype)
        tokens.append(td)
        print()

    # Step 3: Verify each token
    for td in tokens:
        verify_token(td["token_jwt"], anchor_data, es256_pub, mldsa_pub)
        print()

    # Summary
    print("=" * 60)
    print("Summary:")
    print(f"  Anchor ML-DSA sign time:  {anchor_data['sign_time_ms']:.2f} ms")
    print(f"  Anchor size:              {anchor_data['anchor_size_bytes']} bytes")
    total_token_sign = sum(t["sign_time_ms"] for t in tokens)
    print(f"  3 tokens ES256 sign time: {total_token_sign:.2f} ms")
    avg_token_size = sum(t["token_size_bytes"] for t in tokens) / len(tokens)
    print(f"  Avg token size:           {avg_token_size:.0f} bytes")
    amortized = anchor_data["sign_time_ms"] / len(tokens)
    print(f"  Amortized ML-DSA/token:   {amortized:.2f} ms")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Q-FAPI Session Anchor Tool")
    parser.add_argument("--mode", choices=["keygen", "anchor", "token",
                                           "verify", "full-demo"],
                        default="full-demo")
    args = parser.parse_args()

    if args.mode == "full-demo":
        full_demo()
    elif args.mode == "keygen":
        generate_keys()
    elif args.mode == "anchor":
        mldsa_priv, _, _, _ = generate_keys()
        create_session_anchor(mldsa_priv)
    elif args.mode == "token":
        print("Use full-demo to generate anchor + tokens together.")
    elif args.mode == "verify":
        print("Use full-demo to generate + verify together.")


if __name__ == "__main__":
    main()
