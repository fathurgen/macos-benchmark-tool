#!/usr/bin/env python3
"""
summarize_bench_json.py

Usage:
  python3 summarize_bench_json.py <input_bench.json> <out_summary.json> [baseline_file.json]

- input_bench.json: produced by macos_benchmark_json.sh (contains keys: results, baseline, metadata)
- out_summary.json: output summary (scores computed)
- baseline_file.json: optional baseline JSON to override/augment baseline from input
"""

import sys, json, os, math

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def extract_baseline_map(bdict):
    """
    Accepts either:
      - top-level mapping of metrics -> {type, unit, baseline}
      - or wrapper { "baseline": { ... }, "metadata": {...} }
    Returns mapping metric -> entry
    """
    if not isinstance(bdict, dict):
        return {}
    if "baseline" in bdict and isinstance(bdict["baseline"], dict):
        return bdict["baseline"]
    # otherwise assume dict itself is mapping
    # but ensure values look like baseline entries
    return bdict

def ensure_baseline_entry_types(entry):
    # ensure keys: type, unit, baseline exist in entry; otherwise leave as-is
    if not isinstance(entry, dict):
        return entry
    return entry

def convert_baseline_to_mbps(b_entry):
    """Return (type, unit, baseline_in_MBps_or_ms)
       For throughput baseline with unit GB/s, convert to MB/s (x1024).
    """
    if not b_entry:
        return None, None, None
    t = b_entry.get("type")
    unit = b_entry.get("unit", "")
    val = b_entry.get("baseline")
    if val is None:
        return t, unit, None
    try:
        if t == "throughput":
            # convert baseline to MB/s if unit says GB/s
            if isinstance(unit, str) and unit.upper().startswith("GB"):
                return t, "MB/s", float(val) * 1024.0
            return t, unit, float(val)
        elif t == "time":
            return t, unit, float(val)
    except Exception:
        return t, unit, val
    return t, unit, val

def compute_score_for_metric(median_ms, median_thr_mb_s, baseline_entry):
    """
    baseline_entry is dict {type, unit, baseline}
    If baseline.type == 'throughput' -> score = median_thr / baseline * 100 (clamped 0..100)
    If baseline.type == 'time' -> score = baseline / median_ms * 100 (clamped)
    If baseline_entry missing or metrics missing -> None
    """
    if not baseline_entry:
        return None
    t = baseline_entry.get("type")
    unit = baseline_entry.get("unit","")
    bval = baseline_entry.get("baseline")
    if bval is None:
        return None
    try:
        if t == "throughput":
            if median_thr_mb_s is None:
                return None
            # baseline may be in MB/s (we try to treat bval as MB/s)
            baseline_mb = float(bval)
            if baseline_mb <= 0:
                return None
            raw = (median_thr_mb_s / baseline_mb) * 100.0
            return max(0, min(100, int(round(raw))))
        elif t == "time":
            if median_ms is None:
                return None
            baseline_ms = float(bval)
            if median_ms <= 0:
                return None
            raw = (baseline_ms / median_ms) * 100.0
            return max(0, min(100, int(round(raw))))
    except Exception:
        return None
    return None

