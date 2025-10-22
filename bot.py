# =============================
# Uptime Cleaner Bot (Python, discord.py v2)
# =============================
# Supprime automatiquement les paires de messages UP/DOWN dans un canal.
# - Écoute en temps réel et fait un scan périodique (résilience).
# - Associe un message "UP" au dernier "DOWN" du même service (fenêtre configurable)
#   puis supprime les DEUX messages.
# - Persistance SQLite pour survivre aux redémarrages.
# - Config par variables d'environnement.
#
# ------------ Dépendances ------------
# requirements.txt :
#   discord.py>=2.3.2
#   PyYAML>=6.0.1
# ------------ Lancement ------------
#   python -m venv .discord && source .discord/bin/activate
#   pip install -r requirements.txt
#   export DISCORD_BOT_TOKEN="..."
#   export TARGET_CHANNEL_ID="123456789012345678"    # canal à nettoyer
#   export MATCH_WINDOW_HOURS="24"                   # fenêtre de correspondance DOWN->UP
#   export SCAN_INTERVAL_SEC="60"                    # scan de rattrapage
#   python uptime_cleaner.py
# ------------------------------------

import os
import re
import sqlite3
import logging
import yaml
from datetime import datetime, timezone, timedelta
from typing import List, Optional

import discord
from discord.ext import tasks

logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(levelname)s:%(name)s: %(message)s')
log = logging.getLogger('uptime-cleaner')
PROCESSED_UP = set()

# ---- Chargement depuis config.yaml ----
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)

TOKEN = cfg["discord"]["token"]
TARGET_CHANNEL_ID = cfg["discord"]["channel_id"]
MATCH_WINDOW_HOURS = int(cfg.get("match_window_hours", 24))
SCAN_INTERVAL_SEC = int(cfg.get("scan_interval_sec", 60))
CONFIG_PATH = os.getenv("UC_CONFIG", "config/config.yaml")
DB_PATH = os.getenv("UC_DB", "data/pending_downs.sqlite3")

UP_PATTERNS = cfg["patterns"]["up"]
DOWN_PATTERNS = cfg["patterns"]["down"]
SERVICE_PATTERNS = cfg["patterns"]["service"]

BATCH_LIMIT =  int(cfg.get("batch_limit", 5))      # <= traite au plus 5 paires par boucle
SLEEP_BETWEEN = int(cfg.get("sleep_between", 0.6)) # <= pause entre suppressions pour éviter 429

# ---------- Discord client ----------
intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)

