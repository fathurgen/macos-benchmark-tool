#!/usr/bin/env python3
"""
visualize_bench_json.py

Usage:
  python3 visualize_bench_json.py results_summary.json [outdir] [baseline_file.json]

Reads summary JSON produced by summarize_bench_json.py (contains "summary" mapping).
Optionally reads baseline_file.json to compare test results vs that baseline.
Generates:
 - scores_bar.png (test scores)
 - comparison_percent.png (test % of baseline)
 - comparison_throughput.png (baseline vs test MB/s)
 - comparison_time.png (baseline vs test ms)
 - report.html (embeds images + table)
"""
import sys, os, json, math
import pandas as pd
import matplotlib.pyplot as plt
import html as htmlmod

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def baseline_to_normalized(b):
    """ Normalize baseline entry: convert GB/s -> MB/s for throughput """
    if not b:
        return None
    t = b.get("type")
    unit = b.get("unit","")
    val = b.get("baseline")
    if val is None:
        return {"type": t, "unit": unit, "baseline": None}
    if t == "throughput":
        if isinstance(unit, str) and unit.upper().startswith("GB"):
            return {"type": "throughput", "unit": "MB/s", "baseline": float(val) * 1024.0}
        else:
            return {"type": "throughput", "unit": unit or "MB/s", "baseline": float(val)}
    else:
        return {"type": t, "unit": unit or "ms", "baseline": float(val)}

def find_baseline_for_metric(metric_key, merged_baselines, metric_detail=None):
    """ Try exact match, otherwise substring match. """
    if metric_key in merged_baselines:
        return merged_baselines[metric_key]
    if metric_detail:
        for k,v in merged_baselines.items():
            if k in metric_key or k in metric_detail:
                return v
    for k,v in merged_baselines.items():
        if k in metric_key:
            return v
    return None

def ensure_outdir(path):
    os.makedirs(path, exist_ok=True)
    return os.path.abspath(path)

