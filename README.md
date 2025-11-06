# macOS Benchmark Pipeline

Benchmark otomatis untuk mengukur performa MacBook dan membandingkan hasil dengan baseline.

## Struktur Folder

- `macos_benchmark.sh` — Script utama untuk menjalankan benchmark macOS dan menghasilkan hasil dalam format JSON.
- `summarize_bench.py` — Python script untuk meringkas hasil benchmark dan menghitung skor berdasarkan baseline.
- `visualize_bench.py` — Python script untuk membuat visualisasi hasil benchmark dan membandingkan dengan baseline.
- `convert_bench_to_baseline.py` — Python script untuk menconvert bench_result.json ke format baseline json.
- `run.sh` — Pipeline otomatis untuk menjalankan semua tahapan benchmark, summary, dan visualisasi.
- `baseline/` — Berisi file baseline referensi:
  - `baseline_config.json` — Baseline default.
  - `baseline_top_macbookpro_2025.json` — Baseline performa tertinggi (MacBook Pro M5 2025).

## Cara Pakai

2. **Install dependencies:**
   ```sh
   pip install -r requirements.txt
   ```

   atau jika anda ingin menjalankan secara isolated, anda bisa menggunakan venv:
   ```sh
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Jalankan pipeline:**
   ```sh
   ./run.sh baseline_config.json
   ```
   Atau gunakan baseline lain:
   ```sh
   ./run.sh baseline_top_macbookpro_2025.json
   ```

3. **Hasil:**
   - Output benchmark: `output/bench_result.json`
   - Summary: `output/summary_result.json`
   - Visualisasi & laporan: folder `result/` (PNG dan HTML)



> Membuat baseline dari hasil benchmark anda:
>
> Anda dapat membuat baseline dari hasil benchmark anda:
> Jangan lupa tutup venv jika anda menggunakan venv
> ```sh
> python3 convert_bench_to_baseline.py output/bench_result.json baseline/my_baseline.json 
> ```
> 

## Keterangan

- Benchmark meliputi CPU, memori, disk, network, dan GPU (OpenCL).
- Skor dihitung relatif terhadap baseline (0–100).
- Visualisasi otomatis dibuat dalam format PNG dan HTML.

## Baseline

- File baseline dapat diubah sesuai kebutuhan di folder `baseline/`.
- Nilai baseline diambil dari sumber publik dan hasil pengujian.

## Lisensi

MIT License.