# ---------- DB helpers ----------
def db_init():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_downs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL,
            service TEXT NOT NULL,
            msg_id INTEGER NOT NULL,
            ts INTEGER NOT NULL
        )
        """
    )
    con.commit()
    con.close()


def db_add_down(ch_id: int, service: str, msg_id: int):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute(
        "INSERT INTO pending_downs(channel_id, service, msg_id, ts) VALUES (?,?,?,?)",
        (ch_id, service, msg_id, int(datetime.now(timezone.utc).timestamp())),
    )
    con.commit()
    con.close()


def db_get_recent_down(ch_id: int, service: str, window_hours: int) -> Optional[dict]:
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cutoff = int((datetime.now(timezone.utc) - timedelta(hours=window_hours)).timestamp())
    cur.execute(
        "SELECT id, msg_id, ts FROM pending_downs WHERE channel_id=? AND service=? AND ts>=? ORDER BY ts DESC LIMIT 1",
        (ch_id, service, cutoff),
    )
    row = cur.fetchone()
    con.close()
    if row:
        return {"id": row[0], "msg_id": row[1], "ts": row[2]}
    return None


def db_remove(row_id: int):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("DELETE FROM pending_downs WHERE id=?", (row_id,))
    con.commit()
    con.close()


def db_cleanup_old(window_hours: int):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cutoff = int((datetime.now(timezone.utc) - timedelta(hours=window_hours)).timestamp())
    cur.execute("DELETE FROM pending_downs WHERE ts<?", (cutoff,))
    con.commit()
    con.close()

# ---------- Parsing helpers ----------

def message_text(msg: discord.Message) -> str:
    parts = [msg.content or ""]
    for e in (msg.embeds or []):
        parts.append(e.title or "")
        parts.append(e.description or "")
        for f in getattr(e, 'fields', []) or []:
            parts.append(f"{f.name}: {f.value}")
    return "\n".join([p for p in parts if p])


def matches_any(patterns: List[str], text: str) -> bool:
    t = text.lower()
    for pat in patterns:
        if re.search(pat, t, flags=re.IGNORECASE):
            return True
    return False


def extract_service(msg: discord.Message) -> Optional[str]:
    text = message_text(msg)
    for pat in SERVICE_PATTERNS:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            # renvoie le premier groupe non vide
            for g in m.groups():
                if g:
                    return g.strip()
    return None

# ---------- Core logic ----------
@bot.event
async def on_ready():
    log.info('Connecté en tant que %s', bot.user)
    db_init()
    background_scan.start()
    ch = bot.get_channel(TARGET_CHANNEL_ID)
    log.info("Target channel = %s (%s)", getattr(ch, "name", None), TARGET_CHANNEL_ID)

@bot.event
async def on_message(message: discord.Message):
    if message.channel.id != TARGET_CHANNEL_ID:
        return

    #log.info("[DBG] msg %s by %s webhook=%s embeds=%d content_len=%d",
    #         message.id, message.author, bool(message.webhook_id),
    #         len(message.embeds), len(message.content or ""))
    
    service = extract_service(message)
    if not service:
        return

    text = message_text(message)

    # DOWN: on enregistre
    if matches_any(DOWN_PATTERNS, text):
        db_add_down(message.channel.id, service, message.id)
        log.info("DOWN enregistré pour %s (msg %s)", service, message.id)
        return

    # UP: on cherche un DOWN associé et on supprime les deux
    if matches_any(UP_PATTERNS, text):
        row = db_get_recent_down(message.channel.id, service, MATCH_WINDOW_HOURS)
        if row:
            # supprimer d'abord l'UP (courant), puis le DOWN stocké
            try:
                await message.delete()
            except Exception:
                pass
            try:
                old = await message.channel.fetch_message(row['msg_id'])
                await old.delete()
            except Exception:
                pass
            db_remove(row['id'])
            log.info("UP associé trouvé → suppression UP %s + DOWN %s pour %s", message.id, row['msg_id'], service)
        return

# Scan périodique pour rattraper en cas de redémarrage (résilience)
@tasks.loop(seconds=SCAN_INTERVAL_SEC)
async def background_scan():
    ch = bot.get_channel(TARGET_CHANNEL_ID)
    if not isinstance(ch, discord.TextChannel):
        return

    db_cleanup_old(MATCH_WINDOW_HOURS)
    processed_pairs = 0

    try:
        # IMPORTANT : plus ancien -> plus récent
        async for msg in ch.history(limit=1000, oldest_first=True):
            # logs utiles (garde-les tant que tu valides le comportement)
            log.info("[SCAN] msg=%s webhook=%s embeds=%d",
                     msg.id, bool(msg.webhook_id), len(msg.embeds))

            service = extract_service(msg)
            if not service:
                continue

            text = message_text(msg)

            # 1) indexer d'abord les DOWN
            if matches_any(DOWN_PATTERNS, text):
                existing = db_get_recent_down(ch.id, service, MATCH_WINDOW_HOURS)
                if not existing or existing["msg_id"] != msg.id:
                    db_add_down(ch.id, service, msg.id)
                continue

            # 2) matcher les UP ensuite (et ne pas retraiter un UP)
            if matches_any(UP_PATTERNS, text):
                if msg.id in PROCESSED_UP:
                    continue
                row = db_get_recent_down(ch.id, service, MATCH_WINDOW_HOURS)
                if row:
                    # supprimer UP
                    try:
                        await msg.delete()
                        await asyncio.sleep(SLEEP_BETWEEN)
                    except Exception:
                        pass
                    # supprimer DOWN
                    try:
                        old = await ch.fetch_message(row["msg_id"])
                        await old.delete()
                        await asyncio.sleep(SLEEP_BETWEEN)
                    except Exception:
                        pass
                    db_remove(row["id"])
                    PROCESSED_UP.add(msg.id)
                    processed_pairs += 1

                    if processed_pairs >= BATCH_LIMIT:
                        log.info("Batch limite atteint (%s paires), on reprendra à la prochaine boucle.",
                                 BATCH_LIMIT)
                        break  # on stoppe ce tour pour laisser souffler l'API
    except Exception as e:
        log.warning("Erreur scan: %s", e)

if __name__ == '__main__':
    bot.run(TOKEN)
