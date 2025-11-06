#!/usr/bin/env bash
# macos_benchmark_json.sh
# Usage: ./macos_benchmark_json.sh [out.json] [iterations] [workdir]
set -euo pipefail

OUT=${1:-bench_results.json}
ITER=${2:-3}
WORKDIR=${3:-./bench_tmp}
PYTHON=${PYTHON:-python3}
CPU_WORKERS=${CPU_WORKERS:-$(getconf _NPROCESSORS_ONLN || echo 1)}
DD_SIZE_MB=${DD_SIZE_MB:-512}
SMALL_IO_FILES=${SMALL_IO_FILES:-200}

timestamp_ms() { $PYTHON - <<'PY'
import time; print(int(time.time()*1000))
PY
}

ensure_prereqs() {
  command -v $PYTHON >/dev/null 2>&1 || { echo "python3 required"; exit 1; }
  command -v dd >/dev/null 2>&1 || { echo "dd required"; exit 1; }
}

# helper to run python snippet and capture stdout (no here-doc in subshell)
run_py() {
  $PYTHON - <<'PY'
$1
PY
}

# collect raw rows in temporary CSV-like file
TMP=$(mktemp)
echo "metric,detail,iter,ms,extra" > "$TMP"

HOST=$(hostname)
if command -v sw_vers >/dev/null 2>&1; then
  OS="$(sw_vers -productName) $(sw_vers -productVersion)"
else
  OS="$(uname -s) $(uname -r)"
fi

ensure_prereqs
mkdir -p "$WORKDIR"

echo "Running benchmark iterations: $ITER ... (workdir=$WORKDIR)"

for i in $(seq 1 $ITER); do
  echo "Iteration $i/$ITER"

  echo "Testing CPU single core..."
  START=$(timestamp_ms)
  $PYTHON - <<'PY' >/dev/null 2>&1
s=0
for i in range(1, 2000000):
    s += (i*i) % (i+1)
print(s%100)
PY
  END=$(timestamp_ms)
  MS=$((END-START))
  echo "cpu_single,py_loop,$i,$MS," >> "$TMP"

  echo "Testing CPU multi core..."
  START=$(timestamp_ms)
  for _ in $(seq 1 "$CPU_WORKERS"); do
    $PYTHON - <<'PY' >/dev/null 2>&1 &
s=0
for i in range(1, 800000):
    s += (i*i) % (i+1)
print(s%100)
PY
  done
  wait
  END=$(timestamp_ms)
  MS=$((END-START))
  echo "cpu_multi,py_parallel,$i,$MS," >> "$TMP"

  echo "Testing memory write..."
  START=$(timestamp_ms)
  $PYTHON - <<'PY' >/dev/null 2>&1
b = bytearray(256 * 1024 * 1024)
for i in range(0, len(b), 4096):
    b[i] = (i >> 8) & 0xFF
