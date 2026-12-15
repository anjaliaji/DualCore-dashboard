# DualCore-dashboard
This project consists of an automated, self-healing system monitoring daemon that is designed for Embedded Linux environments. It tracks system resources in real-time, detects anomalous process behaviour, diagnoses the root cause of the resource contention, and automatically suspends high CPU consuming processes to keep the system stable. Additionally, it features a real-time web dashboard and integrates directly with a hardware watchdog to ensure absolute system recovery in the event of a total freeze.

## Architecture Block Diagram
![Architecture Block Diagram](Architecture_Block_Diagram.png)

### Team Members
- Anjali Aji (Team Creator)
- Nilanjan Chowdhury (Member)

## Key Implementation Details
- **Low-Overhead Monitoring:** Reading directly from `/proc` to sample CPU and physical memory without heavy dependencies.
- **Intelligent Anomaly Detection:** Usage of Exponentially Weighted Moving Average (EWMA) and z-scores to learn the "normal" behavior of each process and flag abnormal spikes in CPU or memory.
- **Automated Root-Cause Analysis:** Analyzing system state to distinguish between primary culprit and its victims.
- **Self-Healing Mechanisms:** Automatically mitigating issues by restarting the associated `systemd` service or throttling the rogue process(es) CPU usage to 20% using `cgroups`.
- **Hardware Watchdog Integration:** Continuously resets the `/dev/watchdog` hardware timer. If the daemon orperating system crashes, the hardware will physcailly reboot the board.
- **Real-Time Dashboard:** Provides a live FastAPI/WebSocket-powered web interface to view the system health, active anomalies, and recent healing actions. 

## Operation Modes:
- **Dry-Run vs Live Heal:** Running with `--heal` will allow the daemon to actively restart services and throttle processes. Without it, the daemon only logs what it would do.
- **Watchdog Arming:** Run with `--arm-hardware-reboot` to arm the hardware time. If this flag is omitted, it runs in a safe simulation mode.

## Implementation
- **YouTube Demo:** [Watch the Implementation](https://www.youtube.com/watch?v=aZyEFB_7cAo)
