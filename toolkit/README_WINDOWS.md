# EcoInfer on Windows: details and manual fallbacks

Normally you only need `START_HERE.md`. Use this file when an automatic step fails.

## Python (if SETUP_FIRST.bat cannot install it)

Download Python 3.12 from python.org, run the installer, tick **"Add python.exe to PATH"**, click Install Now.
Then double-click `SETUP_FIRST.bat` again.

## Models (if a download fails)

The setup searches Hugging Face for each model and saves it as `models\<name>-<QUANT>.gguf`.
If one fails (for example a model that needs a Hugging Face login), download it by hand:

1. On huggingface.co, search for the repository named in `configs\models.json` (`hf_query`), e.g. `Qwen3-0.6B-GGUF`.
2. Open "Files", download the `.gguf` file whose name contains the quantization (e.g. `Q4_K_M`).
   Do not use files with `mmproj` in the name.
3. Save it in `C:\EcoInfer\models\` with exactly the expected name, e.g. `qwen3-0.6b-Q4_K_M.gguf`.

Expected files: qwen3-0.6b, llama3.2-1b, gemma3-1b, qwen3-1.7b, llama3.2-3b, qwen3-4b, gemma3-4b (all `-Q4_K_M.gguf`),
plus `llama3.2-1b` and `qwen3-1.7b` as `-Q5_K_M.gguf` and `-Q8_0.gguf`.

## Power sensor (LibreHardwareMonitor)

- Pinned version v0.9.6, downloaded automatically into `LHM\`. It uses the signed PawnIO driver.
- Must run as administrator (START_POWER_SENSOR.bat does this), with Options -> Remote Web Server -> Run.
- Check: open http://localhost:8085 in a browser; under your CPU -> Powers you should see "CPU Package" in watts.
- Never follow guides that tell you to add Windows Defender exclusions for "WinRing0" (an old, vulnerable driver).

## Running stages by hand

```
python ecoinfer.py status
python ecoinfer.py next
python ecoinfer.py run check
python ecoinfer.py run pilot
python ecoinfer.py run pilot_gate
python ecoinfer.py run main_A
python ecoinfer.py run main_B
python ecoinfer.py run quant
python ecoinfer.py run postprocess
python ecoinfer.py bundle
```

## Accuracy notes

- LibreHardwareMonitor reports power, not raw energy counters; energy = power x time between readings.
  Each test therefore lasts at least 10 s (the "auto" repetition calibration guarantees this).
- In validation on simulated hardware, energy was within about 2-3% of the true value for 10-second tests,
  with a small, consistent under-estimate that is the same for every core set. Report it as a limitation.
- Model loading and clean-up are excluded automatically using the power trace.
- Software versions are pinned (llama.cpp b12774, LibreHardwareMonitor v0.9.6) and recorded in versions.json.

## Fixed power setting (since v1.2)

The December 2026 pilots showed that this laptop switches by itself, for one to three hours at a time, between two
power regimes: about 10 W and about 22 W package power for the *same* test at almost the same speed. That doubled
or halved J/token at random. While measuring, `run_experiment.py` therefore uses `powerlock.py` to set the active
Windows power plan to *processor performance boost mode = Disabled* and *minimum/maximum processor state = 100 %*
for P- and E-cores, and restores the saved values afterwards (`results\power_backup.json` holds them until then).

- Check the current state: `py -3 powerlock.py status`
- Put the original settings back by hand: `RESTORE_POWER.bat`
- If `powercfg` is refused (company-managed laptop), right-click `RUN_AUTOPILOT.bat` > *Run as administrator*.

In the paper: all measurements are at fixed nominal frequency (turbo disabled); state this in the method section.
Every run also records `avg_freq_MHz`, `on_ac` and `power_locked`, and the pilot gate checks that repeats of the
same configuration stay in one power regime (max/min power <= 1.4).

## Steadier idle baseline and realistic background limit (v1.3)

- The pilot of 3 Dec 2026 passed every hard check, but showed that the 10 s idle reading before each run is
  sometimes raised by Windows/Dell services. Analysis now subtracts the laptop's quiet floor instead: the lowest
  idle reading among the 9 runs around each run (`robust_energy.py`). Repeat noise fell from 9.5 % to 5.2 %.
  Raw per-run values stay in the CSV; tables also give `J_per_token_total` (no idle subtracted).
- This laptop's normal background is 1.2-2 CPU cores (services.exe, svchost, WmiPrvSE, SmartByte, Dell TechHub),
  so the wait-for-quiet limit is now 2.5 cores and the wait at most 60 s (it cost 3 min per run before).

## Power sensor repair (v1.4)

`START_POWER_SENSOR.bat` now runs `lhm_ctl.py start`: it closes a LibreHardwareMonitor that is running but not
answering (common after the laptop slept), switches LHM's web server on in its settings file, starts LHM as
administrator (click Yes once) and waits until `http://localhost:8085/data.json` reports CPU package power.
Autopilot does the same check before every measurement stage, so a stuck sensor no longer stops the run.
