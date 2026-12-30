# EcoInfer dataset

One row is one measured run. Use only rows with `status == "ok"`.

| File | Rows | Description |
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
| `amd_bench.csv` | 72 | Placement sweep on AMD Ryzen 5 3450U (single core type, 4 cores / 8 threads) |
| `amd_requests.csv` | 72 | Complete requests on AMD Ryzen 5 3450U |
| `hx_bench.csv` | 210 | Placement sweep on Intel Core i5-12450HX (hybrid: 4 P-cores + 4 E-cores) |
| `hx_requests.csv` | 90 | Complete requests on Intel Core i5-12450HX |

## Hardware

| Laptop | Processor | Cores | Memory | Energy source |
|---|---|---|---|---|
| 1 | Intel Core i5-1235U (Alder Lake, hybrid) | 2 P-cores (CPUs 0-3) + 8 E-cores (CPUs 4-11) | 8 GB | RAPL, measured |
| 2 | Intel Core i3-8145U (Whiskey Lake) | 2 cores, 4 threads | 8 GB | RAPL, measured |
| 3 | Intel Core i3-2348M (Sandy Bridge) | 2 cores, 4 threads | 4 GB | RAPL, modelled by the chip |
| 4 | AMD Ryzen 5 3450U (Zen+) | 4 cores, 8 threads | 8 GB (about 5.9 GB usable) | AMD package power sensor |
| 5 | Intel Core i5-12450HX (Alder Lake, hybrid) | 4 P-cores (CPUs 0-7) + 4 E-cores (CPUs 8-11) | 16 GB | RAPL, measured |

All runs: Windows 11, llama.cpp b12774, LibreHardwareMonitor 0.9.6, turbo boost off and processor state 100% (power lock), charger connected.

## Benchmark files (main_A, main_B, quant, pilot, pilot_unlocked, newfam, second_bench, light_bench, amd_bench, hx_bench)

| Column | Meaning |
|---|---|
| run_id | model, quantisation, phase, core set, threads and repeat |
| timestamp | start time (ISO 8601, local) |
| model, params_b, quant | model name, size in billions of parameters, llama.cpp quantisation type |
| phase, tokens_per_test | `prefill` (512-token prompt) or `decode` (128 generated tokens) |
| core_set, cpus, threads | placement: P, P1T, E, PE or default; logical CPUs in the affinity mask; thread count |
| repeat, bench_reps | repeat number; llama-bench repetitions inside the run |
| test_time_s, tokens_total, tokens_per_s | measured test window, tokens processed, speed |
| energy_pkg_J, energy_core_J | RAPL package and core energy in the test window (J) |
| idle_power_W | idle power measured for 10 s before the run (W) |
| energy_dyn_J, J_per_token | energy above the run's own idle reading and per token (the paper recomputes these with the 9-run minimum idle floor, see `analysis/common.py`) |
| avg_power_W | mean package power in the window |
| temp_start_C, temp_max_C, temp_end_C | package temperature |
| avg_freq_MHz | average core clock |
| process_energy_J, process_time_s | energy and duration of the whole llama-bench process |
| tail_s, window_end, short_window | how the test window was located in the power trace |
| bg_cores_before, quiet, waited_s, outside_util | background load before the run and quiet-gate result |
| throttled, on_ac, power_locked | thermal throttling flag, charger connected, power lock active |
| reruns, backend, status | retries, sensor backend (`lhm`), run status |

## Request files (requests, second_requests, light_requests, amd_requests, hx_requests)

| Column | Meaning |
|---|---|
| request, prompt_tokens, gen_tokens | chat (256/256), code (512/512) or summarise (1536/128) |
| mode | `oob` (llama.cpp out of the box), `os_all` (OS default, all logical CPUs), `pcores` (P-cores for both phases; one thread per core on single-type CPUs), `phase` (EcoInfer: prefill on all cores, decode on P-cores) or `phase1t` (laptop 5 only: decode on one thread per P-core) |
| prefill_set/threads, decode_set/threads | placement of each phase |
| prefill_s, decode_s, request_s | phase and total durations |
| energy_prefill_pkg_J, energy_decode_pkg_J | package energy split at the phase boundary |
| J_per_request | total package energy per request |
| freq_P/E_prefill/decode_MHz | P-core and E-core clocks in each phase |
| peak_mem_MB, sys_mem_used_pct | memory use |
| load_ms, threads_log | model load time and the thread settings reported by llama.cpp |

Other columns have the same meaning as in the benchmark files.
