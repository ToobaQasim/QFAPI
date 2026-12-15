import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

# ----------------------------
# Configuration
# ----------------------------
latencies = [40, 120, 250, 350]

# Prefix (filename prefix) and short label under each bar (order matters)
series = [
    ("classical", "C"),
    ("hybrid768", "H768"),
    ("pqc512", "P512"),
    ("pqc768", "P768"),
    ("pqc1024", "P1024"),
]

# Two colors only: TLS vs non-TLS
COL_TLS  = "#C0504D"
COL_REST = "#8064A2"

FIG_W, FIG_H = 16, 5
BAR_W = 0.70
GROUP_GAP = 1.8
YMAX = 6.0  # adjust if totals exceed this

EDGE_KWS = dict(edgecolor="black", linewidth=1)

def stats_from_csv(filename):
    df = pd.read_csv(filename)
    tls_mean   = df["tls_sec"].mean()
    total_mean = df["total_sec"].mean()
    total_std  = df["total_sec"].std()
    return tls_mean, total_mean, total_std

# ----------------------------
# Load data
# ----------------------------
n_alg = len(series)
n_lat = len(latencies)

tls_means   = np.zeros((n_alg, n_lat))
total_means = np.zeros((n_alg, n_lat))
total_stds  = np.zeros((n_alg, n_lat))

for j, (prefix, _) in enumerate(series):
    for i, L in enumerate(latencies):
        fn = f"{prefix}_tls_total_{L}ms_100runs.csv"
        t_tls, t_total, t_std = stats_from_csv(fn)
        tls_means[j, i] = t_tls
        total_means[j, i] = t_total
        total_stds[j, i] = t_std

rest_means = total_means - tls_means

# ----------------------------
# X positions (explicit grouping: 5 bars per latency)
# ----------------------------
x = []
xtick_labels = []

pos = 0.0
for _L in latencies:
    for (_prefix, short_lbl) in series:
        x.append(pos)
        xtick_labels.append(short_lbl)
        pos += 1.0
    pos += GROUP_GAP

x = np.array(x)

# ----------------------------
# Plot
# ----------------------------
fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))

idx = 0
for i in range(n_lat):
    for j in range(n_alg):
        ax.bar(
            x[idx],
            tls_means[j, i],
            BAR_W,
            color=COL_TLS,
            **EDGE_KWS
        )
        ax.bar(
            x[idx],
            rest_means[j, i],
            BAR_W,
            bottom=tls_means[j, i],
            color=COL_REST,
            **EDGE_KWS
        )
        ax.errorbar(
            x[idx],
            total_means[j, i],
            yerr=total_stds[j, i],
            fmt="none",
            ecolor="black",
            elinewidth=1.2,
            capsize=3,
            zorder=5
        )
        idx += 1

# Axes formatting
ax.set_ylim(0, YMAX)
ax.set_ylabel("Time (seconds)", fontsize=16)
ax.set_xlabel("Network Latency", fontsize=16, labelpad=28)
ax.grid(True, axis="y", linestyle="--", alpha=0.6)

# Bar labels (C/H768/P512/P768/P1024)
ax.set_xticks(x)
ax.set_xticklabels(xtick_labels, rotation=0, fontsize=12)
ax.tick_params(axis='y', labelsize=14)

# Latency labels under each group (centered)
pos = 0.0
for L in latencies:
    center = pos + (n_alg - 1) / 2.0
    ax.text(center, -0.12, f"{L}ms",
            transform=ax.get_xaxis_transform(),
            ha="center", va="top", fontsize=14)
    pos += n_alg + GROUP_GAP

# Legend (2 items, two columns)
handles = [
    Patch(facecolor=COL_TLS,  edgecolor="black", label="TLS time"),
    Patch(facecolor=COL_REST, edgecolor="black", label="Non-TLS time = Total FAPI − TLS"),
]
ax.legend(handles=handles, ncol=2, loc="upper left", fontsize=14)

# Optional: annotate very small TLS segments
def annotate_tiny_tls(x_positions, tls_values, thresh=0.01):
    for x0, v0 in zip(x_positions, tls_values):
        if v0 < thresh:
            ax.text(x0, v0 + 0.01, f"{v0:.3f}s", ha="center", va="bottom", fontsize=11)

# annotate using the same idx ordering we plotted with
idx = 0
for i in range(n_lat):
    for j in range(n_alg):
        annotate_tiny_tls([x[idx]], [tls_means[j, i]])
        idx += 1

plt.tight_layout()
plt.subplots_adjust(bottom=0.22)
plt.savefig("stacked_tls_total_seconds_5bars_100runs.png", dpi=300)
plt.savefig("stacked_tls_total_seconds_5bars_100runs.pdf")
print("Saved: stacked_tls_total_seconds_5bars_100runs.png/.pdf")

