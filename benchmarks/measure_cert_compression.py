#!/usr/bin/env python3
"""
RFC 8879 Certificate Compression Measurement
Measures zlib (RFC 8879 default) and brotli compressed sizes
for classical and PQC mTLS certificates.
"""
import zlib
import brotli
import os

CERT_DIR = os.path.join(os.path.dirname(__file__), "certs")

MODES = {
    "ECDSA P-256":  "classical",
    "ML-DSA-44":    "mldsa44",
    "ML-DSA-65":    "ml-dsa-65",
    "ML-DSA-87":    "mldsa87",
}

def compress_zlib(data):
    return len(zlib.compress(data, level=9))

def compress_brotli(data):
    return len(brotli.compress(data, quality=11))

print("=" * 90)
print(f"{'Mode':<14} {'Cert':<8} {'Original':>10} {'zlib':>10} {'zlib%':>8} {'brotli':>10} {'brotli%':>10}")
print("=" * 90)

results = {}

for label, dirname in MODES.items():
    base = os.path.join(CERT_DIR, dirname)
    for cert_name, fname in [("Server", "nginx_server.crt"), ("Client", "client.crt")]:
        path = os.path.join(base, fname)
        with open(path, "rb") as f:
            data = f.read()
        orig   = len(data)
        z_size = compress_zlib(data)
        b_size = compress_brotli(data)
        z_pct  = (1 - z_size / orig) * 100
        b_pct  = (1 - b_size / orig) * 100
        print(f"{label:<14} {cert_name:<8} {orig:>10} {z_size:>10} {z_pct:>7.1f}% {b_size:>10} {b_pct:>9.1f}%")
        results[(label, cert_name)] = {
            "orig": orig, "zlib": z_size, "brotli": b_size,
            "zlib_pct": z_pct, "brotli_pct": b_pct
        }

print("=" * 90)

# Summary: total server+client per mode
print("\nSUMMARY — Total (Server + Client) Certificate Bytes:")
print("=" * 80)
print(f"{'Mode':<14} {'Original':>12} {'zlib':>12} {'zlib%':>8} {'brotli':>12} {'brotli%':>10}")
print("=" * 80)
for label in MODES:
    s = results[(label, "Server")]
    c = results[(label, "Client")]
    orig   = s["orig"]   + c["orig"]
    z_tot  = s["zlib"]   + c["zlib"]
    b_tot  = s["brotli"] + c["brotli"]
    z_pct  = (1 - z_tot / orig) * 100
    b_pct  = (1 - b_tot / orig) * 100
    print(f"{label:<14} {orig:>12} {z_tot:>12} {z_pct:>7.1f}% {b_tot:>12} {b_pct:>9.1f}%")
print("=" * 80)

# Save CSV
csv_out = os.path.join(os.path.dirname(__file__), "csv", "cert_compression.csv")
os.makedirs(os.path.dirname(csv_out), exist_ok=True)
with open(csv_out, "w") as f:
    f.write("mode,cert,original_bytes,zlib_bytes,zlib_reduction_pct,brotli_bytes,brotli_reduction_pct\n")
    for (label, cert_name), v in results.items():
        f.write(f"{label},{cert_name},{v['orig']},{v['zlib']},{v['zlib_pct']:.1f},{v['brotli']},{v['brotli_pct']:.1f}\n")
print(f"\nCSV saved to: {csv_out}")
