---
# 🐧 Hobby Server Monitor & LXD Management System

An ultra-lightweight, high-performance web dashboard and REST API designed to monitor and provision local LXD system containers. Built with a strict focus on **Resource Efficiency** (low CPU/RAM footprint) and **Security** (role-based access control, tokenized execution, and container kernel isolation).

---

## 🏗️ Technical Architecture

The platform follows a decoupled client-server architecture. The Python backend runs the Falcon REST API server alongside a lightweight background metrics collection daemon.


```

┌─────────────────────────────────────────────────────────────────────────┐
│                          USER BROWSER / UI                              │
│  Astro v7 (Zero-JS SSR Framework) + Tailwind CSS (Utility-First UI)     │
└────────────────────────────────────┬────────────────────────────────────┘
│ HTTP / REST (JSON)
▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         PYTHON BACKEND SERVER                           │
│  Falcon Web Framework (WSGI) + PyLXD SDK (Linux Container Control)      │
└──────────────┬─────────────────────┬─────────────────────┬──────────────┘
│                     │                     │
▼                     ▼                     ▼
┌──────────────────────┐    ┌─────────────────┐    ┌──────────────────────┐
│    SQLite3 DB        │    │ TinyFlux TSDB   │    │  LXD Unix Daemon     │
│ (Users, Auth, Quotas,│    │ (Time-Series    │    │ (/var/snap/lxd/.../  │
│ Container Ownership) │    │ Metrics Engine) │    │  unix.socket)        │
└──────────────────────┘    └─────────────────┘    └──────────┬───────────┘
│ Kernel System
▼
┌──────────────────────┐
│ Linux Containers     │
│ (CGroups, Namespaces)│
└──────────────────────┘

```

---

## 🛠️ Tech Stack & Design Justification

| Layer | Technology Used | Rationale / Trade-offs |
| :--- | :--- | :--- |
| **Frontend UI** | Astro v7 + Tailwind CSS | Zero-JS Server-Side Rendering (SSR) maintains a minimal memory footprint while delivering near-instant page loads compared to heavy SPA frameworks. |
| **Backend API** | Falcon WSGI Framework (Python 3.10+) | Minimalist bare-metal speed (<25MB idle RAM usage) without the heavy ORM/middleware bloat of Django or FastAPI. |
| **Relational DB** | SQLite3 (`app.db`) | Embedded, serverless SQL engine. Eliminates running separate database daemons (`postgresd`/`mysqld`), saving 100MB+ host RAM. |
| **Time-Series TSDB**| TinyFlux (`metrics.json`) | Lightweight, file-based TSDB running directly inside Python. Replaces resource-heavy enterprise TSDB daemons like Prometheus/InfluxDB. |
| **Container Engine**| LXD & `pylxd` | Managed via Unix domain socket. System containers act as full Linux virtual instances (with systemd/init) while avoiding heavy VM hypervisor overhead. |

---

## ⚡ Key Features & Security Model

* **Google OAuth 2.0 & Invitation Gate**: Single Sign-On (SSO) used strictly for identity verification. Uninvited accounts are blocked with an HTTP 403 Forbidden response.
* **Bootstrap Admin System**: The initial login matching `BOOTSTRAP_ADMIN_EMAIL` automatically gains administrative privileges and default quotas.
* **Resource Quotas & Enforcement**: Admins allocate individual user hardware bounds (Max CPU cores, RAM MB, and Disk GB). The backend enforces server-side quota checks before container provisioning.
* **Isolated Remote Command Execution**: Safe shell command executions run through `pylxd` container execution streams without shell invocation (`subprocess.Popen(shell=True)`) on the host system.
* **Background Metrics Daemon**: `collector.py` polls active LXD containers every 10 seconds in a background thread and records metrics (RAM usage, Network RX/TX, Process counts) into TinyFlux.

---

## 🗄️ Database Schema & Storage Layout

