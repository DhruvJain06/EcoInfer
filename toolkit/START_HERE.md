# EcoInfer: start here

Everything runs on Windows by double-clicking files in this folder. Unzip the folder to `C:\EcoInfer\`
(a short path without spaces avoids problems).

## The whole project in 5 double-clicks

| # | Double-click | What happens | Time | You need to |
| --- | --- | --- | --- | --- |
| 1 | `SETUP_FIRST.bat` | Installs Python (if missing) and packages; downloads llama.cpp, the power sensor and all 11 model files (~15 GB) | 30-90 min | Keep internet on |
| 2 | `START_POWER_SENSOR.bat` | Starts LibreHardwareMonitor as administrator | 2 min | Accept PawnIO; Options -> Remote Web Server -> Run; Options -> Update Interval -> smallest |
| 3 | `RUN_AUTOPILOT.bat` | Checks the laptop, runs the pilot (~3-4 h), checks data quality, then main_A, main_B and quant (overnight), then analysis, predictor and policy in parallel, then makes the results bundle | ~25-30 h of measuring in total (2-3 nights) | Leave the laptop alone while it measures |
| 4 | `MAKE_RESULTS_BUNDLE.bat` | Zips all results into `results_bundle\` | 1 min | Share the zip |
| - | `STATUS.bat` / `WHAT_NEXT.bat` | Shows progress / the next step | instant | - |

Autopilot can be stopped (close the window) and restarted at any time: it continues where it stopped.
It stops by itself when something needs you (for example the power sensor is not running, or the pilot
data quality check fails) and tells you exactly what to do.

## Rule number 1: the laptop must be completely idle while it measures

The energy sensor measures the **whole CPU**. Anything else running is counted as if the AI model used it.

- **Start `RUN_AUTOPILOT.bat` by double-clicking it.** Do **not** start it from an AI coding agent, IDE or
  terminal app (VS Code, Cursor, Antigravity, etc.): those keep the CPU busy and poll the laptop all the time.
- Close browsers, chat apps, OneDrive/Dropbox, Spotify, games. Leave only LibreHardwareMonitor open.
- **Plugged in** (the toolkit waits if the laptop is on battery), laptop on a hard surface (raise the back slightly).
- Quit apps that hide in the tray too: **Ollama** (right-click its icon > Quit), **Teams**, **OneDrive** (Pause syncing).
- The toolkit checks the rest itself:
  - **Fixed power setting.** While it measures it switches turbo boost off and fixes the processor state at 100 %
    (Windows power plan, via `powercfg`), and puts your original settings back at the end. If the laptop was
    switched off in the middle of a measurement, double-click **`RESTORE_POWER.bat`**.
  - Before every run it waits (up to 3 min) until other programs use less than 0.5 CPU cores and logs who was
    busy in `results\pilot\background_activity.log`, and lets the CPU cool to 60 C.
  - A test that ends up shorter than 10 s is repeated at once with more repetitions.

If a pilot fails its quality gate: fix the cause, then double-click **`REDO_PILOT.bat`** (the old pilot is
kept in `results\archive`).

## Before every measurement session

- Charger plugged in; Power mode = Balanced (Settings -> System -> Power); keep it the same every time.
- Close all apps; Wi-Fi off; screen brightness low; laptop on a hard, flat surface.
- LibreHardwareMonitor running (step 2). Autopilot keeps Windows awake by itself while measuring.
- Do not touch the laptop until the stage finishes. Use your phone for anything else.

## Sharing results

After any stage, double-click `MAKE_RESULTS_BUNDLE.bat` and share the newest zip from `results_bundle\`.
It contains all CSV files, charts, statistics, logs, configs, software versions and your laptop details.

## The AI agents

See `AGENT_PLAYBOOK.md`: four claude.ai chats (Coordinator, Literature Reviewer, Data Analyst, Paper Writer)
that work in parallel with ready-to-paste prompts. Use them on your phone while the laptop measures.

## If something goes wrong

- `WHAT_NEXT.bat` explains the next step and any failure.
- Every stage writes a log to `results\logs\`.
- Manual fallbacks (models, power sensor): `README_WINDOWS.md`.
