#!/usr/bin/env python3
"""
Q-FAPI Session-Anchored Benchmark v2 (using liboqs-python)

Uses liboqs Python bindings directly instead of shelling out to openssl,
giving clean crypto-only timings without subprocess/temp-file overhead.

Runs 100 iterations of three configurations:
  Config A: Full ML-DSA signing per token (baseline PQC)
  Config B: ES256 only (baseline classical)
  Config C: Session-anchored (1 ML-DSA anchor + ES256 per token + HMAC binding)


Install:
    pip3 install liboqs-python pyjwt cryptography --break-system-packages

Usage:
    python3 bench_session_anchored_v2.py [--runs 100] [--tokens-per-session 10]
"""

import argparse
import base64
import csv
import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone, timedelta

# --- Configuration ---
RESULTS_DIR = os.path.expanduser("~/qfapi_session_anchor/results")

# ML-DSA variants to benchmark
ML_DSA_VARIANTS = ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87"]


def ensure_dirs():
    os.makedirs(RESULTS_DIR, exist_ok=True)


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


# ============================================================
# Config A: Full ML-DSA per token (using liboqs)
# ============================================================
def bench_full_mldsa(signer_alg: str, n_tokens: int) -> dict:
    """Sign n_tokens tokens each with ML-DSA. Return total time and sizes."""
    import oqs

    # Generate fresh keys for this run
    signer = oqs.Signature(signer_alg)
    public_key = signer.generate_keypair()

    now = datetime.now(timezone.utc)
    total_sign_ms = 0.0
    total_size = 0

    for i in range(n_tokens):
        payload = {
            "iss": "https://as.example.com",
            "sub": "user-12345",
            "aud": "s6BhdRkqt3",
            "jti": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        }
        header = {"alg": signer_alg, "typ": "JWT"}
        header_b64 = b64url_encode(json.dumps(header, separators=(",", ":")).encode())
        payload_b64 = b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
        signing_input = f"{header_b64}.{payload_b64}".encode()

        t0 = time.perf_counter_ns()
        signature = signer.sign(signing_input)
        t1 = time.perf_counter_ns()

        sig_b64 = b64url_encode(signature)
        token_jwt = f"{header_b64}.{payload_b64}.{sig_b64}"

        total_sign_ms += (t1 - t0) / 1_000_000
        total_size += len(token_jwt)

    return {
        "total_sign_ms": total_sign_ms,
        "avg_sign_ms": total_sign_ms / n_tokens,
        "total_size_bytes": total_size,
        "avg_size_bytes": total_size / n_tokens,
    }


# ============================================================
# Config B: ES256 only (classical baseline)
# ============================================================
def bench_es256_only(es256_key, n_tokens: int) -> dict:
    """Sign n_tokens tokens each with ES256."""
    import jwt as pyjwt

    now = datetime.now(timezone.utc)
    total_sign_ms = 0.0
    total_size = 0

    for i in range(n_tokens):
        payload = {
            "iss": "https://as.example.com",
            "sub": "user-12345",
            "aud": "s6BhdRkqt3",
            "jti": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        }

        t0 = time.perf_counter_ns()
        token_jwt = pyjwt.encode(payload, es256_key, algorithm="ES256")
        t1 = time.perf_counter_ns()

        total_sign_ms += (t1 - t0) / 1_000_000
        total_size += len(token_jwt)

    return {
        "total_sign_ms": total_sign_ms,
        "avg_sign_ms": total_sign_ms / n_tokens,
        "total_size_bytes": total_size,
        "avg_size_bytes": total_size / n_tokens,
    }