print(len(b))
PY
  END=$(timestamp_ms)
  MS=$((END-START))
  echo "mem_write,alloc_write_256MB,$i,$MS," >> "$TMP"

  echo "Testing disk sequential write..."
  OUTFILE="$WORKDIR/seq_write_${i}.bin"
  START=$(timestamp_ms)
  dd if=/dev/zero of="$OUTFILE" bs=1m count="$DD_SIZE_MB" >/dev/null 2>&1 || true
  END=$(timestamp_ms)
  MS=$((END-START))
  MBPS=$(awk -v mb="$DD_SIZE_MB" -v ms="$MS" 'BEGIN{ if(ms<=0){print 0}else{printf "%.2f", (mb*1000.0)/ms}}')
  echo "disk_seq_write,dd_${DD_SIZE_MB}MB_write,$i,$MS,${MBPS} MB/s" >> "$TMP"
  rm -f "$OUTFILE"

  echo "Testing disk sequential read..."
  INFILE="$WORKDIR/seq_read_${i}.bin"
  dd if=/dev/zero of="$INFILE" bs=1m count="$DD_SIZE_MB" >/dev/null 2>&1 || true
  sync
  START=$(timestamp_ms)
  dd if="$INFILE" of=/dev/null bs=1m count="$DD_SIZE_MB" >/dev/null 2>&1 || true
  END=$(timestamp_ms)
  MS=$((END-START))
  MBPS=$(awk -v mb="$DD_SIZE_MB" -v ms="$MS" 'BEGIN{ if(ms<=0){print 0}else{printf "%.2f", (mb*1000.0)/ms}}')
  echo "disk_seq_read,dd_${DD_SIZE_MB}MB_read,$i,$MS,${MBPS} MB/s" >> "$TMP"
  rm -f "$INFILE"

  echo "Testing disk small file I/O..."
  mkdir -p "$WORKDIR/smallio"
  START=$(timestamp_ms)
  idx=0
  while [ "$idx" -lt "$SMALL_IO_FILES" ]; do
    idx=$((idx+1))
    dd if=/dev/zero of="$WORKDIR/smallio/file_$idx.bin" bs=64k count=4 >/dev/null 2>&1 || true
  done
  END=$(timestamp_ms)
  MS=$((END-START))
  echo "disk_small_io,create_${SMALL_IO_FILES}_files,$i,$MS," >> "$TMP"
  rm -rf "$WORKDIR/smallio"

  echo "Testing host filesystem write..."
  START=$(timestamp_ms)
  dd if=/dev/zero of="$WORKDIR/host_io_test_${i}.bin" bs=1m count="$DD_SIZE_MB" >/dev/null 2>&1 || true
  END=$(timestamp_ms)
  MS=$((END-START))
  MBPS=$(awk -v mb="$DD_SIZE_MB" -v ms="$MS" 'BEGIN{ if(ms<=0){print 0}else{printf "%.2f", (mb*1000.0)/ms}}')
  echo "host_io,dd_${DD_SIZE_MB}MB_write,$i,$MS,${MBPS} MB/s" >> "$TMP"
  rm -f "$WORKDIR/host_io_test_${i}.bin"

  if command -v docker >/dev/null 2>&1; then
    echo "Testing docker I/O..."
    START=$(timestamp_ms)
    docker run --rm -v "$PWD":/work -w /work alpine sh -c "dd if=/dev/zero of=/work/docker_io_test.bin bs=1M count=${DD_SIZE_MB} oflag=direct >/dev/null 2>&1" || true
    END=$(timestamp_ms)
    MS=$((END-START))
    MBPS=$(awk -v mb="$DD_SIZE_MB" -v ms="$MS" 'BEGIN{ if(ms<=0){print 0}else{printf "%.2f", (mb*1000.0)/ms}}')
    echo "docker_io,dd_${DD_SIZE_MB}MB_mounted,$i,$MS,${MBPS} MB/s" >> "$TMP"
    rm -f docker_io_test.bin || true
  fi

  if command -v ping >/dev/null 2>&1; then
    echo "Testing network ping..."
    START=$(timestamp_ms)
    ping -c 4 8.8.8.8 >/dev/null 2>&1 || true
    END=$(timestamp_ms)
    MS=$((END-START))
    echo "network_ping,ping_4packets,$i,$MS," >> "$TMP"
  fi

  if command -v curl >/dev/null 2>&1; then
    echo "Testing HTTP HEAD..."
    START=$(timestamp_ms)
    curl -I -s https://www.google.com >/dev/null 2>&1 || true
    END=$(timestamp_ms)
    MS=$((END-START))
    echo "http_head,google_head,$i,$MS," >> "$TMP"
  fi

  echo "Testing GPU OpenCL..."
  TMPOUT=$(mktemp)
  $PYTHON - <<'PY' >"$TMPOUT" 2>/dev/null || true
