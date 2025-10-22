<h1 align="center">🧹 Uptime Cleaner Bot</h1>

<p align="center">
  <b>A lightweight Python Discord bot that automatically cleans up “DOWN” / “UP” messages from monitoring tools (e.g., <a href="https://github.com/louislam/uptime-kuma">Uptime Kuma</a>).</b><br>
  Keeps your monitoring channels clean, readable, and noise-free.
</p>

<p align="center">
  <a href="https://www.docker.com/">
    <img src="https://img.shields.io/badge/Docker-Ready-blue?logo=docker&logoColor=white" alt="Docker Ready"/>
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white" alt="Python 3.12"/>
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License"/>
  </a>
</p>

---

## 🚀 Features

- 🔁 Monitors a Discord channel for “DOWN” / “UP” messages  
- 🧩 Matches an *UP* message with the last *DOWN* from the same service (within a configurable time window)  
- 🗑️ Automatically deletes both messages (DOWN + UP)  
- 💾 Persistent **SQLite** database to survive restarts  
- 🔍 Periodic scan for backlog cleanup and resilience  
- ⚙️ Simple **YAML-based** configuration  
- 🐳 Easy deployment via **Docker Compose**

---

## 🧠 Project structure

```
uptime-cleaner/
├── bot.py                # Main bot script
├── config/
│   └── config.yaml       # User configuration (token, patterns, etc.)
├── data/                 # SQLite database directory (auto-created)
├── requirements.txt      # Python dependencies
├── docker-compose.yaml   # Docker launch file
├── .gitignore
├── .dockerignore
└── README.md
```

---

## ⚙️ Configuration (`config/config.yaml`)

Minimal example:

```yaml
token: "YOUR_DISCORD_TOKEN"
target_channel_id: 123456789012345678

match_window_hours: 24
scan_interval_sec: 20
db_path: "pending_downs.sqlite"
batch_limit: 5
sleep_between: 0.8

patterns:
  up:
    - "\\b(up|online|restored|recovered|ok|resolved)\\b"
    - "\\bis\\s+up\\b"
  down:
    - "\\b(down|offline|unreachable|error|failed|incident)\\b"
    - "\\bis\\s+down\\b"
  service:
    - "Service\\s*Name\\s*[:\\-]?\\s*([A-Za-z0-9 _\\-.]+)"
    - "Your\\s+service\\s+([A-Za-z0-9 _\\-.]+)\\s+is"
    - "\\b([A-Za-z0-9._\\-]+)\\s+(?:is\\s+)?(down|up|online|offline)\\b"
    - "(\\d{1,3}(?:\\.\\d{1,3}){3})"
```

🟢 **Notes:**
- Uses your standard Discord bot token (not a webhook).  
- Channel is identified by its numeric ID (right-click → *Copy ID*).  
- Regex patterns can be customized to match your monitoring tool's output.

---

## 🐳 Deployment with Docker

### 1️⃣ Create your `docker-compose.yaml` file:

```yaml
version: "3.8"

services:
  uptime-cleaner:
    container_name: uptime-cleaner
    build: .
    restart: unless-stopped
    volumes:
      - ./config:/app/config
      - ./data:/app/data
    environment:
      - UC_CONFIG=/app/config/config.yaml
      - UC_DB=/app/data/pending_downs.sqlite
```

### 2️⃣ Start the container:
```bash
docker compose up -d
```

### 3️⃣ Check logs:
```bash
docker logs -f uptime-cleaner
```

---

## 🧩 Local development

### Manual setup:
```bash
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
python bot.py
```

### Using environment variables:
```bash
export UC_CONFIG=config/config.yaml
export UC_DB=data/pending_downs.sqlite
python bot.py
```

---

## 🧾 License

This project is licensed under the **MIT License**.  
You are free to use, modify, and redistribute it (see `LICENSE`).

---

## 👤 Author

🧑‍💻 **PetitPhoenix**  
Created to keep Discord monitoring channels clean and quiet 🌙  
Feedback and contributions welcome via GitHub Issues.