def plot_and_save_bar(labels, values, ylabel, title, outpath):
    plt.figure(figsize=(12, max(4, len(labels) * 0.35)))
    x = range(len(labels))
    plt.bar(x, values)
    plt.xticks(x, labels, rotation=45, ha='right')
    plt.ylabel(ylabel)
    plt.title(title)
    plt.tight_layout()
    plt.savefig(outpath)
    plt.close()

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 visualize_bench_json.py results_summary.json [outdir] [baseline_file.json]")
        sys.exit(1)

    in_json = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else "bench_plots_compare"
    baseline_file = sys.argv[3] if len(sys.argv) > 3 else None

    outdir = ensure_outdir(outdir)

    # load summary JSON (expected structure: { "metadata":..., "baselines_used":..., "summary": {metric: {...}} })
    j = load_json(in_json)
    summary = j.get("summary") if "summary" in j else j.get("summary", {})
    # if input used different key name try top-level 'summary' or 'summary'
    if not summary:
        # maybe the file is the earlier summary format: summary = data["summary"]
        summary = j.get("summary", {})

    # load baseline override if provided
    user_baselines = {}
    if baseline_file:
        try:
            ub = load_json(baseline_file)
            # baseline file may be wrapper {"baseline": {...}, "metadata":...} or direct map
            user_baselines = ub.get("baseline") if isinstance(ub, dict) and "baseline" in ub else ub
            print(f"Loaded baseline file: {baseline_file}")
        except Exception as e:
            print("Warning: can't load baseline file:", e)
            user_baselines = {}

    # merged baselines: prefer user_baselines > baselines_used in summary JSON > {}
    base_from_summary = j.get("baselines_used", {}) if j.get("baselines_used") else {}
    merged = {}
    # start with summary baselines
    if isinstance(base_from_summary, dict):
        for k,v in base_from_summary.items():
            merged[k] = v
    # override/add user baselines
    if isinstance(user_baselines, dict):
        for k,v in user_baselines.items():
            merged[k] = v

    # fallback minimal baseline if still empty
    if not merged:
        merged = {
            "cpu_single": {"type":"time","unit":"ms","baseline":800},
            "disk_seq_read": {"type":"throughput","unit":"MB/s","baseline":500}
        }

    # Build comparison rows
    rows = []
    for metric, v in summary.items():
        median_ms = v.get("median_ms")
        median_thr = v.get("median_throughput_MBps") or v.get("median_throughput") or v.get("median_throughput_MB/s")
        detail = v.get("detail") if isinstance(v, dict) else ""
        # convert to floats where possible
        try:
            median_ms_f = float(median_ms) if median_ms not in (None,"") else None
        except:
            median_ms_f = None
        try:
            median_thr_f = float(median_thr) if median_thr not in (None,"") else None
        except:
            median_thr_f = None

        # find baseline entry
        b_entry = find_baseline_for_metric(metric, merged, metric_detail=detail)
        used_baseline = baseline_to_normalized(b_entry) if b_entry else None

        # compute perf percent
        perf_pct = None
        score_metric = None
        if used_baseline:
            if used_baseline.get("type") == "throughput" and median_thr_f is not None and used_baseline.get("baseline"):
                perf_pct = (median_thr_f / float(used_baseline["baseline"])) * 100.0
                score_metric = max(0, min(100, int(round(perf_pct))))
            elif used_baseline.get("type") == "time" and median_ms_f is not None and float(median_ms_f) > 0:
                perf_pct = (float(used_baseline["baseline"]) / median_ms_f) * 100.0
                score_metric = max(0, min(100, int(round(perf_pct))))

        # label: metric:detail jika detail ada, jika tidak hanya metric
        label = metric if not detail or str(detail).lower() == "none" else f"{metric}:{detail}"

        rows.append({
            "metric": metric,
            "detail": detail,
            "label": label,
            "median_ms": median_ms_f,
            "median_throughput_MBps": median_thr_f,
            "baseline": used_baseline,
            "perf_pct": round(perf_pct,2) if perf_pct is not None else 0.0,
            "score_metric": score_metric if score_metric is not None else 0
        })

    df = pd.DataFrame(rows)
    # sort by perf_pct descending
    df_sorted = df.sort_values("perf_pct", ascending=False, na_position="last")

    # --- Plot 1: perf_pct bar ---
    png1 = os.path.join(outdir, "comparison_percent.png")
    if df_sorted['perf_pct'].notna().any():
        labels = df_sorted['label'].tolist()
        vals = df_sorted['perf_pct'].tolist()
        plot_and_save_bar(labels, vals, "Performance (% of baseline)", "Performance % vs Baseline (100% = baseline)", png1)
    else:
        png1 = None

    # --- Plot 2: throughput comparison (baseline vs test) ---
    thr_df = df[df['median_throughput_MBps'].notna()].copy()
    png2 = os.path.join(outdir, "comparison_throughput.png")
    if not thr_df.empty:
        # clean detail and labels
        thr_df['detail'] = thr_df.get('detail', '').fillna('').astype(str)
        labels = (thr_df['metric'].astype(str) + ':' + thr_df['detail']).tolist()
        labels = [lab[:-1] if lab.endswith(':') else lab for lab in labels]

        # turn values to floats, replace missing with 0
        test_vals = [float(x) if (x is not None and str(x) != '') else 0.0 for x in thr_df['median_throughput_MBps'].tolist()]
        baseline_vals = []
        for _, r in thr_df.iterrows():
            b = r['baseline'] if isinstance(r['baseline'], dict) else {}
            bval = b.get('baseline') if isinstance(b, dict) else None
            # convert GB->MB if needed (some baselines may already normalized)
            bunit = b.get('unit','') if isinstance(b, dict) else ''
            if bval is None or bval == '':
                baseline_vals.append(0.0)
            else:
                try:
                    bv = float(bval)
                    if isinstance(bunit, str) and bunit.upper().startswith('GB'):
                        bv = bv * 1024.0
                    baseline_vals.append(bv)
                except:
                    baseline_vals.append(0.0)

        # plotting (side-by-side)
        x = list(range(len(labels)))
        plt.figure(figsize=(12, max(4, len(labels)*0.35)))
        plt.bar([i-0.2 for i in x], baseline_vals, width=0.4, label='Baseline (MB/s)')
        plt.bar([i+0.2 for i in x], test_vals, width=0.4, label='Test (MB/s)')
        plt.xticks(x, labels, rotation=45, ha='right')
        plt.ylabel('MB/s')
        plt.title('Throughput: Baseline vs Test')
        plt.legend()
        plt.tight_layout()
        plt.savefig(png2)
        plt.close()
    else:
        png2 = None

    # --- Plot 3: time comparison (baseline ms vs test ms) ---
    time_df = df[df['median_ms'].notna()].copy()
    png3 = os.path.join(outdir, "comparison_time.png")
    if not time_df.empty:
        time_df['detail'] = time_df['detail'].fillna('').astype(str)
        labels = (time_df['metric'].astype(str) + ':' + time_df['detail']).tolist()
        labels = [lab[:-1] if lab.endswith(':') else lab for lab in labels]

        test_vals = [float(x) if (x is not None and str(x) != '') else 0.0 for x in time_df['median_ms'].tolist()]
        baseline_vals = []
        for _, r in time_df.iterrows():
            b = r['baseline'] if isinstance(r['baseline'], dict) else {}
            bval = b.get('baseline') if isinstance(b, dict) else None
            if bval is None or bval == '':
                baseline_vals.append(0.0)
            else:
                try:
                    baseline_vals.append(float(bval))
                except:
                    baseline_vals.append(0.0)

        x = list(range(len(labels)))
        plt.figure(figsize=(12, max(4, len(labels)*0.35)))
        plt.bar([i-0.2 for i in x], baseline_vals, width=0.4, label='Baseline (ms)')
        plt.bar([i+0.2 for i in x], test_vals, width=0.4, label='Test (ms)')
        plt.xticks(x, labels, rotation=45, ha='right')
        plt.ylabel('ms (lower better)')
        plt.title('Time metrics: Baseline vs Test (lower is better)')
        plt.legend()
        plt.tight_layout()
        plt.savefig(png3)
        plt.close()
    else:
        png3 = None

    # --- Plot 4: Score bar (diambil dari perbandingan baseline, bukan field score) ---
    score_png = os.path.join(outdir, "scores_bar.png")
    labels = df_sorted['label'].tolist()
    values = df_sorted['score_metric'].tolist()
    if any(values):
        plot_and_save_bar(labels, values, "Score (0-100)", "Benchmark Score per Metric", score_png)
    else:
        score_png = None

    # Write HTML report
    html_path = os.path.join(outdir, "comparison_report.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write("<!doctype html><html><head><meta charset='utf-8'><title>Comparison Report</title></head><body>")
        f.write("<h1>Benchmark Comparison Report</h1>")
        f.write(f"<p>Input summary: {htmlmod.escape(in_json)}</p>")
        if baseline_file:
            f.write(f"<p>Baseline override file: {htmlmod.escape(baseline_file)}</p>")
        if png1:
            f.write("<h2>Performance % of baseline</h2>")
            f.write(f"<img src='{os.path.basename(png1)}' style='max-width:100%'><br/>")
        if png2:
            f.write("<h2>Throughput: Baseline vs Test</h2>")
            f.write(f"<img src='{os.path.basename(png2)}' style='max-width:100%'><br/>")
        if png3:
            f.write("<h2>Time metrics: Baseline vs Test</h2>")
            f.write(f"<img src='{os.path.basename(png3)}' style='max-width:100%'><br/>")
        if score_png:
            f.write("<h2>Scores per metric</h2>")
            f.write(f"<img src='{os.path.basename(score_png)}' style='max-width:100%'><br/>")

        f.write("<h2>Data table</h2>")
        f.write("<table border='1' cellpadding='6' cellspacing='0'><thead><tr><th>metric</th><th>detail</th><th>median_ms</th><th>median_throughput_MBps</th><th>baseline_unit</th><th>baseline_value</th><th>perf_pct</th></tr></thead><tbody>")
        for _, row in df.iterrows():
            b = row['baseline'] if isinstance(row['baseline'], dict) else {}
            unit = b.get("unit","")
            val = b.get("baseline","")
            f.write("<tr>")
            f.write(f"<td>{htmlmod.escape(str(row['metric']))}</td>")
            f.write(f"<td>{htmlmod.escape(str(row.get('detail','')))}</td>")
            f.write(f"<td>{htmlmod.escape(str(row.get('median_ms','')))}</td>")
            f.write(f"<td>{htmlmod.escape(str(row.get('median_throughput_MBps','')))}</td>")
            f.write(f"<td>{htmlmod.escape(str(unit))}</td>")
            f.write(f"<td>{htmlmod.escape(str(val))}</td>")
            f.write(f"<td>{htmlmod.escape(str(row.get('perf_pct','')))}</td>")
            f.write("</tr>")
        f.write("</tbody></table>")
        f.write("</body></html>")

    print("Generated plots and report in:", outdir)
    print("Open:", html_path)

if __name__ == "__main__":
    main()