try:
    import pyopencl as cl, numpy as np, time
    ctx = cl.create_some_context(interactive=False)
    queue = cl.CommandQueue(ctx)
    N = 4 * 1024 * 1024
    a = np.random.rand(N).astype(np.float32)
    b = np.random.rand(N).astype(np.float32)
    mf = cl.mem_flags
    A_g = cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=a)
    B_g = cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=b)
    C_g = cl.Buffer(ctx, mf.WRITE_ONLY, a.nbytes)
    prg = cl.Program(ctx, """
    __kernel void vadd(__global const float *a, __global const float *b, __global float *c){
        int gid = get_global_id(0);
        c[gid] = a[gid] + b[gid];
    }
    """).build()
    evt = prg.vadd(queue, (N,), None, A_g, B_g, C_g); evt.wait()
    import time
    t0=time.time()
    evt = prg.vadd(queue, (N,), None, A_g, B_g, C_g); evt.wait()
    t1=time.time()
    elapsed=t1-t0
    bytes_processed = 12 * N
    gbps = (bytes_processed / (1024**3)) / elapsed if elapsed>0 else 0.0
    print("OPENCL_MS:%d" % int(elapsed*1000))
    print("OPENCL_GBPS:%.3f" % gbps)
except Exception:
    pass
PY
  if [ -s "$TMPOUT" ]; then
    OPENCL_MS=$(awk -F: '/OPENCL_MS/ {print $2}' "$TMPOUT" || true)
    OPENCL_GBPS=$(awk -F: '/OPENCL_GBPS/ {print $2}' "$TMPOUT" || true)
    echo "gpu_opencl,pyopencl_vadd,$i,${OPENCL_MS},${OPENCL_GBPS} GB/s" >> "$TMP"
  fi
  rm -f "$TMPOUT" || true

done

# Convert collected rows into JSON summary using python
OUTPY=$($PYTHON - <<PY 2>/dev/null || true
import csv, json, sys, statistics, time, socket, os
tmp = "${TMP}"
out = "${OUT}"
host = "${HOST}"
osinfo = "${OS}"
ts = int(time.time())
rows = []
with open(tmp, newline='') as f:
    r = csv.DictReader(f)
    for row in r:
        rows.append(row)

# group by metric
grouped = {}
for r in rows:
    metric = r['metric']
    detail = r['detail']
    iterv = int(r['iter']) if r['iter'] else None
    ms = float(r['ms']) if r['ms'] not in (None, "", "None") else None
    extra = r['extra'].strip() if r['extra'] else ""
    key = (metric, detail)
    grouped.setdefault(metric, []).append({'detail':detail, 'iter':iterv, 'ms':ms, 'extra':extra})

# produce results medians and best-as-baseline
results = {}
baseline = {}
for metric, items in grouped.items():
    ms_vals = [i['ms'] for i in items if i['ms'] is not None]
    extra_vals = []
    for i in items:
        e = i.get('extra','') or ''
        # try parse MB/s or GB/s
        if 'MB/s' in e:
            try:
                extra_vals.append(float(e.replace('MB/s','').strip()))
            except: pass
        elif 'GB/s' in e:
            try:
                extra_vals.append(float(e.replace('GB/s','').strip())*1024.0)
            except: pass
        else:
            # numeric string maybe median_throughput
            try:
                extra_vals.append(float(e))
            except:
                pass
    median_ms = statistics.median(ms_vals) if ms_vals else None
    median_thr = statistics.median(extra_vals) if extra_vals else None
    results[metric] = {}
    if median_ms is not None:
        results[metric]['median_ms'] = round(median_ms,3)
    if median_thr is not None:
        # store MB/s for consistency
        results[metric]['median_throughput_MBps'] = round(median_thr,3)
    # decide baseline: for throughput metrics baseline = max observed (we use median_thr),
    # for time metrics baseline = min observed (we use median_ms)
    if median_thr is not None:
        baseline[metric] = {"type":"throughput","unit":"MB/s","baseline": round(median_thr,3)}
    elif median_ms is not None:
        baseline[metric] = {"type":"time","unit":"ms","baseline": round(median_ms,3)}

out_json = {
    "results": results,
    "baseline": baseline,
    "metadata": {
        "host": host,
        "os": osinfo,
        "timestamp": ts,
        "iterations": int("${ITER}")
    }
}
with open(out, "w") as f:
    json.dump(out_json, f, indent=2)
print("Wrote JSON to", out)
PY
)
rm -f "$TMP"
echo "done. output -> $OUT"