def main():
    if len(sys.argv) < 3:
        print("Usage: python3 summarize_bench_json.py input_bench.json out_summary.json [baseline.json]")
        sys.exit(1)

    input_path = sys.argv[1]
    out_path = sys.argv[2]
    baseline_path = sys.argv[3] if len(sys.argv) > 3 else None

    if not os.path.exists(input_path):
        print("Error: input file not found:", input_path); sys.exit(2)

    data = load_json(input_path)

    # input may contain 'results' and 'baseline' keys (as produced by macos_benchmark_json.sh)
    results = data.get("results", {})
    input_baselines = extract_baseline_map(data.get("baseline", {}))

    # load optional baseline override file (if exists)
    user_baselines = {}
    if baseline_path:
        if not os.path.exists(baseline_path):
            print("Warning: baseline file not found:", baseline_path)
        else:
            try:
                ub = load_json(baseline_path)
                # The baseline file might be wrapper {"baseline": {...}, "metadata": {...}}
                user_baselines = extract_baseline_map(ub)
                print(f"Loaded baseline overrides from {baseline_path}")
            except Exception as e:
                print("Warning: failed reading baseline file:", e)

    # Merge baselines: precedence order -> user_baselines > input_baselines
    merged_baselines = {}
    # start with input_baselines (if any)
    for k, v in input_baselines.items():
        merged_baselines[k] = ensure_baseline_entry_types(v)
    # override/add with user baselines
    for k, v in user_baselines.items():
        merged_baselines[k] = ensure_baseline_entry_types(v)

    # If merged_baselines is empty, fallback to some reasonable defaults (optional)
    if not merged_baselines:
        # minimal fallback to avoid crash
        merged_baselines = {
            "cpu_single": { "type": "time", "unit": "ms", "baseline": 800 },
            "cpu_multi":  { "type": "time", "unit": "ms", "baseline": 1200 }
        }

    # Build summary
    summary = {}
    for metric, vals in results.items():
        # vals may include 'median_ms', 'median_throughput_MBps' (as created by the bash tool)
        median_ms = vals.get("median_ms")
        median_thr = None
        # several possible key names for throughput: median_throughput_MBps, median_throughput, median_throughput_MB/s
        if "median_throughput_MBps" in vals:
            median_thr = vals.get("median_throughput_MBps")
        elif "median_throughput" in vals:
            median_thr = vals.get("median_throughput")
        elif "median_throughput_MB/s" in vals:
            median_thr = vals.get("median_throughput_MB/s")

        # try convert to float or None
        try:
            median_ms = float(median_ms) if median_ms is not None and str(median_ms) != "" else None
        except:
            median_ms = None
        try:
            median_thr = float(median_thr) if median_thr is not None and str(median_thr) != "" else None
        except:
            median_thr = None

        # Determine baseline to use for this metric (merged_baselines keys may match metric or be substring)
        baseline_entry = merged_baselines.get(metric)
        if baseline_entry is None:
            # try substring match in keys (helpful if metrics have suffixes)
            for k in merged_baselines.keys():
                if k in metric or k in (vals.get("detail") or ""):
                    baseline_entry = merged_baselines[k]
                    break

        # Normalize baseline entry numeric value (if unit is GB/s convert to MB/s for throughput)
        used_baseline = None
        if baseline_entry:
            btype = baseline_entry.get("type")
            bunit = baseline_entry.get("unit","")
            bval = baseline_entry.get("baseline")
            # convert if throughput in GB/s -> MB/s
            if btype == "throughput" and isinstance(bval, (int,float)):
                if isinstance(bunit, str) and bunit.upper().startswith("GB"):
                    normalized_val = float(bval) * 1024.0
                    used_baseline = { "type": btype, "unit": "MB/s", "baseline": normalized_val }
                else:
                    # assume baseline already MB/s
                    used_baseline = { "type": btype, "unit": bunit or "MB/s", "baseline": float(bval) }
            else:
                # time or unknown
                used_baseline = { "type": btype, "unit": bunit, "baseline": bval }

        # compute score
        score = compute_score_for_metric(median_ms, median_thr, used_baseline)

        summary[metric] = {
            "median_ms": round(median_ms,3) if median_ms is not None else None,
            "median_throughput_MBps": round(median_thr,3) if median_thr is not None else None,
            "baseline_used": used_baseline,
            "score": score
        }

    output = {
        "metadata": data.get("metadata", {}),
        "baselines_used": merged_baselines,
        "summary": summary
    }

    # write JSON result
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print("Wrote summary to", out_path)
    # optionally write CSV if desired (not requested here)
    # end

if __name__ == "__main__":
    main()