# ============================================================
# Config C: Session-anchored (1 ML-DSA + N ES256 + HMAC)
# ============================================================
def bench_session_anchored(signer_alg: str, es256_key,
                           n_tokens: int) -> dict:
    """
    1 ML-DSA anchor + n_tokens ES256 tokens with HMAC binding.
    Reports anchor time separately from per-token time.
    """
    import oqs
    import jwt as pyjwt

    # Generate fresh ML-DSA keys for this run
    signer = oqs.Signature(signer_alg)
    public_key = signer.generate_keypair()

    now = datetime.now(timezone.utc)

    # --- Step 1: Create ML-DSA anchor ---
    anchor_payload = {
        "type": "qfapi_session_anchor",
        "session_id": str(uuid.uuid4()),
        "client_id": "s6BhdRkqt3",
        "sub": "user-12345",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    header = {"alg": signer_alg, "typ": "JWT"}
    header_b64 = b64url_encode(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = b64url_encode(json.dumps(anchor_payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode()

    t0 = time.perf_counter_ns()
    anchor_sig = signer.sign(signing_input)
    t1 = time.perf_counter_ns()
    anchor_sign_ms = (t1 - t0) / 1_000_000

    sig_b64 = b64url_encode(anchor_sig)
    anchor_jwt = f"{header_b64}.{payload_b64}.{sig_b64}"
    anchor_size = len(anchor_jwt)

    # Derive binding key and anchor hash
    anchor_hash = b64url_encode(hashlib.sha256(anchor_jwt.encode()).digest())
    binding_key = hashlib.sha256(anchor_sig).digest()

    # --- Step 2: Issue N bound ES256 tokens ---
    total_token_sign_ms = 0.0
    total_token_size = 0

    for i in range(n_tokens):
        token_payload = {
            "iss": "https://as.example.com",
            "sub": "user-12345",
            "aud": "s6BhdRkqt3",
            "jti": str(uuid.uuid4()),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "qfapi_anchor_hash": anchor_hash,
        }

        # Compute HMAC binding
        token_content = json.dumps(token_payload, separators=(",", ":")).encode()
        token_hash = hashlib.sha256(token_content).digest()
        token_binding = b64url_encode(
            hmac.new(binding_key, token_hash, hashlib.sha256).digest()
        )
        token_payload["qfapi_token_binding"] = token_binding

        t0 = time.perf_counter_ns()
        token_jwt = pyjwt.encode(token_payload, es256_key, algorithm="ES256")
        t1 = time.perf_counter_ns()

        total_token_sign_ms += (t1 - t0) / 1_000_000
        total_token_size += len(token_jwt)

    return {
        "anchor_sign_ms": anchor_sign_ms,
        "anchor_size_bytes": anchor_size,
        "total_token_sign_ms": total_token_sign_ms,
        "avg_token_sign_ms": total_token_sign_ms / n_tokens,
        "total_session_ms": anchor_sign_ms + total_token_sign_ms,
        "amortized_per_token_ms": (anchor_sign_ms + total_token_sign_ms) / n_tokens,
        "total_token_size_bytes": total_token_size,
        "avg_token_size_bytes": total_token_size / n_tokens,
    }


# ============================================================
# Main benchmark loop
# ============================================================
def run_benchmark(n_runs: int, n_tokens: int):
    ensure_dirs()

    # Check liboqs is available
    try:
        import oqs
        print(f"liboqs version: {oqs.oqs_version()}")
        print(f"Available ML-DSA variants: ", end="")
        avail = [s for s in oqs.get_enabled_sig_mechanisms() if "ML-DSA" in s or "Dilithium" in s]
        print(", ".join(avail) if avail else "checking...")
    except ImportError:
        print("ERROR: liboqs-python not installed.")
        print("Install: pip3 install liboqs-python --break-system-packages")
        sys.exit(1)

    # Generate ES256 key (once, reused across all runs)
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import (
        Encoding, PrivateFormat, NoEncryption
    )
    es256_private = ec.generate_private_key(ec.SECP256R1())

    for mldsa_alg in ML_DSA_VARIANTS:
        # Check if this variant is available in liboqs
        if mldsa_alg not in oqs.get_enabled_sig_mechanisms():
            # Try alternative names
            alt_names = {
                "ML-DSA-44": ["Dilithium2", "MLDSA44"],
                "ML-DSA-65": ["Dilithium3", "MLDSA65"],
                "ML-DSA-87": ["Dilithium5", "MLDSA87"],
            }
            found = False
            for alt in alt_names.get(mldsa_alg, []):
                if alt in oqs.get_enabled_sig_mechanisms():
                    print(f"  Using '{alt}' for {mldsa_alg}")
                    actual_alg = alt
                    found = True
                    break
            if not found:
                print(f"  SKIP: {mldsa_alg} not available in liboqs")
                continue
        else:
            actual_alg = mldsa_alg

        print(f"\n{'='*60}")
        print(f"Benchmarking with {mldsa_alg} (liboqs: {actual_alg}), "
              f"{n_runs} runs, {n_tokens} tokens/session")
        print(f"{'='*60}")

        alg_tag = mldsa_alg.lower().replace("-", "")

        # CSV files
        csv_a = os.path.join(RESULTS_DIR, f"config_a_full_{alg_tag}_{n_runs}runs.csv")
        csv_b = os.path.join(RESULTS_DIR, f"config_b_es256_{n_runs}runs.csv")
        csv_c = os.path.join(RESULTS_DIR, f"config_c_anchored_{alg_tag}_{n_runs}runs.csv")

        # --- Config A: Full ML-DSA ---
        print(f"\n[Config A] Full {mldsa_alg} per token...")
        with open(csv_a, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["run", "total_sign_ms", "avg_sign_ms_per_token",
                             "total_size_bytes", "avg_size_bytes_per_token"])
            for run in range(1, n_runs + 1):
                r = bench_full_mldsa(actual_alg, n_tokens)
                writer.writerow([run, f"{r['total_sign_ms']:.3f}",
                                 f"{r['avg_sign_ms']:.3f}",
                                 r["total_size_bytes"],
                                 f"{r['avg_size_bytes']:.0f}"])
                if run % 10 == 0:
                    print(f"  Run {run}/{n_runs} done")
        print(f"  Saved: {csv_a}")

        # --- Config B: ES256 only (run once) ---
        if mldsa_alg == ML_DSA_VARIANTS[0]:
            print(f"\n[Config B] ES256 only (classical baseline)...")
            with open(csv_b, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["run", "total_sign_ms", "avg_sign_ms_per_token",
                                 "total_size_bytes", "avg_size_bytes_per_token"])
                for run in range(1, n_runs + 1):
                    r = bench_es256_only(es256_private, n_tokens)
                    writer.writerow([run, f"{r['total_sign_ms']:.3f}",
                                     f"{r['avg_sign_ms']:.3f}",
                                     r["total_size_bytes"],
                                     f"{r['avg_size_bytes']:.0f}"])
                    if run % 10 == 0:
                        print(f"  Run {run}/{n_runs} done")
            print(f"  Saved: {csv_b}")

        # --- Config C: Session-anchored ---
        print(f"\n[Config C] Session-anchored ({mldsa_alg} anchor + ES256)...")
        with open(csv_c, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["run", "anchor_sign_ms", "anchor_size_bytes",
                             "total_token_sign_ms", "avg_token_sign_ms",
                             "total_session_ms", "amortized_per_token_ms",
                             "total_token_size_bytes", "avg_token_size_bytes"])
            for run in range(1, n_runs + 1):
                r = bench_session_anchored(actual_alg, es256_private, n_tokens)
                writer.writerow([
                    run,
                    f"{r['anchor_sign_ms']:.3f}",
                    r["anchor_size_bytes"],
                    f"{r['total_token_sign_ms']:.3f}",
                    f"{r['avg_token_sign_ms']:.3f}",
                    f"{r['total_session_ms']:.3f}",
                    f"{r['amortized_per_token_ms']:.3f}",
                    r["total_token_size_bytes"],
                    f"{r['avg_token_size_bytes']:.0f}",
                ])
                if run % 10 == 0:
                    print(f"  Run {run}/{n_runs} done")
        print(f"  Saved: {csv_c}")

    print(f"\n{'='*60}")
    print(f"All benchmarks complete. Results in: {RESULTS_DIR}")
    print(f"{'='*60}")
    print(f"\nNext: python3 analyse_results.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Q-FAPI Session-Anchored Benchmark v2 (liboqs)"
    )
    parser.add_argument("--runs", type=int, default=100,
                        help="Number of benchmark runs (default: 100)")
    parser.add_argument("--tokens-per-session", type=int, default=10,
                        help="Tokens issued per session (default: 10)")
    args = parser.parse_args()

    run_benchmark(args.runs, args.tokens_per_session)
