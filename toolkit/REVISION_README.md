# EcoInfer v2.0: revision measurements

The reviewers asked for measurements that the first study did not have. This version adds them.
Copy these files over your existing `C:\EcoInfer\` folder (keep your `results`, `models`, `llama` and `LHM` folders).

## Laptop 1: your i5-1235U (about 7-8 hours, one night)

1. Double-click `START_POWER_SENSOR.bat` (as before).
2. Double-click `RUN_REVISION_LAPTOP1.bat`. Leave the laptop alone, plugged in, apps closed.

It measures:

| Step | What | Why (reviewer point) |
|---|---|---|
| newfam | Full placement sweep for SmolLM2-1.7B and Phi-3-mini, two model families the predictor has never seen | "Test whether your model can predict energy for a completely new model family" |
| requests | Complete requests (prompt + answer: chat 256/256, code 512/512, summarise 1536/128 tokens) for Qwen3-1.7B, Llama-3.2-3B and Gemma-3-4B under 4 CPU set-ups: llama.cpp out of the box, OS default 12 threads, P-cores only, and EcoInfer phase switching (prompt on all cores, answer on the P-cores) | "Test on a complete LLM request", "compare with the normal CPU configuration", "check whether switching between prefill and decode saves energy" |

Every run now also logs peak memory (working set) of the process, system memory in use, and the P-core and
E-core clock speeds separately ("include CPU temperature, frequency and memory usage").

## Laptop 2: any other Windows laptop (about 7 hours plus setup)

Use a laptop with a different processor (ideally another hybrid Intel chip such as 12th-14th gen or Core
Ultra; an AMD or older Intel laptop also works and is still useful).

1. Copy the whole EcoInfer folder (without `models` and `results`) to `C:\EcoInfer\` on that laptop.
2. Double-click `START_POWER_SENSOR.bat` (it downloads LibreHardwareMonitor the first time via step 3, so if it
   is missing, run step 3 once, then this).
3. Double-click `RUN_REVISION_LAPTOP2.bat`. It installs packages, downloads llama.cpp and 4 models (~5 GB),
   checks the laptop, runs the placement sweep and complete requests, then makes a results bundle.

## When it is done

Each flow ends with a zip in `results_bundle\`. Send both zips. `REVISION_STATUS.bat` shows progress at any time;
if a flow stops, start the same file again and it continues where it stopped.
