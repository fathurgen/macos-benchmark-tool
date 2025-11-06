import sys
import json
import os

# Usage: python convert_bench_to_baseline.py input_bench_result.json output_baseline_config.json

def main():
    if len(sys.argv) < 3:
        print("Usage: python convert_bench_to_baseline.py <input_bench_result.json> <output_baseline_config.json>")
        sys.exit(1)

    input_path = sys.argv[1]
    output_path = sys.argv[2]

    if not os.path.exists(input_path):
        print(f"Input file not found: {input_path}")
        sys.exit(2)

    with open(input_path, "r", encoding="utf-8") as f:
        bench_data = json.load(f)

    # Extract results section and convert to baseline format
    results = bench_data.get("results", {})
    metadata = bench_data.get("metadata", {})

    baseline = {}
    for metric, vals in results.items():
        # Default type/unit detection
        if "median_throughput_MBps" in vals:
            # Throughput metric
            baseline[metric] = {
                "type": "throughput",
                "unit": "MB/s",
                "baseline": vals["median_throughput_MBps"]
            }
        elif "median_ms" in vals:
            # Time metric
            baseline[metric] = {
                "type": "time",
                "unit": "ms",
                "baseline": vals["median_ms"]
            }
        else:
            # Unknown metric type, fallback
            baseline[metric] = {
                "type": "unknown",
                "unit": "unknown",
                "baseline": None
            }

    output = {
        "baseline": baseline,
        "metadata": {
            "device": metadata.get("host", "Unknown device"),
            "source": ["Converted from bench_result.json"],
            "note": "Baseline values generated from benchmark result."
        }
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)
    print(f"Baseline config written to {output_path}")

if __name__ == "__main__":
    main()
