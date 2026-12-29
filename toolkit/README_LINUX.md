# EcoInfer measurement toolkit

**Using Windows? Follow README_WINDOWS.md instead** (no Linux needed). This file covers Linux.

Measures the energy of local LLM inference (llama.cpp) on Intel hybrid laptop CPUs, separately for
prompt reading (prefill) and answer writing (decode), on P-cores, E-cores, both, or the OS default.

| File | What it does |
| --- | --- |
| `check_system.py` | Checks Linux, hybrid cores, RAPL access, llama-bench and model files |
| `topology.py` | Finds which CPU numbers are P-cores and E-cores |
| `rapl.py` | Reads Intel RAPL energy counters (handles wrap-around), temperature, frequency |
| `run_experiment.py` | Runs the experiment matrix, saves one CSV row per run, resumes after interruptions |
| `analyze.py` | Mean +/- 95% CI, Friedman test across core sets, two charts |
| `configs/pilot.json` | The first small experiment (about 2 hours) |
| `tests/` | Fake hardware used to test the toolkit without a laptop |

## Step 1: boot native Linux (RAPL does not work in WSL or a virtual machine)

1. Download Ubuntu 24.04 LTS (free) and Rufus (free, Windows).
2. In Rufus, choose a USB stick of 16 GB or more, select the Ubuntu ISO, and set a "persistent partition"
   of about 8 GB so your files survive reboots. (Dual boot also works and is faster.)
3. Restart, open the boot menu (usually F12, F9 or Esc), choose the USB, then "Try Ubuntu".

## Step 2: install tools and build llama.cpp

```bash
sudo apt update && sudo apt install -y build-essential cmake git python3-pip python3-venv
git clone https://github.com/ggml-org/llama.cpp ~/llama.cpp
cd ~/llama.cpp && cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j
ls build/bin/llama-bench          # this file must exist
python3 -m venv ~/eco && source ~/eco/bin/activate && pip install pandas matplotlib scipy
```

## Step 3: download two small models (4-bit GGUF)

On huggingface.co, search for GGUF versions of **Qwen3 0.6B** and **Llama 3.2 1B Instruct**
and download the `Q4_K_M` file of each into `~/models/`. Write down the exact file names.

## Step 4: allow reading the energy counters (needed after every reboot)

```bash
sudo chmod a+r /sys/class/powercap/intel-rapl*/energy_uj
```

## Step 5: check everything

Edit `configs/pilot.json`: replace `/home/USER/...` with your real paths. Then:

```bash
python3 topology.py                       # should list P-cores 0-3 and E-cores 4-11 (or similar)
python3 rapl.py                           # reads the counters and measures idle power
python3 check_system.py configs/pilot.json
python3 run_experiment.py --config configs/pilot.json --dry-run
```

## Step 6: run the pilot (about 2 hours)

Before starting: plug in the charger, close all apps, turn Wi-Fi off, set screen brightness low,
and keep the laptop on a hard, flat surface. Do not use the laptop while it runs.

```bash
python3 run_experiment.py --config configs/pilot.json --out results/pilot.csv
python3 analyze.py results/pilot.csv
```

If it stops for any reason, run the same command again: it continues where it left off.

## Accuracy notes (from testing on simulated hardware)

- The energy window is placed using the power trace, so model loading and clean-up are excluded.
- Accuracy was within about 1% when each test lasted at least 2.5 s, and worse for shorter tests.
  Runs shorter than `min_test_time_s` are flagged in the `short_window` column; increase `bench_reps`
  or the token counts for those models.
- RAPL measures the whole CPU package (cores, graphics, memory controller). Report it as package energy.
- Record the CPU governor and room temperature, and keep them the same for every run.

## Testing without the laptop

```bash
export ECOINFER_SYSFS=/tmp/fakesys ECOINFER_MOCK=1
python3 tests/make_fake_sysfs.py /tmp/fakesys
python3 tests/fake_rapl.py /tmp/fakesys &          # fake energy counters
# use a config whose llama_bench points to tests/mock_llama_bench.py
```

The mock benchmark uses made-up numbers. Its results are only for testing the pipeline, never for the paper.
