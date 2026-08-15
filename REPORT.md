# Final Report — Hobby Server Monitor

## Time Spent

| Area | Time |
| --- | --- |
| Backend (API, auth, authorization) | 4.5 Hours |
| Dashboard (Astro frontend) | 4.0 Hours |
| LXD integration | 3.5 Hours |
| Background collector / TSDB | 3.0 Hours |
| Debugging | 2.5 Hours |
| Documentation / report | 1.0 Hours |
| **Total** | **18.5 Hours** |

## Key Decisions

1. **Storage Choice for Historical Metrics: TinyFlux vs. In-Memory Array**
   * **Choice Made:** Selected `TinyFlux` TSDB for historical metrics storage in `metrics.json`.
   * **Alternatives Considered:** Storing metrics in an in-memory Python list or expanding the primary SQLite database (`app.db`).
   * **Why Rejected:** In-memory storage loses all continuous data whenever the backend service restarts. Expanding SQLite with high-frequency telemetry writes creates database lock contention with active Falcon API requests. `TinyFlux` provides optimized, lightweight time-series queries using `TimeQuery` without locking main database operations.

2. **Terminal Execution Model: Synchronous Command Exec vs. WebSockets**
   * **Choice Made:** Implemented an API-driven execution modal calling `pylxd` container `execute()` endpoints.
   * **Alternatives Considered:** Setting up a full WebSocket server via Python `websockets` or `gevent`.
   * **Why Rejected:** A full WebSocket setup adds significant overhead, increases background process memory footprint, and introduces complex connection handling. For simple container maintenance tasks (e.g., checking `python3 --version` or system uptime), standard REST POST endpoints with structured terminal feedback are faster, cleaner, and less prone to resource leaks.

3. **Quota Allocation Enforcement Strategy**
   * **Choice Made:** Enforced resource budget checks (CPU cores, RAM MB, Disk GB) server-side prior to invoking `pylxd` creation routines.
   * **Alternatives Considered:** Relying strictly on client-side frontend validation or letting LXD reject invalid configurations post-creation.
   * **Why Rejected:** Client-side checks can be bypassed by manual API calls. Host-level LXD rejections occur late in the lifecycle, potentially creating partial container objects. Pre-validating requested resources against user quotas in the database guarantees host safety and instant feedback (400/403 errors).

4. **Database Migration Strategy: Incremental Schema Initializer**
   * **Choice Made:** Used `CREATE TABLE IF NOT EXISTS` hooks inside `init_db()` in `app.py`.
   * **Alternatives Considered:** Heavy migration tooling like Alembic or dropping/recreating tables on startup.
   * **Why Rejected:** Alembic introduces unnecessary complexity for SQLite setups. Dropping tables on app startup destroys active user accounts, containers, and audit logs. The lightweight native execution cleanly updates missing tables while preserving existing project data.

## Issues Encountered and Solutions

* **Issue 1: Token Handshake & Session Loading Bugs**
  * *What happened:* Initial authentication payloads from Google OAuth were failing to load in the dashboard session state, leading to endless redirects or missing authorization headers.
  * *Solution:* Refactored backend authorization middleware to consistently decode JWT claims and return normalized user payloads (`id`, `email`, `role`). Updated frontend state management in Astro to persist and attach bearer tokens across all background fetches.

* **Issue 2: Terminal Exec Persistence & Stopped Container Errors**
  * *What happened:* Executing shell commands inside stopped LXD containers caused backend uncaught exception crashes, leaving the UI terminal unresponsive.
  * *Solution:* Added container state pre-checks before triggering command execution. If a container is stopped, the API returns a graceful message (`Container 'x' is currently Stopped. It must be Running to execute commands`) rather than breaking the connection.

* **Issue 3: Collector Thread Memory & File Locking**
  * *What happened:* High-frequency background polling (every 10s) created temporary file locks on `metrics.json` when the frontend attempted to read metrics simultaneously.
  * *Solution:* Wrapped TinyFlux search queries inside read-locks within `backend/routes/metrics.py` and implemented background data pruning for entries older than 24 hours to prevent unconstrained JSON growth.

## What You Learned

* **LXD Python API (`pylxd`):** How to programmatically manage container lifecycles, read live resource statistics, and execute commands via the Unix socket socket bridge.
* **Time-Series Databases:** Setting up lightweight TSDB engine patterns using TinyFlux for decoupled metric logging.
* **Astro Component Lifecycle & Dashboard State:** Managing reactive modal components, terminal output streams, and chart renders inside an Astro-based frontend architecture.
* **Role-Based Access Control (RBAC):** Implementing 403 authorization guards, bootstrap admin auto-assignment, and quota constraints across RESTful Falcon endpoints.

## Bonus Features Implemented

* **Live Interactive Terminal Exec Modal:** Web-based terminal emulator allowing real-time command execution inside active LXD containers with output rendering.
* **Multi-Window Metrics Visualization:** Interactive line graphs charting RAM usage, active processes, and incoming/outgoing network bytes (RX/TX) over configurable time windows (15m, 1h, 24h).
* **Admin User Quota Panel:** Full UI control panel enabling administrators to grant system access, assign roles, and adjust per-user hardware budgets dynamically.

## Resource Measurements

* **Measurement Method:** Measured using Linux system monitor utilities (`ps aux`, `htop`) and Windows WSL process monitors over a continuous 1-hour test run with multiple active containers.
* **Measurements:**
  * **Backend API (Falcon) + Collector Idle RAM:** ~38.4 MB
  * **Backend Idle CPU Usage:** ~0.2% CPU
  * **Dashboard Frontend (Astro Node runtime):** ~24.1 MB
  * **Combined System Idle Footprint:** ~62.5 MB total RAM

## Known Limitations

* **LXD Snap Dependency:** Requires a local LXD installation and access to the Unix socket (`/var/snap/lxd/common/lxd/unix.socket`). Systems running without LXD installed run under simulated fallback modes.
* **Single-Node Architecture:** The server monitor is designed for a single host instance and does not support multi-node LXD clustering out of the box.

## AI Tool Usage

* **Tools Used:** GitHub Copilot / Gemini.
* **Parts Supported:** Assisted with generating repetitive Astro Tailwind UI layout scaffolding and validating `pylxd` syntax methods.
* **Rejections/Fixes:** 
  * *Rejected:* Generated code originally suggested using WebSockets for terminal execution, which was stripped out and replaced with lightweight REST execution handlers.
  * *Fixed:* AI suggestions missed token decoding checks for backend routes; manually implemented Falcon authorization middleware to enforce strict 403 responses.