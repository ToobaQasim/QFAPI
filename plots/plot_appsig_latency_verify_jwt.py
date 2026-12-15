import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

FILES = {
    "ES256":   "baseline_es256_100runs.csv",
    "MLDSA44": "pqc_mldsa44_100runs.csv",
    "MLDSA65": "pqc_mldsa65_100runs.csv",
    "MLDSA87": "pqc_mldsa87_100runs.csv",
}

def load_and_filter(fn: str) -> pd.DataFrame:
    df = pd.read_csv(fn)
    # keep only successful requests
    df = df[df["http_code"] == 200].copy()
    # numeric cleanup
    df["total_sec"] = pd.to_numeric(df["total_sec"], errors="coerce")
    if "verify_ms" in df.columns:
        df["verify_ms"] = pd.to_numeric(df["verify_ms"], errors="coerce")
    df["jwt_bytes"] = pd.to_numeric(df["jwt_bytes"], errors="coerce")
    return df.dropna(subset=["total_sec", "jwt_bytes"])

rows = []
for mode, fn in FILES.items():
    df = load_and_filter(fn)
    rows.append({
        "mode": mode,
        "n": len(df),
        "total_mean_s": df["total_sec"].mean(),
        "total_std_s": df["total_sec"].std(ddof=1),
        "verify_mean_ms": (df["verify_ms"].mean() if "verify_ms" in df.columns else 0.0),
        "jwt_mean_bytes": df["jwt_bytes"].mean(),
    })

res = pd.DataFrame(rows)

# Compute % increase vs ES256 baseline (latency + jwt size)
base_total = float(res.loc[res["mode"] == "ES256", "total_mean_s"].iloc[0])
base_jwt   = float(res.loc[res["mode"] == "ES256", "jwt_mean_bytes"].iloc[0])

res["latency_increase_%"] = (res["total_mean_s"] / base_total - 1.0) * 100.0
res["jwt_increase_%"]     = (res["jwt_mean_bytes"] / base_jwt - 1.0) * 100.0

# Print a compact summary for the paper
print("\n=== Application-layer signature results (100 runs) ===")
print(res[["mode","n","total_mean_s","total_std_s","verify_mean_ms","jwt_mean_bytes","latency_increase_%","jwt_increase_%"]]
      .to_string(index=False, float_format=lambda x: f"{x:.3f}"))

# ---- Figure: Latency bars + verify line + JWT size bars ----
# We’ll make a single figure with two panels stacked (still “one figure” in paper).
order = ["ES256","MLDSA44","MLDSA65","MLDSA87"]
res = res.set_index("mode").loc[order].reset_index()
x = np.arange(len(res))

fig = plt.figure(figsize=(8.2, 6.4))

# Panel A: total latency (bars) + verify time (line on right axis)
ax1 = fig.add_subplot(2, 1, 1)
ax1.bar(x, res["total_mean_s"], edgecolor="black", linewidth=1)
ax1.errorbar(x, res["total_mean_s"], yerr=res["total_std_s"], fmt="none",
             ecolor="black", capsize=4, elinewidth=1.2, zorder=5)
ax1.set_xticks(x)
ax1.set_xticklabels(res["mode"])
ax1.set_ylabel("Refresh request time (s)")
ax1.grid(axis="y", linestyle="--", alpha=0.6)

ax1b = ax1.twinx()
ax1b.plot(x, res["verify_mean_ms"], marker="o", linewidth=2)
ax1b.set_ylabel("Proxy verify time (ms)")

ax1.set_title("Application-layer signature overhead at the token endpoint")

# Panel B: JWT size (bars)
ax2 = fig.add_subplot(2, 1, 2)
ax2.bar(x, res["jwt_mean_bytes"], edgecolor="black", linewidth=1)
ax2.set_xticks(x)
ax2.set_xticklabels(res["mode"])
ax2.set_ylabel("client_assertion size (bytes)")
ax2.grid(axis="y", linestyle="--", alpha=0.6)

plt.tight_layout()
plt.savefig("app_sig_latency_verify_jwt.png", dpi=300)
plt.savefig("app_sig_latency_verify_jwt.pdf")
print("\nSaved: app_sig_latency_verify_jwt.png and app_sig_latency_verify_jwt.pdf")
