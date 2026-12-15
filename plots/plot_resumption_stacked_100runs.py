import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch


plt.rcParams.update({
    "font.size": 14,
    "axes.labelsize": 16,
    "xtick.labelsize": 13,
    "ytick.labelsize": 14,
    "legend.fontsize": 14
})
# ----------------------------
# Configuration
# ----------------------------
latencies = [40, 120, 250, 350]

#COL_C_TLS   = "#C0504D"
#COL_C_REST  = "#8064A2"
#COL_H_TLS   = "#9BBB59"
#COL_H_REST  = "#66c2ff"
#COL_P_TLS   = "#F4B183"   # PQC TLS (ML-KEM-768)
#COL_P_REST  = "#FFD966"   # PQC FAPI

COL_TLS  = "#C0504D"   # red
COL_REST = "#3594cc"   # blue

EDGE_KWS = dict(edgecolor="black", linewidth=1)
YMAX = 6.0  # adjust if needed

# --- IMPORTANT: filter only resumed request ---
RESUMED_REQ = 2

def stats_from_resumption_csv(filename, req=RESUMED_REQ):
    df = pd.read_csv(filename)

    # Keep only resumed requests (req=2)
    if "req" in df.columns:
        df = df[df["req"] == req].copy()
    else:
        raise ValueError(f"{filename} has no 'req' column. Are you using the resumption CSV?")

    if len(df) == 0:
        raise ValueError(f"{filename}: no rows found for req={req}")

    tls_mean   = df["tls_sec"].mean()
    total_mean = df["total_sec"].mean()
    total_std  = df["total_sec"].std()
    return tls_mean, total_mean, total_std

# ----------------------------
# Load data
# ----------------------------
c_tls, c_total, c_std = [], [], []
h_tls, h_total, h_std = [], [], []
p_tls, p_total, p_std = [], [], []

for l in latencies:
    tls, total, std = stats_from_resumption_csv(f"classical_resumption_{l}ms_100runs.csv")
    c_tls.append(tls); c_total.append(total); c_std.append(std)

    tls, total, std = stats_from_resumption_csv(f"hybrid_resumption_{l}ms_100runs.csv")
    h_tls.append(tls); h_total.append(total); h_std.append(std)
    
    tls, total, std = stats_from_resumption_csv(f"pqc768_resumption_{l}ms_100runs.csv")
    p_tls.append(tls); p_total.append(total); p_std.append(std)


c_tls   = np.array(c_tls)
c_total = np.array(c_total)
c_std   = np.array(c_std)

h_tls   = np.array(h_tls)
h_total = np.array(h_total)
h_std   = np.array(h_std)

p_tls   = np.array(p_tls)
p_total = np.array(p_total)
p_std   = np.array(p_std)

# Non-TLS = everything except TLS handshake time_appconnect
c_rest = c_total - c_tls
h_rest = h_total - h_tls
p_rest = p_total - p_tls

# ----------------------------
# X positions (grouped by latency)
# ----------------------------
gap = 1.6
bases = np.arange(len(latencies)) * (3 + gap)

x_c = bases + 0.0
x_h = bases + 1.0
x_p = bases + 2.0

x_center = bases + 1.0
bar_w = 0.8

# ----------------------------
# Plot
# ----------------------------
fig, ax = plt.subplots(figsize=(12, 5))

# Stacked bars
ax.bar(x_c, c_tls,  bar_w, color=COL_TLS,  **EDGE_KWS)
ax.bar(x_c, c_rest, bar_w, bottom=c_tls, color=COL_REST, **EDGE_KWS)

ax.bar(x_h, h_tls,  bar_w, color=COL_TLS,  **EDGE_KWS)
ax.bar(x_h, h_rest, bar_w, bottom=h_tls, color=COL_REST, **EDGE_KWS)

ax.bar(x_p, p_tls,  bar_w, color=COL_TLS,  **EDGE_KWS)
ax.bar(x_p, p_rest, bar_w, bottom=p_tls, color=COL_REST, **EDGE_KWS)

# Error bars on TOTAL only
ax.errorbar(x_c, c_total, yerr=c_std, fmt="none",
            ecolor="black", elinewidth=1.5, capsize=4, zorder=5)
ax.errorbar(x_h, h_total, yerr=h_std, fmt="none",
            ecolor="black", elinewidth=1.5, capsize=4, zorder=5)
ax.errorbar(x_p, p_total, yerr=p_std, fmt="none",
            ecolor="black", elinewidth=1.5, capsize=4, zorder=5)

ax.set_ylim(0, YMAX)
ax.set_yticks(np.arange(0, YMAX + 1, 1))
ax.set_ylabel("Time (seconds)", fontsize=20)

# Labels under each bar
bar_positions = np.r_[np.column_stack([x_c, x_h, x_p]).ravel()]
bar_labels = ["C", "H768", "P768"] * len(latencies)

ax.set_xticks(bar_positions)
ax.set_xticklabels(bar_labels, fontsize=16)
ax.tick_params(axis='y', labelsize=16)

# Latency labels centered under each group
for xc, l in zip(x_center, latencies):
    ax.text(
        xc, -0.10, f"{l}ms",
        transform=ax.get_xaxis_transform(),
        ha="center", va="top", fontsize=16
    )

ax.set_xlabel("Network Latency", fontsize=20, labelpad=30)
ax.grid(True, axis="y", linestyle="--", alpha=0.6)

handles = [
    Patch(facecolor=COL_TLS,  edgecolor="black", label="TLS time"),
    Patch(facecolor=COL_REST, edgecolor="black", label="Non-TLS time = Total FAPI − TLS"),
]
ax.legend(handles=handles, ncol=2, loc="upper left", fontsize=18)

def annotate_tiny_tls(xs, vals, thresh=0.05):
    for x, v in zip(xs, vals):
        if v < thresh:
            ax.text(x, v + 0.03, f"{v:.3f}s",
                    ha="center", va="bottom", fontsize=18)

annotate_tiny_tls(x_c, c_tls)
annotate_tiny_tls(x_h, h_tls)
annotate_tiny_tls(x_p, p_tls)



def mark_clipped(xs, totals):
    for x, t in zip(xs, totals):
        if t > YMAX:
            ax.text(x, YMAX - 0.15, "≥6s",
                    ha="center", va="top", fontsize=16)

mark_clipped(x_c, c_total)
mark_clipped(x_h, h_total)
mark_clipped(x_p, p_total)

plt.tight_layout()
plt.subplots_adjust(bottom=0.22)
plt.savefig("stacked_tls_total_seconds_resumption_100runs_all.png", dpi=300)
plt.savefig("stacked_tls_total_seconds_resumption_100runs_all.pdf")
print("Saved: stacked_tls_total_seconds_resumption_100runs.png/.pdf")

