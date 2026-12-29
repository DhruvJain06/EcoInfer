ECOINFER REVISION - LAPTOP 5: Lenovo LOQ, Intel Core i5-12450HX (hybrid: 4 P-cores + 4 E-cores, 12 threads, 16 GB RAM)
TOTAL TIME: about 8-9 hours (setup 20-60 min with Wi-Fi + about 8 h measuring)
Best plan: start it before going to sleep.

BEFORE YOU START (5 min)
 - Charger plugged in for the whole run.
 - Lenovo Vantage (or Fn+Q): set the power mode to BALANCED (white light), not Performance (red).
   Then close Vantage completely.
 - Close EVERY app (browser, WhatsApp, OneDrive, Teams, Steam, Discord, game launchers, Edge in the tray...).
   Your screenshot showed 11.5 GB of 15.7 GB in use - after closing apps it should be below about 5 GB
   (check Task Manager > Performance > Memory).
 - Leave the graphics setting as it is (Hybrid / Auto). The toolkit runs on the processor only;
   the RTX 3050 is not used.
 - Pause Windows Update: Settings > Windows Update > Pause for 1 week.
 - Keep Wi-Fi ON at the start.
 - Whenever Windows asks "Do you want to allow this app to make changes?", click YES.
 - Free space needed on C: about 9 GB.

STEPS
 1. Unzip this file and move the "EcoInfer" folder to C:\
    so that C:\EcoInfer\RUN_REVISION_LAPTOP5.bat exists.
 2. Double-click RUN_REVISION_LAPTOP5.bat.
   - Windows asks for administrator rights once: click YES.
   - The window shows "Auto-resume is ON".
   - If Python is missing it installs Python 3.12 by itself (accept prompts).
 3. Stage hx_setup installs packages and downloads llama.cpp, the power
    sensor (LibreHardwareMonitor) and 5 models (~6.5 GB, 20-60 min).
 4. Stage hx_check starts the power sensor: click YES and ACCEPT the
    PawnIO driver when LibreHardwareMonitor asks. The check must show
    P-cores 0-7 and E-cores 8-11 and a CPU package power reading.
   Then it beeps and shows:
        DOWNLOADS ARE DONE.  TURN WI-FI OFF TO CONTINUE
   Switch Wi-Fi off (icon near the clock). If you are not there, the toolkit
   switches it off itself after 3 minutes. Measuring starts 10 seconds later.
 5. Stage hx_bench: 210 runs (~4.5-5 h). Stage hx_requests: 90 runs (~3 h).
   Leave the laptop alone (lid open, no typing) until the window shows:
        ALL REVISION MEASUREMENTS ARE DONE
   At the end the window lists the result files as "included". If any line says MISSING,
   the toolkit adds that file to the zip by itself.
 Send: the newest zip in C:\EcoInfer\results_bundle\ (named EcoInfer_laptop5_results_...zip)

IF IT STOPS, CRASHES, RESTARTS OR THE POWER GOES OFF
 - You do NOT have to start again. Finished runs are always kept.
 - Power cut / restart / Windows Update: plug in, turn the laptop on and sign in.
   About 1 minute after sign-in the window opens by itself and continues.
 - A run that crashes is retried by itself (up to 2 more times per stage).
 - "Stopped at ... after 3 tries": fix what it says, then double-click the RUN file again.
 - Progress at any time: double-click REVISION_STATUS.bat
 - "no CPU package power": open LibreHardwareMonitor from the tray and check that the
   Intel Core i5-12450HX section shows Powers -> CPU Package. If it does not, accept/reinstall
   the PawnIO driver (run SETUP_FIRST.bat once), then run the RUN file again.
 - "Power sensor is NOT ready": in LibreHardwareMonitor tick Options > Remote Web
   Server > Run, then run the RUN file again.
 - Laptop feels slow after a crash: double-click RESTORE_POWER.bat.
 - Still stuck: send a screenshot and the C:\EcoInfer\results\logs\ folder.
