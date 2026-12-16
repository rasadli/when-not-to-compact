"""Phase 8: build the final report from the course template and the results files.

Usage, from the repo root:  python report/build_report.py
Input:  report/template.docx, results/*.json|csv, results/figures/*.png, configs/base.yaml
Output: report/INFT4836_Final_Report.docx

Text that still needs results is inserted as a yellow-highlighted "[TO FILL: ...]" placeholder.
"""
import copy, glob, json, os, sys
import pandas as pd
from scipy import stats
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from src.config import load_config

TEMPLATE, OUT = "report/template.docx", "report/INFT4836_Final_Report.docx"
FIG = "results/figures"
TEAM_NAME = "Distributed Disappointment"
TITLE = "When Not to Compact: Budget-Aware Parquet Compaction in Apache Spark"
MEMBERS = [("Lala Huseynova", "18047"), ("Khavar Jabbarli", "18167"),
           ("Khizri Sakhrayev", "20578"), ("Rashad Asadli", "17960")]
HISTORY = [("18.11.2026", "Project proposal: initial draft submitted"),
           ("20.11.2026", "Project proposal: edits and updates"),
           ("21.11.2026", "Project proposal: final version submitted"),
           ("10.12.2026", "Final report: methods and RQ1 results drafted"),
           ("11.12.2026", "Final report: RQ2, RQ3, discussion and conclusion"),
           ("14.12.2026", "Final report: supplementary experiments (budget sweep, scalability, larger data)"),
           ("15.12.2026", "Final report submitted")]
HEADING_NUM_ID = "2"      # the template's decimal outline list (1, 1.1, 1.1.1)

cfg = load_config("configs/base.yaml")


def jload(path):
    return json.load(open(path)) if os.path.exists(path) else None


RQ1 = jload("results/rq1_summary.json")
CM = jload("results/cost_model.json")
RQ2 = jload("results/summary_rq2_stable.json")
RQ3 = "results/summary_rq3.csv" if os.path.exists("results/summary_rq3.csv") else None
QT = jload("results/summary_qtype.json")      # secondary, post-hoc: query time by type (analysis/qtype.py)


def _derived():
    """Numbers that are not in the summary files: query-type shares, shift paired tests, decision counts."""
    import glob
    from scipy import stats
    paths = glob.glob("results/raw/*/*/events.csv")
    if not paths or not RQ3:
        return None, None, None
    ev = pd.concat(pd.read_csv(p, usecols=["scenario", "method", "seed", "cycle", "event", "qtype", "seconds", "reason"])
                   for p in paths)
    q = ev[(ev.event == "query") & (ev.scenario == "stable")]
    share = (q[q.qtype == "full_scan"].groupby("method").seconds.sum() / q.groupby("method").seconds.sum()).to_dict()

    def paired(a, b):
        t = stats.ttest_rel(a, b)
        return {"d": float((a - b).mean()), "p": float(t.pvalue)}
    r = pd.read_csv("results/summary_rq3_runs.csv")
    o, fc = r[r.method == "ours"].set_index("seed"), r[r.method == "filecount"].set_index("seed")
    runs = pd.read_csv("results/summary_runs.csv")
    sh = runs[runs.scenario == "shift"]
    jo, jf = sh[sh.method == "ours"].set_index("seed").J, sh[sh.method == "filecount"].set_index("seed").J
    shift = {"share": paired(o.new_hot_share, fc.new_hot_share), "post": paired(o.post_J, fc.post_J),
             "J": {**paired(jo, jf), "ours": jo.mean(), "filecount": jf.mean()}}
    d = ev[(ev.event == "decision") & (ev.method == "ours")]
    n_rc = d.groupby(["scenario", "seed"]).ngroups * (cfg["workload"]["n_cycles"] - 1)
    dec = {"per_cycle": len(d) / n_rc, "nw_per_cycle": (d.reason == "not_worth_it").sum() / n_rc,
           "nw_share": (d.reason == "not_worth_it").mean(), "ours_comp": (d.reason == "fits_budget").sum() / n_rc}
    return share, shift, dec


RQ2_SCAN_SHARE, SHIFT, DEC = _derived()
C_ALL_S = cfg["budget"]["c_all_per_cycle"]
ABLATION_TEXT = ""

doc = docx.Document(TEMPLATE)
body = doc.element.body
fig_no, tab_no = [0], [0]


# ---------------------------------------------------------------- helpers
def set_num(p, ilvl):
    pPr = p._p.get_or_add_pPr()
    numPr = OxmlElement("w:numPr")
    lvl, nid = OxmlElement("w:ilvl"), OxmlElement("w:numId")
    lvl.set(qn("w:val"), str(ilvl)); nid.set(qn("w:val"), HEADING_NUM_ID)
    numPr.append(lvl); numPr.append(nid)
    pPr.insert(0, numPr) if pPr.find(qn("w:pStyle")) is None else pPr.find(qn("w:pStyle")).addnext(numPr)


def H1(text, numbered=True):
    p = doc.add_paragraph(text, style="Heading 1")
    if numbered:
        set_num(p, 0)
    return p


def H2(text):
    p = doc.add_paragraph(text, style="Heading 2")
    set_num(p, 1)
    return p


def H3(text):
    p = doc.add_paragraph()
    r = p.add_run(text); r.bold = True
    p.paragraph_format.space_before = Pt(8); p.paragraph_format.keep_with_next = True
    return p


def runs(p, parts):
    """parts: str, or list of str / (str, 'b'|'i'|'code'|'todo')."""
    if isinstance(parts, str):
        parts = [parts]
    for part in parts:
        text, kind = (part, "") if isinstance(part, str) else part
        r = p.add_run(text)
        if "b" in kind.split():
            r.bold = True
        if "i" in kind.split():
            r.italic = True
        if "code" in kind.split():
            r.font.name = "Consolas"; r.font.size = Pt(9.5)
        if "todo" in kind.split():
            r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    return p


def P(parts, style=None, align=None):
    p = doc.add_paragraph(style=style)
    runs(p, parts)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align != "left":
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return p


def TODO(text):
    return P([(f"[TO FILL: {text}]", "todo")], align="left")


def bullets(items):
    for it in items:
        p = doc.add_paragraph(style="List Paragraph")
        pPr = p._p.get_or_add_pPr()
        numPr = OxmlElement("w:numPr")
        lvl, nid = OxmlElement("w:ilvl"), OxmlElement("w:numId")
        lvl.set(qn("w:val"), "0"); nid.set(qn("w:val"), "1")     # template's bullet list
        numPr.append(lvl); numPr.append(nid); pPr.append(numPr)
        runs(p, it)
        p.paragraph_format.space_after = Pt(2)


def equation(text):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text); r.font.name = "Cambria Math"; r.font.size = Pt(12)
    return p


def code_block(lines):
    for ln in lines:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0); p.paragraph_format.left_indent = Inches(0.3)
        r = p.add_run(ln if ln else " "); r.font.name = "Consolas"; r.font.size = Pt(9)
    doc.paragraphs[-1].paragraph_format.space_after = Pt(8)


def caption(kind, text):
    counter = fig_no if kind == "Figure" else tab_no
    counter[0] += 1
    p = doc.add_paragraph()
    r = p.add_run(f"{kind} {counter[0]}. "); r.bold = True; r.font.size = Pt(9.5)
    r2 = p.add_run(text); r2.italic = True; r2.font.size = Pt(9.5)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if kind == "Figure" else WD_ALIGN_PARAGRAPH.LEFT
    if kind == "Table":
        p.paragraph_format.keep_with_next = True
    return counter[0]


def figure(png, text, width=6.0):
    path = png if os.sep in png or "/" in png else os.path.join(FIG, png)
    if os.path.exists(path):
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(path, width=Inches(width))
        p.paragraph_format.keep_with_next = True
    else:
        TODO(f"figure {png} (generated by the analysis scripts)")
    return caption("Figure", text)


def shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def table(header, rows, widths=None, text=None):
    n = caption("Table", text) if text else None
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.style = doc.styles["Table Grid"]; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for j, h in enumerate(header):
        c = t.rows[0].cells[j]; c.text = ""
        r = c.paragraphs[0].add_run(h); r.bold = True; r.font.size = Pt(9.5)
        shade(c, "D9E2F3")
    for i, row in enumerate(rows, 1):
        for j, v in enumerate(row):
            c = t.rows[i].cells[j]; c.text = ""
            todo = isinstance(v, tuple)
            r = c.paragraphs[0].add_run(v[0] if todo else str(v)); r.font.size = Pt(9.5)
            if todo:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    if widths:
        for row in t.rows:
            for j, w in enumerate(widths):
                row.cells[j].width = Inches(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return n


def f(x, nd=2):
    return f"{x:.{nd}f}"


# ---------------------------------------------------------------- cover page (keep the template's own layout)
children = list(body.iterchildren())
team_p = docx.text.paragraph.Paragraph(children[3], doc)
team_p.add_run(TEAM_NAME)
title_p = copy.deepcopy(children[3])
team_p._p.addnext(title_p)
title_p = docx.text.paragraph.Paragraph(title_p, doc)
for r in title_p.runs:
    r._r.getparent().remove(r._r)
title_p.add_run("Project Title: ")
r = title_p.add_run(TITLE); r.bold = True

mem_t, hist_t = doc.tables[1], doc.tables[2]
for i, (name, sid) in enumerate(MEMBERS, 1):
    mem_t.rows[i].cells[0].text, mem_t.rows[i].cells[1].text = name, sid
for i, (date, desc) in enumerate(HISTORY, 1):
    while i >= len(hist_t.rows):
        hist_t.add_row()
    hist_t.rows[i].cells[0].text, hist_t.rows[i].cells[1].text = date, desc

# remove the template's section skeleton (from "1 Analysis" on); the sections are rebuilt below
start = next(i for i, el in enumerate(body.iterchildren())
             if el.tag == qn("w:p") and "Analysis" in "".join(el.itertext()))
for el in list(body.iterchildren())[start:]:
    if el.tag != qn("w:sectPr"):
        body.remove(el)

# ---------------------------------------------------------------- 1 Analysis
w, d, t, pol, bud = cfg["workload"], cfg["data"], cfg["table"], cfg["policies"], cfg["budget"]
H1("Analysis")
H2("Motivation")
P("Big data systems often store data as Parquet files and process it with Apache Spark [4], [5]. When new data "
  "arrives in small batches, a table ends up with many small files. This slows down queries, because Spark has to "
  "list, open and read the footer of each file separately. This is known as the small files problem.")
P("The usual solution is compaction: merging small files into bigger ones. Delta Lake and Apache Iceberg already "
  "support compacting selected partitions. The hard part is deciding which partitions to compact. Compaction takes "
  "compute time, so compacting data that is rarely queried is a waste, and the data that is queried most often "
  "changes over time. Some work also reports that compaction does not help every query equally [2]. The question "
  "this project studies is therefore: which partitions are worth compacting under a limited budget, and when is it "
  "better not to compact at all?")
H2("Problem Description")
P("We consider a Parquet table that keeps receiving new data and is queried by a workload that changes over time. "
  "Only a limited amount of compute time can be spent on compaction in each cycle, so not everything can be "
  "compacted. The goal is to choose partitions so that the total cost is as low as possible:")
equation("J = Σq∈Q Tq + Σp∈C Tcompact,p")
P("J is the total time of all queries plus the total time of all compaction jobs during the experiment. Both run on "
  "the same Spark setup, so they can be added. Ingestion of new data is the same for every method; it is measured "
  "and logged but not counted in J.")
P("Recent work studies related problems. AutoComp [1] automates compaction but does not adapt to the query "
  "workload. Smart Compaction [2] decides from table metadata only, without looking at how often data is queried. "
  "PTO [3] uses the workload, but to choose the table layout, not to decide which partitions to compact. In practice "
  "a common rule is simply \"compact when a partition has more than N files\". Our policy differs because it:")
bullets([[("(a) Recency: ", "b"), "gives more weight to recent queries, so it stops compacting data that is no longer used;"],
         [("(b) Query type: ", "b"), "estimates the benefit separately per query type, since compaction does not help all queries equally;"],
         [("(c) Skip if not worth it: ", "b"), "skips a partition when the expected benefit is not larger than the predicted compaction cost."]])
P([("Research questions. ", "b")])
bullets([[("RQ1: ", "b"), "How much do small files slow down Spark queries, and how much does compaction cost?"],
         [("RQ2: ", "b"), "With the same budget, does our policy choose better partitions than a simple file-count rule?"],
         [("RQ3: ", "b"), "How well does our policy adapt when the workload changes?"]])
H2("Project Objective")
P("The objective was to build and evaluate a simple compaction policy for Spark that adapts to the workload and "
  "stays within a budget. Concretely, we:")
bullets(["set up experiments in PySpark on the public NYC TLC Yellow Taxi dataset [6], with a stable and a shifting "
         "workload and three query types (filters, counts and full scans);",
         "measured how much small files and compaction cost, and fitted a linear cost model from these measurements (RQ1);",
         "implemented our policy and compared it with three baselines: no compaction, compact everything, and a "
         "file-count rule, where both budgeted methods get exactly the same budget and executor (RQ2);",
         "measured total cost, query time and adaptation after the workload change, repeating each experiment with "
         "5 seeds (RQ2, RQ3)."])
P("Hypothesis: with the same budget, the policy gives query performance close to compacting everything while "
  "spending less compaction time, and it chooses partitions better than the file-count rule, especially after the "
  "workload shifts.")

# ---------------------------------------------------------------- 2 Validation (experimental setup)
H1("Validation")
P("This section describes how the hypothesis was tested: the data, the simulated table, the workload, the cost "
  "model, the compared methods, the budget, the metrics, and how the implementation itself was checked. All code, "
  "configurations and logs are in the project repository; every parameter below comes from configs/base.yaml.")
H2("Dataset and preparation")
P(f"We used the NYC TLC Yellow Taxi trip records for January and February 2024 [6] (2,964,624 and 3,007,526 rows). "
  "Each month was read separately and a fixed subset of 10 columns was cast to fixed types (pickup and drop-off "
  "time, passenger count, trip distance, pickup and drop-off zone, payment type, fare, tip and total amount). We "
  "derived pickup_date and dropped 33 rows whose date lay outside the file's month, leaving 5,972,117 rows over "
  "exactly 60 dates. The clean data was split once with a fixed seed into a base table (70%, 4,180,670 rows) and a "
  f"held-out pool (30%, 1,791,447 rows) that is divided into {w['n_cycles']} chunks, one per cycle.")
H2("Simulated table and compaction procedure")
P(f"The table is plain Parquet, partitioned by pickup_date (60 daily partitions). The initial snapshot was written "
  f"with at most {t['initial_rows_per_file']:,} rows per file, which gives 2,118 files (24–46 per partition, median "
  "36) and 122 MB in total, so every method starts with a small-files problem. Every run works on its own copy of "
  "this snapshot.")
P(f"In each cycle c, chunk c of the pool is ingested, restricted to {w['ingest_recent']} recent dates (the last "
  f"{w['ingest_recent']} days of February) plus {w['ingest_random']} older dates drawn with the run's seed (late "
  f"arrivals). Ingestion writes at most {t['ingest_rows_per_file']} rows per file, so each target partition gains "
  "about 9–13 new small files per cycle. The ingestion plan is identical for every method with the same seed.")
P(f"Compacting a partition rewrites it into ⌈bytes / {t['target_file_mb']} MB⌉ files (one file for every partition "
  "here) with coalesce, without a shuffle. Before the old folder is replaced, the row count of the new files is "
  "checked against the Parquet footers of the old files; on a mismatch the original is kept. The folders are then "
  "swapped (old folder to a trash folder, new folder into place) and the trash is deleted. All of this is inside "
  "the timer, so T_compact,p is the full cost of a compaction. A recovery routine restores a partition if a run "
  "stops between the two renames.")
H2("Workload")
mix = w["mix"]
P(f"One cycle is: ingest → run the cycle's {w['queries_per_cycle']} queries → the policy observes them → the policy "
  f"selects partitions → compaction (which benefits the next cycle). There are {w['n_cycles']} cycles; no method "
  "compacts after the final cycle's queries, because no measured query could benefit. The query types are:")
bullets([[("filter ", "b"), f"({int(mix['filter']*100)}%): one partition, trip_distance > 5, average fare and row count;"],
         [("count ", "b"), f"({int(mix['count']*100)}%): row count over 1–3 partitions;"],
         [("full scan ", "b"), f"({int(mix['full_scan']*100)}%): the whole table, grouped by payment type with sum and average."]])
P(f"Filter and count queries read only their partition folders, which mimics catalog partition pruning. Their "
  f"partitions are drawn from a 14-day hot set with a Zipf distribution (s = {w['zipf_s']}) whose rank order is "
  f"shuffled once per seed; {int(w['p_background']*100)}% of them are background queries drawn uniformly over all "
  f"60 dates. The stable scenario uses the hot set {w['hot_before'][0]} … {w['hot_before'][1]} throughout. In the "
  f"shifting scenario the hot set moves to {w['hot_after'][0]} … {w['hot_after'][1]} from cycle 8 on. The whole "
  "schedule is generated up front and saved, so every method with the same seed runs exactly the same queries. "
  "Every query builds a new DataFrame and nothing is cached; each query type runs twice before cycle 0 as an "
  "unlogged warm-up.")
H2("Cost model")
P("From the RQ1 microbenchmarks (Section 3.1) we fitted, by least squares, one linear model per query type and one "
  "for compaction:")
equation("T = a + b · n_files + c · MB")
P("where n_files and MB are the number of files and megabytes the query reads (summed over its partitions), or the "
  "partition being compacted. MB was dropped (c = 0) where it did not vary independently of n_files in the "
  "benchmark. The policy uses two derived quantities: Δ_t(k) = b_t · k, the predicted seconds saved per query of type "
  "t when k files are removed, and the predicted compaction cost of a partition.")
H2("Compared methods")
bullets([[("No compaction: ", "b"), "never compacts (lower bound on compaction time)."],
         [("Compact all: ", "b"), "compacts every partition that has more files than its target, every cycle, with "
                                  "no budget (unbudgeted reference)."],
         [("File-count rule: ", "b"), f"candidates are partitions with more than N = {pol['filecount']['n_threshold']} "
                                      "files, most files first, admitted while their predicted cost fits the budget."],
         [("Ours (budget-aware): ", "b"), "described below; it uses the same budget and executor as the file-count rule."]])
P(f"Our policy keeps an access rate per (partition, query type), and one for full scans, updated after every cycle "
  f"with exponential decay λ = {pol['ours']['decay']}: rate ← λ·rate + (1 − λ)·count. For each partition p with "
  f"k = n_files − target files > 0 it computes the expected benefit over a horizon of H = {pol['ours']['horizon']} "
  f"cycles and skips p if the benefit is not larger than θ = {pol['ours']['threshold']} times the predicted cost. "
  "The remaining partitions are ranked by benefit / cost and admitted greedily while their predicted cost fits the "
  "budget (the same function the file-count rule uses):")
code_block(["after each cycle:  rate ← λ·rate + (1−λ)·count            # (a) recency",
            "for each partition p with k = n_files(p) − target(p) > 0:",
            "  gain = rate(scan)·Δscan(k)",
            "       + Σ t∈{filter,count} rate(p,t)·Δt(k)       # (b) query type",
            "  benefit = H · gain",
            "  cost = predicted_compaction_cost(p)",
            "  if benefit ≤ θ·cost: skip p (not_worth_it)      # (c) skip",
            "rank the rest by benefit/cost;",
            "admit greedily while Σ predicted cost ≤ available budget"])
P("Features (a), (b) and (c) are marked with these labels in src/policies/budget_aware.py. Every decision is logged "
  "with its reason (selected because it fits the budget, skipped because it is over budget, or skipped as not worth "
  "it), which gives direct evidence of when the policy chose not to compact.")
H2("Budget definition")
P([("Budget definition (soft budget on actual time). ", "b"),
   "Each cycle a budgeted method may start a compaction only if its actual seconds spent so far plus the predicted "
   "cost fit in the available budget. A running compaction cannot be cut off halfway, so a misprediction can "
   "overshoot; the overshoot is carried as debt and reduces the following cycles' budget until repaid: "
   "debt ← max(0, debt + spent − B) and available = max(0, B − debt). Unused budget is not saved for later cycles. "
   "Both budgeted methods use this same function, so they are treated identically."])
P(f"The budget is B = {bud['fractions_main'][0]} × C_all, where C_all is compact-all's mean compaction time per "
  f"compacting cycle, measured in a pilot run on the benchmark machine (stable workload, seed 1): "
  f"C_all = {bud['c_all_per_cycle']:.2f} s, so B = {bud['fractions_main'][0] * bud['c_all_per_cycle']:.2f} s per "
  "cycle. In the runs this allowed about 1.7 compactions per cycle (a partition costs 0.3–0.8 s to compact), so "
  "the budget forces a real choice among the partitions that are being re-fragmented.")
P(f"The policy parameters were tuned lightly on the pilot seeds only: λ ∈ {{0.5, 0.7, 0.9}} × H ∈ {{2, 3, 4}}, both "
  f"workloads, choosing the lowest mean J. The best settings were within about 1% of each other; we froze "
  f"λ = {pol['ours']['decay']}, H = {pol['ours']['horizon']}, θ = {pol['ours']['threshold']} before any evaluation "
  "run, and nothing was changed afterwards. Short horizons (H = 2) were clearly worse, by up to 16% in J.")
H2("Metrics and statistics")
bullets([[("Total cost J, ", "b"), "total query time and total compaction time per run."],
         [("Post-shift cost (RQ3, primary): ", "b"), "query time, compaction time and J summed over cycles ≥ 8."],
         [("Time to target (RQ3): ", "b"), "cycles after the shift until a method's per-cycle query time stays at or "
          "below 1.1 × compact-all's mean per-cycle query time over the last 3 cycles (same seed) for 3 consecutive "
          "cycles; reported as \"not reached\" if no complete window qualifies."],
         [("Budget share on the new hot set (RQ3): ", "b"), "share of post-shift compaction seconds spent on the new hot partitions."],
         [("Compaction without subsequent targeted access: ", "b"), "compaction seconds on partitions that no filter or "
          "count query touches in the next 3 cycles. Full scans still read these partitions, so this is an upper "
          "bound on wasted compaction, not proof of waste."],
         [("Budget accounting: ", "b"), "budget per cycle, cycles that overshot, largest overshoot and final unpaid debt."]])
P(f"Each configuration was run with 5 evaluation seeds ({', '.join(map(str, cfg['seeds']['eval']))}); pilot seeds "
  f"({', '.join(map(str, cfg['seeds']['pilot']))}) were used only for calibration. We report the mean and a 95% "
  "confidence interval from the t-distribution (df = 4). Because methods with the same seed share the same "
  "workload and ingestion plan, ours and the file-count rule are compared with paired per-seed differences "
  "(and a paired t-test, n = 5). Method order was shuffled per seed, and every run used a fresh Spark process.")
H2("Hardware, software and validation of the implementation")
P("All timings come from one machine: an Intel Core i5-12450H laptop (12 logical cores, 15.7 GB RAM, NVMe SSD), "
  "Windows 11, Java 17.0.10, Python 3.11.18 and PySpark 3.5.10 in local mode with 4 cores, a 4 GB driver and 8 "
  "shuffle partitions. Timings from different machines were never compared.")
P("The implementation was checked with 45 automated tests: compaction preserves row counts and sums and leaves no "
  "temporary folders; a simulated crash between the folder renames is recovered; ingestion only touches the target "
  "dates; the filter query matches an independent pandas computation; the query mix and the hot-set shift behave "
  "as configured; the budget is never exceeded by more than one compaction and the debt example (B = 10 s, spends "
  "25, 0, 0 → available 10, 0, 5) is reproduced; each policy feature changes the decisions in a constructed case; "
  "and the analysis scripts reproduce known answers on hand-built logs. End-to-end smoke runs of all methods in "
  "both scenarios passed every check, including final table row count = base rows + ingested rows.")

# ---------------------------------------------------------------- 3 Results
H1("Results")
H2("RQ1: cost of small files and of compaction")
if RQ1 and CM:
    sd, med = RQ1["slowdown_200_vs_1"], RQ1["median_seconds"]
    P("Query microbenchmark: six median-size partitions were rewritten to f ∈ {1, 5, 10, 25, 50, 100, 200, 400} "
      "files and each filter and count query was timed 5 times after one warm-up; for full scans all 60 partitions "
      "were rewritten to f ∈ {1, 10, 50, 100, 200} files. Compaction microbenchmark: the smallest, median and "
      "largest partition were fragmented to f ∈ {10, 50, 100, 200, 400} files and compacted 5 times each.")
    figure("rq1_query_time.png", "Query time vs files per partition (median and interquartile range over repetitions; "
           "log–log). Full scans read 60 × f files in total; filter and count read one partition.", 5.6)
    table(["Query type", "T(f = 1), s", "T(f = 200), s", "Slowdown"],
          [[q.replace("_", " "), f(med[q]["1"], 3), f(med[q]["200"], 3), f"{sd[q]:.1f}×"] for q in ("filter", "count", "full_scan")],
          [1.6, 1.3, 1.3, 1.1], "Median query time with 1 and with 200 files per partition.")
    figure("rq1_compaction_time.png", "Compaction time vs number of input files (left, median of 5) and vs partition "
           "size before compaction (right, all repetitions).", 6.2)
    v = RQ1["validation"]
    table(["Model", "a, s", "b, s per file", "c, s per MB", "R²", "MAPE (leave-one-f-out)"],
          [[k.replace("_", " "), f(v[k]["coef"][0], 3), f"{v[k]['coef'][1]:.5f}",
            f"{v[k]['coef'][2]:.4f}" if v[k]["used_mb"] else "0 (dropped)", f(v[k]["r2"], 3), f"{v[k]['mape_lofo']:.1f}%"]
           for k in ("filter", "count", "full_scan", "compact")],
          [1.0, 0.8, 1.1, 1.1, 0.7, 1.5], "Fitted cost model T = a + b·n_files + c·MB.")
    cmulti = RQ1["count_multi"]
    P(f"Fragmentation slows every query type. A single-partition filter query takes {f(med['filter']['1'], 2)} s "
      f"with one file and {f(med['filter']['200'], 2)} s with 200 files ({sd['filter']:.1f}× slower); count queries "
      f"slow down {sd['count']:.1f}×. Full scans suffer most, because they open 60 × f files: from "
      f"{f(med['full_scan']['1'], 2)} s to {f(med['full_scan']['200'], 1)} s ({sd['full_scan']:.0f}×). Below about "
      "10 files per partition the single-partition queries are flat at about 0.1 s, where Spark's fixed per-query "
      "overhead dominates. Compaction itself costs about 0.3 s for a partition with 10 files and grows roughly "
      "linearly to about 1.5 s for 400 files; it depends on the number of input files much more than on the "
      "partition's size, since all partitions here are only a few megabytes.")
    P(f"The linear model fits well (R² ≥ {min(v[k]['r2'] for k in v):.2f}). Leaving out one file count at a time, it "
      f"predicts the held-out setting within {min(v[k]['mape_lofo'] for k in v):.0f}–{max(v[k]['mape_lofo'] for k in v):.0f}% "
      f"(mean absolute percentage error), and compaction cost within {v['compact']['mape_lofo']:.0f}%, well inside "
      f"the 30% we required for driving the budget. It also transfers to count queries over 2 and 3 partitions, which "
      f"were not used for fitting (errors of {cmulti['count_2']['mape']:.0f}% and {cmulti['count_3']['mape']:.0f}%). "
      "Contrary to the concern that compaction may not help full scans [2], every per-file coefficient is positive "
      "here, including the full scan's, so on this setup compaction helps all three query types; query type still "
      "matters because the saving per query differs, and a full scan is affected by every partition.")
    nz = RQ1["noise"]
    P(f"Repeated measurements varied by a median of {nz['query_cv_median']*100:.0f}% (queries) and "
      f"{nz['compact_cv_median']*100:.0f}% (compaction), coefficient of variation over 5 repetitions. Because the "
      f"smallest filter/count slowdown ({min(sd['filter'], sd['count']):.1f}×) was far above the 1.5× threshold we set "
      "in advance, fragmentation in the main experiment is large enough to measure, and the planned setup was kept.")
    P([("Answer to RQ1. ", "b"),
       f"Small files slow Spark queries substantially: about {sd['filter']:.0f}× for single-partition queries and "
       f"{sd['full_scan']:.0f}× for full scans at 200 files per partition. Compaction costs roughly 0.3–1.5 s per "
       "partition, growing with the number of files, and both costs are predicted accurately by a linear model in "
       "the number of files."])
else:
    TODO("RQ1 results (run python -m analysis.rq1)")

H2("RQ2: partition choice at equal budget (stable workload)")
if RQ2 and os.path.exists("results/summary_methods.csv"):
    SM = pd.read_csv("results/summary_methods.csv")
    RUNS = pd.read_csv("results/summary_runs.csv")
    NAMES = {"none": "No compaction", "all": "Compact all", "filecount": "File-count rule", "ours": "Ours"}

    def pm(m, c, nd=1):
        return f"{m:.{nd}f} ± {c:.{nd}f}"

    rows = []
    for m in ["none", "all", "filecount", "ours"]:
        r = SM[(SM.scenario == "stable") & (SM.method == m)].iloc[0]
        rows.append([NAMES[m], pm(r.J_mean, r.J_ci95), pm(r.Q_mean, r.Q_ci95), pm(r.C_mean, r.C_ci95),
                     f"{r.n_compactions:.0f}"])
    table(["Method", "J, s", "Query time, s", "Compaction time, s", "Compactions"], rows, [1.4, 1.3, 1.3, 1.4, 1.0],
          "Stable workload, B = 0.25 × C_all (budgeted methods only): mean ± 95% CI over 5 seeds.")
    figure("rq2_stable_per_cycle.png", "Per-cycle query time on the stable workload (mean and 95% CI over 5 seeds).")
    st = {m: SM[(SM.scenario == "stable") & (SM.method == m)].iloc[0] for m in NAMES}
    dJ, dQ = RQ2["ours_minus_filecount"]["J"], RQ2["ours_minus_filecount"]["query_s"]
    da = RQ2["ours_minus_all_J"]
    pct = RQ2["ours_vs_all_pct"]
    ba = RQ2["budget_accounting"]
    n_comp_cycles = cfg["workload"]["n_cycles"] - 1
    avail_total = st["ours"].budget_per_cycle_s * n_comp_cycles
    nn = RUNS[(RUNS.scenario == "stable") & (RUNS.method == "none")].set_index("seed")
    o_seed = nn.J.idxmax()
    rest = nn.drop(o_seed)
    P(f"No compaction has the widest interval because of a single run: seed {o_seed} took {nn.J[o_seed]:.0f} s, "
      f"against {rest.J.min():.0f}–{rest.J.max():.0f} s for the other seeds. Its ingestion, which is the same work "
      f"for every method, was also slower ({nn.ingest_s[o_seed]:.1f} s against a median of "
      f"{rest.ingest_s.median():.1f} s), which points to background load on the machine rather than to the method. "
      f"We kept the run; without it no compaction's mean J would be {rest.J.mean():.0f} s. The comparisons between "
      "methods below are paired per seed and are not affected by it.")
    P(f"The budgeted methods used {st['ours'].C_mean:.1f} s (ours) and {st['filecount'].C_mean:.1f} s (file-count "
      f"rule) of the {avail_total:.1f} s they were allocated ({n_comp_cycles} compacting cycles × "
      f"{st['ours'].budget_per_cycle_s:.2f} s), i.e. {st['ours'].C_mean / avail_total * 100:.0f}% and "
      f"{st['filecount'].C_mean / avail_total * 100:.0f}%. The rest was mostly left over because one compaction costs "
      f"0.3–0.8 s, so the remainder of a cycle's budget was often too small for another one, and unused budget is not "
      f"carried over. Both reduce J by about "
      f"{(1 - st['ours'].J_mean / st['none'].J_mean) * 100:.0f}% compared with no compaction. Between them there is no "
      f"measurable difference: the paired per-seed difference ours − file-count is {dJ['mean_diff']:+.1f} ± "
      f"{dJ['ci95']:.1f} s in J (p = {dJ['p']:.2f}) and {dQ['mean_diff']:+.1f} ± {dQ['ci95']:.1f} s in query time "
      f"(p = {dQ['p']:.2f}). Compact-all is far better than both: its J is {da['mean_diff']:.0f} ± {da['ci95']:.0f} s "
      f"lower than ours (p < 0.001). Ours needs only {pct['compaction_time']:.0f}% of compact-all's compaction "
      f"time, but its query time is {pct['query_time']:.0f}% of compact-all's, i.e. about three times higher.")
    P("Figure 3 shows why. In cycle 0 compact-all rewrites all 60 fragmented partitions at once; after that every "
      "query reads compacted data and each cycle only the newly ingested partitions are rewritten. The budgeted "
      "methods can afford about 1.7 compactions per cycle, so most of the table stays fragmented for the whole run. "
      "Full scans read every partition, so they dominate query time: "
      f"{RQ2_SCAN_SHARE['ours'] * 100:.0f}% of ours' query time and {RQ2_SCAN_SHARE['all'] * 100:.0f}% of "
      "compact-all's are full scans, although they are only 15% of the queries. A full scan benefits from compacting "
      "any partition, and most from the partitions with the most files, which is exactly the file-count rule's "
      "ordering. In addition, the stable hot set (16–29 February) contains the 7 dates that receive new data in every "
      "cycle, so the most fragmented partitions are largely the hot ones, and the file-count rule targets them "
      "without knowing the workload. Both effects favour the file-count rule in this design.")
    P(f"The budget was respected. The file-count rule never overshot; ours overshot in "
      f"{ba['ours']['n_overshoot_mean']:.1f} cycles per run on average, by at most "
      f"{ba['ours']['max_overshoot_s_max']:.2f} s, and both ended every run without unpaid debt.")
    if QT:
        H3("Query time by query type (secondary analysis)")
        qrows = []
        for m in ["none", "all", "filecount", "ours"]:
            row = [NAMES[m]]
            for scen in ("stable", "shift"):
                r = QT[scen]["methods"][m]
                row += [pm(r["targeted_s"], r["targeted_ci95"]), pm(r["full_scan_s"], r["full_scan_ci95"]),
                        f"{r['full_scan_share'] * 100:.0f}%"]
            qrows.append(row)
        table(["Method", "Stable: filter + count, s", "Stable: full scans, s", "Stable: full-scan share",
               "Shift: filter + count, s", "Shift: full scans, s", "Shift: full-scan share"],
              qrows, [1.1, 1.0, 1.0, 0.8, 1.0, 1.0, 0.8],
              "Total query time split by query type, whole run (mean ± 95% CI over 5 seeds). Secondary analysis "
              "added after the evaluation runs, from the same event logs (analysis/qtype.py).")
        ts, fs = QT["stable"]["ours_minus_filecount_targeted"], QT["stable"]["ours_minus_filecount_full_scan"]
        ns = st["ours"].n_compactions, st["filecount"].n_compactions
        P("Splitting query time by query type shows where the two budgeted methods actually differ. This split was "
          "not planned before the runs, so we treat it as an explanation of the RQ2 result, not as a primary result. "
          f"On the targeted queries (filter and count), which features (a)–(c) are designed for, ours is faster than "
          f"the file-count rule in every seed: {ts['mean_diff']:+.1f} ± {ts['ci95']:.1f} s over the run "
          f"({ts['pct']:+.0f}%, paired t-test p = {ts['p']:.3f}). On full scans it is slower by "
          f"{fs['mean_diff']:.1f} ± {fs['ci95']:.1f} s ({fs['pct']:+.0f}%, p = {fs['p']:.2f}, not significant). "
          f"Ours spends its budget on the partitions that filter and count queries read and made fewer compactions "
          f"({ns[0]:.0f} against {ns[1]:.0f} per run), so it removes fewer files from the table as a whole, and every "
          "remaining file slows down the full scans. Because full scans are three quarters of the query time, the "
          "two effects roughly cancel in J.")
    P([("Answer to RQ2. ", "b"),
       f"In total cost, no: with the same budget our policy is tied with the file-count rule on the stable workload "
       f"(J {st['ours'].J_mean:.0f} vs {st['filecount'].J_mean:.0f} s, paired difference "
       f"{dJ['mean_diff']:+.1f} ± {dJ['ci95']:.1f} s, p = {dJ['p']:.2f}). "
       + (f"It does choose better partitions for the queries it targets: filter and count queries take "
          f"{-QT['stable']['ours_minus_filecount_targeted']['pct']:.0f}% less time (p = "
          f"{QT['stable']['ours_minus_filecount_targeted']['p']:.3f}, secondary analysis), but this gain is offset by "
          f"slightly slower full scans. " if QT else "")
       + f"Both budgeted methods cut J by about a quarter compared with no compaction while staying within the "
       f"budget, but at B = 0.25 × C_all neither comes close to compacting everything, whose J is "
       f"{st['all'].J_mean:.0f} s."])

    H2("RQ3: adaptation after the workload shift")
    figure("rq3_shift_per_cycle.png", "Per-cycle query time on the shifting workload (mean and 95% CI over 5 seeds); the hot set "
           "moves at cycle 8 (vertical line).")
    R3 = pd.read_csv(RQ3).set_index("method")
    rows = []
    for m in ["none", "all", "filecount", "ours"]:
        r = R3.loc[m]
        share = "–" if pd.isna(r.new_hot_share_mean) else pm(r.new_hot_share_mean * 100, r.new_hot_share_ci95 * 100, 0) + "%"
        ttt = "not reached (0/5)" if pd.isna(r.time_to_target_mean) else f"{r.time_to_target_mean:.1f} ({r.reached})"
        rows.append([NAMES[m], pm(r.post_J_mean, r.post_J_ci95), pm(r.post_query_s_mean, r.post_query_s_ci95),
                     pm(r.post_compact_s_mean, r.post_compact_s_ci95), ttt, share,
                     pm(r.untargeted_compact_s_mean, r.untargeted_compact_s_ci95)])
    table(["Method", "Post-shift J, s", "Query, s", "Compaction, s", "Time to target, cycles", "Share on new hot set",
           "Compaction without targeted access, s"], rows, [1.0, 0.95, 0.95, 0.95, 1.0, 0.9, 1.05],
          "Shifting workload, cycles ≥ 8 (mean ± 95% CI over 5 seeds). Compact-all is the reference for time to target, "
          "so its value is trivially reached.")
    o, fc, al = R3.loc["ours"], R3.loc["filecount"], R3.loc["all"]
    P(f"After the shift our policy redirects its budget to the new hot partitions: "
      f"{o.new_hot_share_mean * 100:.0f}% of its post-shift compaction time goes to them, against "
      f"{fc.new_hot_share_mean * 100:.0f}% for the file-count rule (paired difference "
      f"{SHIFT['share']['d'] * 100:+.0f} percentage points, p = {SHIFT['share']['p']:.3f}). It also spends about half "
      f"as much compaction on partitions that no filter or count query touches in the next 3 cycles "
      f"({o.untargeted_compact_s_mean:.1f} vs {fc.untargeted_compact_s_mean:.1f} s). This adaptation, however, "
      f"shows up only weakly in the cost: post-shift J is {o.post_J_mean:.1f} vs {fc.post_J_mean:.1f} s (paired "
      f"difference {SHIFT['post']['d']:+.1f} s, p = {SHIFT['post']['p']:.2f}) and total J over the whole run "
      f"{SHIFT['J']['ours']:.0f} vs {SHIFT['J']['filecount']:.0f} s (paired difference {SHIFT['J']['d']:+.1f} s, "
      f"p = {SHIFT['J']['p']:.2f}). Ours' post-shift cost is more stable across seeds (CI ± {o.post_J_ci95:.1f} vs "
      f"± {fc.post_J_ci95:.1f} s). Neither budgeted method reaches the target of 1.1 × compact-all's per-cycle query "
      f"time, because the full scans over the still-fragmented rest of the table keep their query time about three "
      f"times higher (post-shift query time {o.post_query_s_mean:.0f} s vs {al.post_query_s_mean:.0f} s). Since every "
      f"budgeted run missed this target, the time-to-target metric cannot separate the two budgeted methods.")
    if QT:
        tsh, fsh = QT["shift"]["ours_minus_filecount_targeted"], QT["shift"]["ours_minus_filecount_full_scan"]
        P(f"The query-type split (secondary analysis, Table {tab_no[0] - 1}) shows the same pattern as in the stable "
          f"workload: over the whole shifting run ours is faster on filter and count queries by "
          f"{-tsh['mean_diff']:.1f} ± {tsh['ci95']:.1f} s ({tsh['pct']:+.0f}%, p = {tsh['p']:.3f}) and slower on "
          f"full scans by {fsh['mean_diff']:.1f} ± {fsh['ci95']:.1f} s (p = {fsh['p']:.2f}, not significant).")
    P([("Answer to RQ3. ", "b"),
       f"The policy adapts clearly in what it compacts: after the shift it moves about half its budget to the new "
       f"hot set (against a tenth for the file-count rule) and wastes less compaction on partitions that are not "
       f"queried. "
       + (f"Filter and count queries are {-QT['shift']['ours_minus_filecount_targeted']['pct']:.0f}% faster than with "
          f"the file-count rule. " if QT else "")
       + f"In total cost, however, the difference ({SHIFT['post']['d']:+.1f} s post-shift) is not statistically "
       f"significant with 5 seeds, and neither budgeted method approaches compact-all at this budget."])
else:
    TODO("RQ2 and RQ3 results (run python -m analysis.make_all)")

SUPP = "results/supp"
if os.path.exists(f"{SUPP}/summary_sweep.csv"):
    H2("Supplementary experiments (exploratory)")
    P("The following experiments were added after the main evaluation to test how robust its conclusions are. They "
      "reuse the same code, configurations, seeds (101–105) and machine, and their results are stored separately "
      "(results/supp/). They are exploratory: no parameter was changed, and they did not influence the main analysis.")

    H3("Budget sweep")
    SW = pd.read_csv(f"{SUPP}/summary_sweep.csv")
    PR = pd.read_csv(f"{SUPP}/summary_sweep_paired.csv")

    def sw(scen, m, b, k="J"):
        r = SW[(SW.scenario == scen) & (SW.method == m) & (SW.budget_frac.round(2) == b)].iloc[0]
        return r

    def pr(scen, b, k):
        return PR[(PR.scenario == scen) & (PR.budget_frac.round(2) == b) & (PR.metric == k)].iloc[0]
    rows = []
    for b in (0.10, 0.25, 0.50):
        for m in ("filecount", "ours"):
            s, h = sw("stable", m, b), sw("shift", m, b)
            rows.append([f"{b:.2f}", NAMES[m], f"{s.J_mean:.1f} ± {s.J_ci95:.1f}", f"{h.J_mean:.1f} ± {h.J_ci95:.1f}",
                         f"{s.compact_s_mean:.1f}", f"{s.utilization_mean * 100:.0f}% / {h.utilization_mean * 100:.0f}%"])
    table(["B / C_all", "Method", "J stable, s", "J shifting, s", "Compaction (stable), s", "Budget used (stable / shifting)"],
          rows, [0.7, 1.2, 1.25, 1.25, 1.1, 1.3],
          f"Budget sweep: mean ± 95% CI over 5 seeds (B = 0.25 from the main runs). For reference, no compaction: J = "
          f"{sw('stable', 'none', 0.0).J_mean:.0f} / {sw('shift', 'none', 0.0).J_mean:.0f} s and compact-all: "
          f"{sw('stable', 'all', 0.0).J_mean:.0f} / {sw('shift', 'all', 0.0).J_mean:.0f} s (stable / shifting).")
    figure(f"{SUPP}/figures/supp_budget_sweep.png", "Total cost J against total compaction time for budgets of 0.10, 0.25 and 0.50 × "
           "C_all (mean ± 95% CI, n = 5), with no compaction and compact-all for reference.", width=6.3)
    ps = [pr(sc, b, "J").p for sc in ("stable", "shift") for b in (0.10, 0.25, 0.50)]
    h25, h50 = pr("shift", 0.25, "new_hot_share"), pr("shift", 0.50, "new_hot_share")
    DR = pd.read_csv(f"{SUPP}/summary_drift.csv").set_index(["scenario", "set"])
    d_st, d_sh = (DR.loc[("stable", "sweep"), "ratio_vs_main_mean"] - 1) * 100, (DR.loc[("shift", "sweep"), "ratio_vs_main_mean"] - 1) * 100
    P([("Session drift. ", "b"),
       f"The sweep ran three days after the main runs. Cycle-0 queries, which run before any compaction on identical "
       f"tables, were on average {d_st:.0f}% (stable) and {d_sh:.0f}% (shifting) slower than in the main runs with the "
       f"same seeds, so the machine was measurably slower in this session. Comparisons between ours and the file-count "
       f"rule at the same budget are within one session and are not affected; comparisons across sessions (0.10 and "
       f"0.50 against 0.25, no compaction or compact-all) carry an offset of this size."])
    P(f"At B = 0.10 × C_all ({0.10 * C_ALL_S:.2f} s per cycle) most partitions cost more than one cycle's budget, so "
      f"only {sw('stable', 'ours', 0.10).utilization_mean * 100:.0f}–{sw('stable', 'filecount', 0.10).utilization_mean * 100:.0f}% "
      f"of the budget is used and both methods end up about as costly as no compaction (allowing for the drift). "
      f"Doubling the budget from 0.25 to 0.50 roughly doubles compaction time and lowers J only modestly, at most by "
      f"about the size of the drift (e.g. ours {sw('stable', 'ours', 0.25).J_mean:.0f} → "
      f"{sw('stable', 'ours', 0.50).J_mean:.0f} s, stable); both methods stay far above compact-all "
      f"({sw('stable', 'all', 0.0).J_mean:.0f} s), a gap much larger than the drift. The paired "
      f"difference ours − file-count is not significant at any budget or workload (p ≥ {min(ps):.2f}), and its sign "
      f"changes: at 0.50 ours is {abs(pr('stable', 0.50, 'J').mean_diff):.0f} s better on the stable workload and "
      f"{pr('shift', 0.50, 'J').mean_diff:.0f} s worse on the shifting one. The comparison is therefore inconclusive. "
      f"The adaptation effect, in contrast, holds at both usable budgets: ours spends "
      f"{h25.mean_diff * 100:+.0f} and {h50.mean_diff * 100:+.0f} percentage points more of its post-shift compaction on the "
      f"new hot set than the file-count rule (B = 0.25 and 0.50, p = {h25.p:.3f} and {h50.p:.3f}).")

    if os.path.exists(f"{SUPP}/summary_scalability.csv"):
        H3("Single-machine scalability")
        SC = pd.read_csv(f"{SUPP}/summary_scalability.csv")
        OV = pd.read_csv(f"{SUPP}/summary_scalability_overhead.csv")

        def sc(t, f, c, col="median"):
            return SC[(SC.qtype == t) & (SC.files_per_partition == f) & (SC.cores == c)][col].iloc[0]

        def ov(t, c):
            return OV[(OV.qtype == t) & (OV.cores == c)].small_file_overhead.iloc[0]
        P("We reran a reduced version of the RQ1 microbenchmarks (3 repetitions; 1, 50 and 200 files per partition; "
          "compaction of 10, 100 and 400 files) with Spark local[1], local[2], local[4] and local[8]. local[N] uses N "
          "worker threads in one process on one machine, so this measures single-machine parallelism; it says nothing "
          "about distributed, multi-machine scalability, where network and storage add per-file costs of their own.")
        rows = [[lab, *[f"{sc(t, f, c):.2f}" for c in (1, 2, 4, 8)], f"{sc(t, f, 8, 'speedup_vs_1'):.1f}×"]
                for lab, t, f in [("Filter, f = 1", "filter", 1), ("Filter, f = 200", "filter", 200),
                                  ("Full scan, f = 1", "full_scan", 1), ("Full scan, f = 200", "full_scan", 200),
                                  ("Compaction, 400 files", "compaction", 400)]]
        rows.append(["Small-file overhead, filter (f = 200 / f = 1)", *[f"{ov('filter', c):.1f}×" for c in (1, 2, 4, 8)], ""])
        rows.append(["Small-file overhead, full scan", *[f"{ov('full_scan', c):.0f}×" for c in (1, 2, 4, 8)], ""])
        table(["Median time, s", "local[1]", "local[2]", "local[4]", "local[8]", "Speedup at local[8]"], rows,
              [2.2, 0.8, 0.8, 0.8, 0.8, 1.1], "Single-machine scalability (median of 3 repetitions, main table).")
        figure(f"{SUPP}/figures/supp_scalability.png", "Median time (left, log scale) and speedup over local[1] (right) against the "
               "number of Spark local threads on one machine.", width=6.3)
        P(f"Queries speed up to about local[4] (filter at 200 files {sc('filter', 200, 4, 'speedup_vs_1'):.1f}×, full "
          f"scan at 1 file {sc('full_scan', 1, 4, 'speedup_vs_1'):.1f}×) and mostly gain little beyond; the laptop "
          f"has 4 performance cores. The exception is the full scan over 200 files per partition, which still improved "
          f"from {sc('full_scan', 200, 4):.1f} s to {sc('full_scan', 200, 8):.1f} s at local[8]. Compaction does not scale beyond local[2], since each partition is written as one "
          f"output file. More threads hide part of the small-file cost for single-partition queries (filter overhead "
          f"{ov('filter', 1):.1f}× at local[1], {ov('filter', 8):.1f}× at local[8]), but full scans stay "
          f"{min(ov('full_scan', c) for c in (1, 2, 4, 8)):.0f}–{max(ov('full_scan', c) for c in (1, 2, 4, 8)):.0f}× "
          f"slower at every thread count. The full scan at 200 files speeds up more than linearly from local[1] to "
          f"local[2] ({sc('full_scan', 200, 2, 'speedup_vs_1'):.1f}×); with 3 repetitions we report this as measured "
          f"and do not interpret it. Adding threads therefore does not remove the small-files problem that compaction "
          f"addresses.")

    if os.path.exists(f"{SUPP}/summary_large.csv"):
        H3("Larger data")
        LG = pd.read_csv(f"{SUPP}/summary_large.csv").set_index(["qtype", "files_per_partition"])
        ST = json.load(open(f"{SUPP}/scalability/large_snapshot_stats.json"))
        fs1, fs50 = LG.loc[("full_scan", 1)], LG.loc[("full_scan", 50)]
        P(f"To check that the effect is not an artefact of the small table, we cleaned January–June 2024 with the "
          f"same rules ({ST['rows']:,} rows, {ST['partitions']} daily partitions, {ST['files']:,} files, "
          f"{ST['mb']:.0f} MB, about 5× the main table) and ran the same microbenchmark once at local[4]. A full scan "
          f"takes {fs1.large_median:.2f} s with one file per partition and {fs50.large_median:.1f} s with 50 "
          f"({fs50.large_median / fs1.large_median:.0f}× slower; {fs50.main_median / fs1.main_median:.0f}× on the main "
          f"table). Single-partition queries and compaction are only {(LG.loc[('filter', 1)].large_median / LG.loc[('filter', 1)].main_median - 1) * 100:.0f}–"
          f"{(LG.loc[('compaction', 10)].large_median / LG.loc[('compaction', 10)].main_median - 1) * 100:.0f}% slower than "
          f"on the main table, because each daily partition has a similar size. The small-file penalty therefore "
          f"grows with the number of partitions a query reads, as on the main table.")

    if os.path.exists(f"{SUPP}/summary_ablation.csv"):
        H3("Ablation of the policy's features (shifting workload)")
        AB = pd.read_csv(f"{SUPP}/summary_ablation.csv").set_index("method")
        labels = {"ours": "Ours (full)", "ours_nodecay": "without (a) recency", "ours_notype": "without (b) query type",
                  "ours_noskip": "without (c) skip"}
        rows = [[labels[m], AB.loc[m, "J"], AB.loc[m, "post_J"], AB.loc[m, "new_hot_share_%"] + "%",
                 "–" if m == "ours" else AB.loc[m, "J_minus_ours"]] for m in labels if m in AB.index]
        table(["Variant", "J, s", "Post-shift J, s", "Share on new hot set", "J − full ours (paired)"], rows,
              [1.6, 1.2, 1.2, 1.1, 1.7], "Ablations on the shifting workload, B = 0.25 × C_all, all run in one session with the full policy rerun as a control (mean ± 95% CI, n = 5).")
        AR = pd.read_csv(f"{SUPP}/summary_ablation_runs.csv")
        g = AR.groupby("method")
        J, PJ, HS = g.J.mean(), g.post_J.mean(), g.new_hot_share.mean() * 100
        d_ab = (DR.loc[("shift", "ablation"), "ratio_vs_main_mean"] - 1) * 100
        full = AR[AR.method == "ours"].set_index("seed")

        def pv(m, k):
            x = AR[AR.method == m].set_index("seed")[k]
            return stats.ttest_rel(x.sort_index(), full[k].sort_index()).pvalue
        pj = {m: pv(m, "J") for m in ("ours_nodecay", "ours_notype", "ours_noskip")}
        ppj = {m: pv(m, "post_J") for m in ("ours_nodecay", "ours_notype", "ours_noskip")}
        n_full = AR[AR.method == "ours"].n_compactions.mean()
        ov_full = AR[AR.method == "ours"].n_overshoot.mean()
        P(f"Each ablation removes one feature from the policy; everything else, including the budget, is unchanged. "
          f"This session was much slower than the main runs (cycle-0 queries {d_ab:.0f}% slower), so the full policy "
          f"was rerun in the same session as a control, and all comparisons in Table {tab_no[0]} are within that session. The "
          f"control itself shows how strongly the machine state matters: its J was {J['ours']:.0f} s instead of "
          f"207.8 s in the main runs, it made {n_full:.1f} instead of 22.4 compactions, and it overshot the budget in "
          f"{ov_full:.1f} cycles instead of none, because the cost model, fitted when the machine was faster, now "
          f"underestimated compaction cost.")
        P(f"Within this session none of the ablations is significantly different from the full policy in total cost "
          f"(paired p = {min(pj.values()):.2f}–{max(pj.values()):.2f}). The only clear effect is on adaptation: without "
          f"recency weighting (a) the share of post-shift compaction on the new hot set drops from {HS['ours']:.0f}% to "
          f"{HS['ours_nodecay']:.0f}%, since all past queries count equally and the old hot set keeps winning; yet its "
          f"post-shift J was not higher ({PJ['ours_nodecay']:.0f} vs {PJ['ours']:.0f} s, p = {ppj['ours_nodecay']:.2f}). "
          f"Removing the skip test (c) or the per-query-type benefit (b) changed J by {J['ours_noskip'] - J['ours']:+.0f} "
          f"and {J['ours_notype'] - J['ours']:+.0f} s, well within the noise. The ablations are therefore inconclusive: "
          f"at this budget, with full scans dominating query time, the three features change what the policy compacts "
          f"but not measurably what the workload costs, consistent with the main results.")

H2("Discussion")
H3("When not to compact")
if DEC is not None:
    P(f"The decision logs show that the policy often decides not to compact. Per cycle it considered about "
      f"{DEC['per_cycle']:.0f} fragmented partitions; it skipped about {DEC['nw_per_cycle']:.0f} of them as not worth "
      f"it ({DEC['nw_share'] * 100:.0f}% of all decisions), compacted {DEC['ours_comp']:.1f}, and the rest did not fit "
      f"the budget. The skipped partitions are those with few extra files or with a low recent access rate, where "
      f"H = {pol['ours']['horizon']} cycles of expected saving do not repay the compaction cost; the file-count rule "
      f"has no such test and its candidates are only ever rejected for lack of budget. The pilot tuning points the "
      f"same way: with a short horizon (H = 2) the policy skips too much and J rose by up to 16%, so here declining to "
      f"compact is useful only when it does not starve the full scans. The untargeted-compaction metric shows the "
      f"intended effect: compact-all spends {R3.loc['all'].untargeted_compact_s_mean:.0f} s after the shift on "
      f"partitions that filter and count queries do not touch, the file-count rule "
      f"{R3.loc['filecount'].untargeted_compact_s_mean:.1f} s and ours {R3.loc['ours'].untargeted_compact_s_mean:.1f} s. "
      f"In this workload, though, that saving is small compared with the full-scan slowdown, so compacting "
      f"everything once was the cheapest strategy overall: the clearest case for not compacting is a partition that "
      f"is neither scanned nor filtered, and our full-scan-heavy mix had none.")
    sa = SM[SM.scenario == "stable"].set_index("method")
    saved = sa.loc["none", "Q_mean"] - sa.loc["all", "Q_mean"]
    P(f"The skip test (c) is also conservative. It counts the expected saving over only H = "
      f"{pol['ours']['horizon']} cycles, although files removed by a compaction stay removed for the rest of the run. "
      f"Compact-all spent {sa.loc['all', 'C_mean']:.0f} s on compaction and saved about {saved:.0f} s of query time "
      f"compared with no compaction, a return of about {saved / sa.loc['all', 'C_mean']:.1f} to 1 (stable workload). "
      "So in this setup many of the partitions the policy skipped as not worth it would probably have paid off.")
else:
    TODO("Decision-log analysis")
H3("Relation to previous work")
P("AutoComp [1] automates when and what to compact but does not weigh how often data is read; Smart Compaction [2] "
  "predicts the utility of compaction from table metadata alone; PTO [3] uses the workload to optimise the table "
  "layout. Our policy sits between these: like [2] it estimates whether compaction pays off, but from measured "
  "query costs and the recent workload, and unlike [1] and [3] it decides per partition under an explicit, shared "
  "time budget.")
H3("Relevance to big data systems and scalability")
P("The small-files problem is a problem of scale in the number of files, not in the amount of data. Every file "
  "carries a fixed cost no matter how small it is: it has to be listed, opened and its Parquet footer read, and it "
  "usually becomes its own unit of work for the Spark scheduler. In HDFS every file and block is also an object in "
  "the NameNode's memory (about 150 bytes each [7]), and on object stores such as Amazon S3 every file adds list and "
  "read requests with network latency. Tables that are fed by frequent small batches, such as streaming or hourly "
  "ingestion, therefore collect millions of files, and table formats such as Delta Lake and Iceberg ship compaction "
  "commands for this reason. Deciding which partitions to compact with limited compute is a data-management "
  "question, not a machine-learning one: the only fitted models in this project are linear regressions with at most "
  "three coefficients.")
if CM and QT:
    qs = QT["stable"]["methods"]
    P(f"Our experiments show this mechanism at a small scale. On a local NVMe disk each extra file added only about "
      f"{CM['full_scan'][1] * 1000:.1f} ms to a full scan and {CM['filter'][1] * 1000:.1f} ms to a filter query "
      f"(Table 2), yet without compaction the table grew to about 3,800 files and full scans took "
      f"{qs['none']['full_scan_s'] / qs['all']['full_scan_s']:.1f}× as long in total as with compact-all "
      f"({qs['none']['full_scan_s']:.0f} s against {qs['all']['full_scan_s']:.0f} s on the stable workload).")
P("The main experiment does not show how this scales: the table is 122 MB and all timings come from one laptop in "
  "Spark local mode. The supplementary experiments add thread counts on one machine and a 5× larger table, but no "
  "experiment used more than one machine. On a cluster with remote storage the "
  "per-file cost is typically higher, which would make both the slowdown and the value of compaction larger; with "
  "larger partitions the compaction cost would also depend more on the data volume (the MB term of our cost model, "
  "which was small here because every partition is only 2–3 MB). The policy does not depend on these numbers: on "
  "another system one would rerun the RQ1 microbenchmarks and refit the cost model. Finally, our compaction does not "
  "use Spark's parallelism well: each partition is rewritten by its own Spark job into one file (one task), and "
  "partitions are compacted one after another, so three of the four cores are idle during compaction. Compacting "
  "several partitions at once would lower the compaction cost of every method, compact-all most of all.")
H3("Limitations")
bullets(["Scale: the main experiment ran on a single machine in Spark local mode with a 122 MB table (see above).",
         "Plain Parquet with our own compaction routine rather than Delta Lake or Iceberg OPTIMIZE; transaction-log "
         "overheads of those systems are not included. The compaction timer also includes our row-count check of the "
         "Parquet footers, which adds a small per-file cost that those systems do not have.",
         "Operating-system page cache: freshly written files may still be in memory, which can favour methods that "
         "compact more data. We did not measure this effect separately.",
         "Five evaluation seeds: differences of a few seconds between the budgeted methods cannot be resolved; the "
         "supplementary budget sweep (0.10–0.50 × C_all) did not resolve them either.",
         "Machine drift between sessions: the supplementary runs were 5–24% slower before any compaction than the main "
         "runs; we therefore compare only within a session, or state the offset.",
         "Scalability was measured only with Spark local threads on one laptop (supplementary experiment); distributed, "
         "multi-machine behaviour was not tested.",
         "Workload design favours the file-count rule: full scans are 15% of the queries but about three quarters of "
         "the query time, and the stable hot set contains the dates that receive new data every cycle. The file-count "
         "threshold (N = 20) was not tuned, whereas λ and H of our policy were tuned on the pilot seeds; since every "
         "partition starts with at least 24 files, the rule in practice means \"most files first\".",
         "The query-type split in the Results is a secondary analysis that was not planned before the runs.",
         "Synthetic workload (Zipf hot set with one abrupt shift) and a linear cost model fitted once before the runs; "
         "gradual drift or very different query mixes may behave differently.",
         "Soft budget: a running compaction cannot be stopped, so single cycles can exceed B; overshoot is repaid "
         "from later cycles and reported, and a run can end with unpaid debt.",
         "Windows file locking occasionally delayed a folder rename; the retries are inside the timed region and "
         "were counted for every run."])

# ---------------------------------------------------------------- 4 Conclusion
H1("Conclusion")
P("Small files make Spark queries on Parquet several times slower (3× for single-partition queries and 34× for full "
  "scans at 200 files per partition), and both query and compaction cost are predicted well by a linear model in the "
  "number of files (RQ1). Using that model, our budget-aware policy chooses partitions by recency-weighted, "
  "per-query-type benefit and skips compactions that do not pay off. Under a budget of a quarter of compact-all's "
  "compaction time it stays within the budget and reduces total cost by about 23% compared with no compaction, but "
  "in total cost it is statistically tied with a simple file-count rule (RQ2). After a workload shift it adapts "
  "clearly, spending about half its budget on the new hot partitions instead of about a tenth, yet the gain in total "
  "cost is small and not significant with 5 seeds (RQ3).")
if QT:
    P(f"What the policy does achieve is better choices for the queries it was designed for. Filter and count queries "
      f"were {-QT['stable']['ours_minus_filecount_targeted']['pct']:.0f}% (stable) and "
      f"{-QT['shift']['ours_minus_filecount_targeted']['pct']:.0f}% (shifting workload) faster than with the "
      "file-count rule, in every seed. This gain did not show in total cost because full scans, which read every "
      "partition and so reward any compaction, made up about three quarters of the query time, and our policy left "
      "slightly more files for them. We found this in a secondary analysis after the runs, so it should be confirmed "
      "with a workload that was designed for it.")
P("The expected result therefore held only in part. Query performance close to compact-all was not reached: with "
  "full scans this frequent, every fragmented partition slows the workload down, and compacting everything once, at "
  "the start, was the cheapest strategy overall. On such a table it is rarely better not to compact, and a budget "
  "this small is the main limitation, not the choice of partitions. Choosing which partitions not to compact can "
  "pay off when large parts of the table are rarely read, which our workload did not test.")
P("Supplementary experiments support this reading: doubling the budget to 0.50 × C_all lowers J only modestly for "
  "either budgeted method and leaves the comparison between them inconclusive, while the policy's shift towards the "
  "new hot set is consistent across budgets; removing any one of its three features did not change its cost measurably. More Spark threads on one machine speed queries up to about 3× but do not remove "
  "the small-file penalty of full scans, and on a 5× larger table (January–June 2024) the penalty is of the same size.")
P([("Future work. ", "b"),
   "A workload with fewer full scans; a horizon "
   "that accounts for how long a compaction keeps paying off; compacting several partitions in parallel; and "
   "experiments on a Spark cluster with HDFS or object storage, with larger data and Delta Lake or Iceberg compaction."])

# ---------------------------------------------------------------- References
H1("References", numbered=False)
refs = ["A. Gruenheid et al., \"AutoComp: Automated Data Compaction for Log-Structured Tables in Data Lakes,\" in Proc. ACM SIGMOD, 2025.",
        "J. A. Cutura and S. Prakash, \"Smart Compaction: Predicting Compaction Utility from Lakehouse Table Metadata,\" arXiv:2608.08639, 2026.",
        "V. V. Meduri, D. Kreismann, R. Barber and B. Reinwald, \"PTO: A Workload-driven Predictive Table Optimizer for Lakehouse Systems,\" in Proc. ACM SIGMOD, 2026.",
        "M. Zaharia et al., \"Apache Spark: A Unified Engine for Big Data Processing,\" Communications of the ACM, vol. 59, no. 11, pp. 56–65, 2016.",
        "Apache Software Foundation, \"Apache Parquet.\" [Online]. Available: https://parquet.apache.org/ (accessed 10 Dec. 2026).",
        "NYC Taxi & Limousine Commission, \"TLC Trip Record Data.\" [Online]. Available: https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page (accessed 10 Dec. 2026).",
        "T. White, \"The Small Files Problem,\" Cloudera Engineering Blog, Feb. 2009. [Online]. Available: https://blog.cloudera.com/the-small-files-problem/"]
for i, r in enumerate(refs, 1):
    p = P(f"[{i}] {r}", align="left")
    p.paragraph_format.left_indent = Inches(0.35); p.paragraph_format.first_line_indent = Inches(-0.35)
P([("Code and data availability. ", "b"),
   "All code, configurations, event logs and analysis scripts: https://github.com/rasadli/when-not-to-compact"], align="left")

doc.save(OUT)
print("wrote", OUT, "| figures:", fig_no[0], "tables:", tab_no[0])
