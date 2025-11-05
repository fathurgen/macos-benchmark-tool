#!/bin/bash
set -e

# -------------------------------
#  Automatic benchmark runner
# -------------------------------
# Usage:
#   ./run.sh baseline_config.json
# -------------------------------

BASELINE_CONFIG=$1

if [ -z "$BASELINE_CONFIG" ]; then
  echo "Usage: $0 baseline_config.json"
  exit 1
fi

echo "🚀 Starting benchmark pipeline..."
echo "Baseline config: $BASELINE_CONFIG"
echo "----------------------------------"

# Ensure paths
mkdir -p output result

# 1️⃣ Run macOS benchmark script
echo "🏁 Running macOS benchmark..."
chmod +x macos_benchmark.sh
./macos_benchmark.sh output/bench_result.json 3 

if [ ! -f output/bench_result.json ]; then
  echo "❌ Benchmark result not found: output/bench_result.json"
  exit 1
fi

# 2️⃣ Summarize benchmark results
echo "📊 Summarizing benchmark results..."
python3 summarize_bench.py output/bench_result.json output/summary_result.json baseline/$BASELINE_CONFIG

if [ ! -f output/summary_result.json ]; then
  echo "❌ Summary result not found: output/summary_result.json"
  exit 1
fi

# 3️⃣ Visualize results and compare with baseline
echo "📈 Generating comparison charts..."
python3 visualize_bench.py output/summary_result.json result

if ls result/*.png >/dev/null 2>&1; then
  echo "✅ Charts generated in ./result/"
else
  echo "⚠️ No charts found in ./result/"
fi

rm -r ./bench_tmp
echo "✅ deleting temp directory completed successfully!"


echo "----------------------------------"
echo "🏆 Benchmark pipeline completed successfully!"
