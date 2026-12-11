"""Task 7.5: one plotting style and one fixed colour per method for every figure."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

FIG = "results/figures"
METHOD_COLORS = {"none": "#9ca3af", "all": "#111827", "filecount": "#ea580c", "ours": "#2563eb",
                 "ours_nodecay": "#60a5fa", "ours_notype": "#1e40af", "ours_noskip": "#93c5fd"}
METHOD_LABELS = {"none": "No compaction", "all": "Compact all", "filecount": "File-count rule",
                 "ours": "Ours (budget-aware)", "ours_nodecay": "Ours without (a) recency",
                 "ours_notype": "Ours without (b) query type", "ours_noskip": "Ours without (c) skip"}
METHOD_ORDER = ["none", "all", "filecount", "ours", "ours_nodecay", "ours_notype", "ours_noskip"]

plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10, "legend.fontsize": 9,
                     "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 100})


def ordered(methods):
    return [m for m in METHOD_ORDER if m in set(methods)] + sorted(set(methods) - set(METHOD_ORDER))


def save(fig, name, folder=FIG):
    """Save as PDF (report) and 300-dpi PNG."""
    os.makedirs(folder, exist_ok=True)
    fig.tight_layout()
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(folder, f"{name}.{ext}"), dpi=300, bbox_inches="tight")
    plt.close(fig)