### SQLite Relational Schema (`app.db`)
* **`users`**: Stores user ID, unique Google email, assigned role (`admin` vs `user`), and creation timestamp.
* **`quotas`**: Maps 1-to-1 with `users` to store `max_cpu_cores`, `max_ram_mb`, and `max_disk_gb` with cascading deletion.
* **`container_assignments`**: Maps container ownership and permissions between non-admin users and container instances.
* **`audit_logs`**: Fulfills audit logging requirements by tracking destructive and privilege-changing actions (e.g., container deletion, quota updates).

### TinyFlux Time-Series Layout (`metrics.json`)
* **Measurement**: `container_metrics`
* **Tags**: `container_name`, `status`
* **Fields**: `ram_mb` (float), `rx_bytes` (int), `tx_bytes` (int), `processes` (int)

---

## 📂 Project Module Structure

```text
├── backend/
│   ├── app.py                 # Falcon API entrypoint, routes, and middleware mounting
│   ├── db/
│   │   └── database.py        # SQLite parameterised connection manager
│   ├── middleware/
│   │   └── auth.py            # Session token generator & Auth/RequireAdmin middleware
│   ├── routes/
│   │   ├── auth.py            # Google OAuth2 login redirect and code callback logic
│   │   ├── users.py           # Admin endpoint for invites, RBAC, and quota management
│   │   ├── containers.py      # LXD container CRUD lifecycle endpoints
│   │   └── exec.py            # Secure terminal execution handler
│   └── services/
│       └── collector.py       # 10s background daemon thread for TinyFlux metric polling
└── dashboard/                 # Astro v7 + Tailwind CSS frontend interface
    └── src/
        └── pages/             # Route pages: index.astro, login.astro, dashboard.astro

```

---

## 🚀 Getting Started

### Prerequisites

* **Ubuntu 22.04 / 24.04** or **WSL2 (with `systemd` enabled)**
* **Python 3.10+** & **Node.js 18+**
* **LXD 5.x+** installed and initialized (`lxd init --minimal`)

### 1. LXD & Host Setup

```bash
# Add current user to LXD group
sudo usermod -aG lxd $USER
newgrp lxd

# Verify LXD setup
lxd init --minimal

```

### 2. Backend Setup (Falcon API)

```bash
cd backend

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install falcon pylxd tinyflux gunicorn requests

# Create .env configuration file
cp .env.example .env

```

Configure your local `.env` file:

```env
PORT=8000
HOST=0.0.0.0
GOOGLE_CLIENT_ID=your_google_client_id
GOOGLE_CLIENT_SECRET=your_google_client_secret
REDIRECT_URI=http://localhost:8000/api/auth/callback
SECRET_KEY=your_random_secret_string
BOOTSTRAP_ADMIN_EMAIL=your_email@gmail.com

```

Initialize the database and start up the backend server:

```bash
python3 app.py

```

### 3. Frontend Setup (Astro Dashboard)

```bash
cd dashboard

# Install dependencies
npm install

# Start development server
npm run dev

```

Navigate to `http://localhost:4321` in your browser to sign in via Google OAuth.

---

## 📑 REST API Endpoint Summary

| Method | Endpoint | Access Level | Function |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Public | System status and database readiness check |
| `GET` | `/api/auth/login` | Public | Initiates Google OAuth redirection handshake |
| `GET` | `/api/auth/callback` | Public | Exchanges OAuth code, issues JWT session token |
| `GET` | `/api/users` | Admin | Lists all invited users and their associated quotas |
| `POST` | `/api/users` | Admin | Invites user by email and allocates hardware bounds |
| `GET` | `/api/containers` | Authenticated | Lists active containers owned by or assigned to user |
| `POST` | `/api/containers` | Authenticated | Provisions a new LXD container (with quota validation) |
| `POST` | `/api/containers/{id}/exec` | Authenticated | Executes terminal commands inside container namespace |
| `GET` | `/api/containers/{id}/metrics` | Authenticated | Fetches historical TSDB time-series data for charting |

```

```