# watchdog
This file explains the purpose and functionality of each Python file within the project

## Core Data Collection & Detection
- **`collector.py` (CLI & Sampling)**
   - **Purpose:** Reponsible for gathering raw system metrics
   - **Working:** Reading `/proc/{pid}/stat` and `/proc/{pid}/status` to calculate CPU ticks and Resident Set Size (physical RAM) for all active PIDs. It also contains a standalone CLI loop to print formatted, color-coded metrics directly to the terminal.
- **`detector.py` (Anomaly Engine)**
  - **Purpose:** Tracks resource baselines and flags anomalous behaviour.
  - **Working:** Utilizes `Stat` Class to compute EWMA mean and variance for CPU and memory per process. Calculates a z-score for incoming readings and freezes its learning during spikes to prevent a runaway process from becoming the new "norma". Processes exceeding predefined CPU.Memory thresholds and z-scores are flaged with an anomaly reason.

## Coordination & Web Interface
- **`engine.py` (Main Loop State)**
  - **Purpose:** Central coordinator that loops core logic and streos system state.
  - **Working:** Runs a continuous loop (`run_loop`) that samples data, updates the detector, diagnoses issues and triggers the healer. It manages thread-safe state variables so they can be broadcasted by the web server.
- **`app.py` (Web Dashboard)**
  - **Purpose:** Serves real-timeUI
  - **Working:** Uses `FastAPI` and `uvicorn` to host a web server, and spins up `engine.run_loop` in a background thread. It opens a WebSocket endpoint (`/ws`) to stream JSON state every second to an embedded HTML/JS frontend, which reders a live CPU chart and a table of processes.
- **`server.py` (Advanced Dashboard * Configuration API)**
  - **Purpose:** Serves the interactive, real-time web UI and handles dynamic user configuration
  - **Working:** Uses FastAPI and WebSockets to stream a rich JSON payload containing expanced system state, including per-core stats, temperature, watchdog status, and incident logs. It exposes a new POST endpoint (`/config/pressues/{value}`) that allows users to adjust the daemon's healing sensitivity on the fly. The embedded HTML frontend has been upgrade to a dark-mode, "Task Manager: style interfacing featuring filled area charts, a live incident log, popup toast alerts and visual watchdog countdown bars. 

## Analysis & Mitigation
- **`rootcause.py` (Diagnostics)**
  - **Purpose:** Analyzes flagged anomalies to determine a targeted action.
  - **Working:** Contains analyzers for specific resources. The `_cpu_analyzer` triggers if a process consumes nearly a full core (>= 50%) while starving others, and the `_mem_analyzer` watches for memory climbing indicating a leak. It returns a `Diagnosis` object containing the culprit, victims and a suggested action.
- **`healer.py` (Targeted Mitigation)**
  - **Purpose:** Executes the system fix based on the root cause
  - **Working:** Maps a rogue PID to its parent `systemd` service via `/proc/{pid}/cgroup`. It will attempt to `systemctl restart` the service, if no service is found, it falls back to creating a `cgroup` to hard-cap the specific PID's CPU usage to 20% of one core. It includes a cooldwon mechanism to prevent repeated actions.
- **`healer_group.py` (Group Mitigation Variant)**
  - **Purpose:** An alternative healing module tailored for multi-purpose environments. 
  - **Working:** Similar to `healer.py`, but designed to handle many worker processes sharing the same command name. Instead of throttling a single PID, it rounds up all offending PIDs sharing the command name and throttles the entire group to a shared 20% CPU limit.
  
## Hardware Failsafe
- **`hwdog.py` (Hardware Watchdog)**
  - **Purpose:** Prevents total system lockups by interfacing with the SoC's hardware timer. 
  - **Working:** Opens `/dev/watchdog` with write-only access to arm the hardware countdown timer. The `pet()` method writes to the file to reset the timer. If the daemon crashes and stops petting, the system automatically reboots. It safely disarms the timer (by writing 'V') upon a clean shutdown so the system doesn't reboot unnecessarily.

## Hardware & Deep Metrics
- **`sysmetrics.py` (Sensors & System Stats)
  - **Purpose:** Gathers hardware-level diagnostics and detailed system-wide resource utilization.
  - **Working:** It reads `/sys/class/thermal/thermal_zone0/temp` to monitor the SoC temperature and categorizes it as normal, warm, or hot to indicate potential thermal throttling. It calculats total system RAM utilization by parsing `MemTotal` and `MemAvailable` from `/proc/meminfo`. Finally, it uses a `PerCoreCpu` class to track overall and individual per-core CPU percentages by continuously sampling CPU jiffies from `/proc/stat`.
