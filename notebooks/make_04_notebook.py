"""Builds and executes notebooks/04_sprint4_evaluation.ipynb from documentation/sprint-4-results.json.
    cd backend && python ../notebooks/make_04_notebook.py
The figures are also saved to documentation/screenshots/s4_*.png for the slides."""
from pathlib import Path

import nbformat as nbf
from nbconvert.preprocessors import ExecutePreprocessor

HERE = Path(__file__).resolve().parent
cells = [
    nbf.v4.new_markdown_cell("""# 04 · Sprint 4 evaluation

Charts for `documentation/sprint-4-results.md`, read from `sprint-4-results.json`. To recompute the numbers, run `python -m app.ml.sprint4_eval` in `backend/` (about 25 minutes, needs the imported database).

Every label comes from barcodes, because the team decided not to hand-label pairs. Each split is by EAN, thresholds are tuned on val, and all numbers are on test."""),
    nbf.v4.new_code_cell("""import json
from pathlib import Path
import matplotlib.pyplot as plt

DOC = Path("../documentation")
R = json.loads((DOC / "sprint-4-results.json").read_text())
OUT = DOC / "screenshots"
# reference palette (dataviz skill), fixed order: slot 1 blue, slot 2 orange; text stays in neutral inks
BLUE, BLUE_DARK, ORANGE, INK, INK2, GRID = "#257de0", "#1757ac", "#f47230", "#1f1f1f", "#6b6b6b", "#e6e6e6"
plt.rcParams.update({"font.size": 11, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 110, "savefig.dpi": 200})
NAMES = {"rules": "Rules", "fuzzy": "Fuzzy (token set)", "tfidf": "TF-IDF char n-grams", "classifier_no_price": "Classifier (app model)"}"""),
    nbf.v4.new_markdown_cell("## A · F1 by approach (mean ± std over 5 seeds)"),
    nbf.v4.new_code_cell("""agg = R["A"]["aggregate"]
order = ["rules", "fuzzy", "tfidf", "classifier_no_price"]
m = [agg[k]["f1"]["mean"] for k in order]; s = [agg[k]["f1"]["std"] for k in order]
fig, ax = plt.subplots(figsize=(7.5, 3))
bars = ax.barh([NAMES[k] for k in order], m, xerr=s, height=0.55, color=[BLUE] * 3 + [BLUE_DARK],
               error_kw=dict(ecolor=INK2, lw=1.2, capsize=3))
for b, v, e in zip(bars, m, s):
    ax.text(v + e + 0.006, b.get_y() + b.get_height() / 2, f"{v:.3f}", va="center", color=INK, fontsize=10)
ax.set_xlim(0.6, 0.9); ax.set_xlabel("F1 on test pairs (barcode labels)"); ax.grid(axis="x", color=GRID); ax.set_axisbelow(True)
ax.set_title("The classifier leads; TF-IDF is close", loc="left", color=INK, fontsize=12)
fig.tight_layout(); fig.savefig(OUT / "s4_f1_by_approach.png"); plt.show()
for b, v in R["B"]["vs"].items():
    print(f"classifier vs {b:6s}: ΔF1 {v['delta_f1']:+.3f}, 95% CI [{v['ci95'][0]:+.3f}, {v['ci95'][1]:+.3f}], McNemar p = {v['mcnemar_p']:.2g}")"""),
    nbf.v4.new_markdown_cell("## E · Precision and recall over the decision threshold (seed-42 classifier)"),
    nbf.v4.new_code_cell("""sw = R["E"]["threshold_sweep"]
t = [r["threshold"] for r in sw]
fig, ax = plt.subplots(figsize=(7.5, 3.4))
for key, col in (("precision", BLUE), ("recall", ORANGE)):
    y = [r[key] for r in sw]
    ax.plot(t, y, color=col, lw=2, marker="o", ms=5, markeredgecolor="white", markeredgewidth=1.5)
    ax.text(t[-1] + 0.015, y[-1], key, color=INK, va="center", fontsize=10)
for x, lab in ((0.399, "t_lo (any link)"), (0.512, "t_hi (exact)")):
    ax.axvline(x, color=INK2, lw=1, ls=(0, (3, 3))); ax.text(x + 0.008, 0.41, lab, color=INK2, fontsize=9, rotation=90, va="bottom")
ax.set_ylim(0.35, 1.0); ax.set_xlim(0.05, 1.08); ax.set_xlabel("decision threshold"); ax.grid(axis="y", color=GRID); ax.set_axisbelow(True)
ax.set_title("Higher thresholds trade recall for precision", loc="left", color=INK, fontsize=12)
fig.tight_layout(); fig.savefig(OUT / "s4_threshold_sweep.png"); plt.show()"""),
    nbf.v4.new_markdown_cell("""## F · End to end: the app's grouping pipeline with test barcodes hidden

Recall is the share of the true pairs that end up in one group. Same-article precision is the share of co-grouped pairs with equal known sizes that really share a barcode."""),
    nbf.v4.new_code_cell("""F = R["F"]["scorers"]
order = ["classifier_no_price", "tfidf", "fuzzy"]
import numpy as np
y = np.arange(len(order)); h = 0.36
fig, ax = plt.subplots(figsize=(7.5, 3.6))
rec = [F[k]["group_recall"] for k in order]; pre = [F[k]["equal_size_precision"] for k in order]
b1 = ax.barh(y - h / 2 - 0.01, rec, height=h, color=BLUE, label="recall (true pairs grouped)")
b2 = ax.barh(y + h / 2 + 0.01, pre, height=h, color=ORANGE, label="same-article precision")
for bars in (b1, b2):
    for b in bars:
        ax.text(b.get_width() + 0.01, b.get_y() + b.get_height() / 2, f"{b.get_width():.0%}", va="center", color=INK, fontsize=10)
ax.set_yticks(y, [NAMES[k] for k in order]); ax.invert_yaxis(); ax.set_xlim(0, 0.85)
ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}"); ax.grid(axis="x", color=GRID); ax.set_axisbelow(True)
ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=9)
ax.set_title("Classifier: most precise, groups slightly fewer true pairs", loc="left", color=INK, fontsize=12, pad=28)
fig.tight_layout(); fig.savefig(OUT / "s4_end_to_end.png"); plt.show()"""),
    nbf.v4.new_markdown_cell("## C · Where the classifier is weaker (pooled test pairs)"),
    nbf.v4.new_code_cell("""import pandas as pd
rows = [dict(subgroup=r["group"], pairs=r["pairs"], positives=r["positives"], **{f"{n} F1": r[n].get("f1") for n in ("fuzzy", "tfidf", "classifier_no_price")})
        for r in R["C"] if "f1" in r["classifier_no_price"]]
pd.DataFrame(rows).round(3)"""),
    nbf.v4.new_markdown_cell("## Conclusions\n\n" + "{conclusions}"),
]
nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
import json  # noqa: E402
R = json.loads((HERE.parent / "documentation" / "sprint-4-results.json").read_text())
nb.cells[-1].source = "## Conclusions\n\n" + "\n".join(R["conclusions"])
ExecutePreprocessor(timeout=300, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(HERE)}})
nbf.write(nb, HERE / "04_sprint4_evaluation.ipynb")
print("wrote", HERE / "04_sprint4_evaluation.ipynb")
