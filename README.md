# EcoInfer

**Measuring and reducing the energy cost of local large language models on hybrid-core laptop CPUs**

EcoInfer is a measurement toolkit, an open dataset and a phase-aware core-placement method for running small LLMs with [llama.cpp](https://github.com/ggml-org/llama.cpp) on ordinary Windows laptops. It accompanies the paper *Greener On-Device AI: Measuring and Reducing the Energy Cost of Local Large Language Models on Hybrid-Core Laptop CPUs* (Dhruv Jain and Sarthak Gupta, LGCTT 2027).

## Main findings

- The power lock cuts run-to-run variation in energy readings from **35.1% to 7.1%**.
- On the Intel Core i5-1235U, running decode on the **four P-core threads** uses **15.9–37.8% less dynamic energy** and is **15.8–62.4% faster** than the llama.cpp default of 12 threads.
- On a second hybrid laptop (Intel Core i5-12450HX, 4 P-cores + 4 E-cores), decode on **all eight P-core threads** used **13.5% less total energy** and ran **8.8% faster** than the default.
- Prefill is fastest and most efficient on **all 12 threads** on the i5-1235U. Forcing P-cores for prefill costs 17.7% more energy.
- Switching core types between phases inside one llama.cpp request saves **up to 13.1%** of the energy of a complete request compared with the default.
- A simple rule (P-cores for decode, all cores for prefill) matches the ML predictors for decode. GBDT helps mainly for prefill and for unseen model families.

## Repository layout

| Folder | Contents |
|---|---|
| `data/` | All measured runs as CSV files (see `data/README.md`) |
| `analysis/` | Python scripts that reproduce every number, table and figure in the paper |
| `figures/` | Output folder for `analysis/make_figures.py` |
| `toolkit/` | The EcoInfer measurement toolkit for Windows laptops (power lock, sensor reader, benchmarks, requests, auto-resume) |

## Dataset

The paper's 1,606 runs are the main study (658), the held-out families (84), complete requests (108), the second hybrid laptop (300) and the three single-core-type laptops (456). The two pilot files are extra and are used only for the reliability analysis.

| File | Runs | Description |
|---|---:|---|
| `main_A.csv` | 280 | Main study, session A (i5-1235U, power lock on) |
| `main_B.csv` | 210 | Main study, session B (i5-1235U) |
| `quant.csv` | 168 | Main study, 5-bit and 8-bit precision runs (i5-1235U) |
| `pilot.csv` | 84 | Pilot runs with the power lock (i5-1235U) |
| `pilot_unlocked.csv` | 84 | Pilot runs under default Windows power management (i5-1235U), used for Figure 6(a) |
| `newfam.csv` | 84 | Held-out families SmolLM2-1.7B and Phi-3-mini (i5-1235U) |
| `requests.csv` | 108 | Complete requests: chat, code, summarise (i5-1235U) |
| `second_bench.csv` | 96 | Placement sweep on Intel Core i3-8145U (single core type) |
| `second_requests.csv` | 72 | Complete requests on Intel Core i3-8145U |
| `light_bench.csv` | 72 | Placement sweep on Intel Core i3-2348M (single core type) |
| `light_requests.csv` | 72 | Complete requests on Intel Core i3-2348M |
| `amd_bench.csv` | 72 | Placement sweep on AMD Ryzen 5 3450U (single core type) |
| `amd_requests.csv` | 72 | Complete requests on AMD Ryzen 5 3450U |
| `hx_bench.csv` | 210 | Placement sweep on Intel Core i5-12450HX (second hybrid laptop, 4 P-cores + 4 E-cores) |
| `hx_requests.csv` | 90 | Complete requests on Intel Core i5-12450HX |

## Reproduce the paper's results

Requires Python 3.10 or newer.

```bash
pip install -r requirements.txt
cd analysis
python a1_idle.py        # idle-floor variants, CV (Table 4)
python a2_pred.py        # rule vs ML predictors, LOMO / LOFO regret (Table 6)
python a3_tel.py         # temperature, clock and memory telemetry (Figure 10)
python a4_bw.py          # weight-reading bandwidth (Figure 9b)
python a5_switch.py      # phase-switching estimate from isolated phases
python a6_revision.py    # complete requests, new families, Intel single-core-type laptops (Tables 7, 10, 11)
python a7_laptops45.py   # AMD Ryzen 5 3450U and second hybrid laptop i5-12450HX (Tables 8-11)
python make_figures.py   # redraws all data figures into ../figures/
```

Each script writes a JSON file with its results next to it.

## Energy calculation

RAPL package power is sampled at 4 Hz through LibreHardwareMonitor and integrated over the test window. The idle floor for each run is the minimum idle power over the nine runs around it:

- dynamic energy per token: `e = (E_pkg - P_idle * T) / N`
- total energy per token: `e_tot = E_pkg / N`

RAPL covers only the processor package (cores, uncore and integrated graphics). It does not include the display, memory modules, storage, Wi-Fi, fans or charger losses.

## Running the toolkit on your own laptop

See `toolkit/START_HERE.md` and `toolkit/README_WINDOWS.md`. In short:

1. Install Python 3.10 or newer, and run `SETUP_FIRST.bat` as administrator. It downloads llama.cpp, LibreHardwareMonitor and the GGUF models.
2. Plug in the charger and close other programs.
3. Run `RUN_AUTOPILOT.bat`. The run resumes automatically after a crash or power cut.
4. Run `MAKE_RESULTS_BUNDLE.bat` to zip the results.

The model files and llama.cpp binaries are downloaded on first use. They are not stored in this repository.

## Licence

MIT. See `LICENSE`. The models keep their own licences (Qwen3: Apache 2.0, Llama 3.2: Llama 3.2 Community Licence, Gemma 3: Gemma Terms of Use).
