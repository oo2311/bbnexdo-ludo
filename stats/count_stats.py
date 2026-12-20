#!/usr/bin/env python3
"""Daily snapshot of BBNEXDO飞行棋 hidden counters (妈咪 2026-12-20: 每天记下数量方便看/写简历).

Counters live in MantleDB namespaces hardcoded in the game code, NOT tied to
any GitHub account: if the game moves to a new account with the same
index.html, counting continues into the same pool and these numbers stay
retrievable by listing:
  players: bbnexdo-ludo-players1-81a59018-s{0..31}   u- entries (1 per device)
  games:   bbnexdo-ludo-games1-81a59018-s{0..127}    g- entries (1 per game)
  rooms:   bbnexdo-ludo-81a59018 + -s{00..ff}        room- entries (distinct codes)
Appends one JSON line per run to stats_daily.jsonl next to this script.
"""
import concurrent.futures
import datetime
import json
import pathlib
import time
import urllib.error
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
HERE = pathlib.Path(__file__).resolve().parent
LOG = HERE / "stats_daily.jsonl"  # stats/stats_daily.jsonl in the repo


def list_ns(ns, tries=3):
    for i in range(tries):
        req = urllib.request.Request(f"https://mantledb.sh/v2/list/{ns}", headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read() or b"null").get("entries", [])
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            time.sleep(0.6 * (i + 1))
        except Exception:
            time.sleep(0.6 * (i + 1))
    return None  # failed: caller records the gap instead of a fake 0


TZ = datetime.timezone(datetime.timedelta(hours=8))


def count_prefix(namespaces, prefix, today=None):
    """Total entries with prefix, plus how many were created today
    (Asia/Shanghai calendar day, from each entry's updated_at)."""
    total, failed, today_count = 0, 0, 0
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        for entries in ex.map(list_ns, namespaces):
            if entries is None:
                failed += 1
            else:
                for e in entries:
                    if e.get("path", "").startswith(prefix):
                        total += 1
                        ts = e.get("updated_at")
                        if today and ts:
                            d = datetime.datetime.fromtimestamp(ts / 1000, TZ).strftime("%Y-%m-%d")
                            if d == today:
                                today_count += 1
    return total, failed, today_count


def count_rooms():
    base = "bbnexdo-ludo-81a59018"
    namespaces = [base] + [f"{base}-s{n:02x}" for n in range(256)]
    codes, failed = set(), 0
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        for entries in ex.map(list_ns, namespaces):
            if entries is None:
                failed += 1
            else:
                for e in entries:
                    if e.get("path", "").startswith("room-"):
                        codes.add(e["path"])
    return len(codes), failed


def main():
    now = datetime.datetime.now(TZ)
    # Scheduled 23:59; if the runner starts a few minutes late past
    # midnight, still record the day that just ended.
    target = now if now.hour >= 12 else now - datetime.timedelta(days=1)
    today = target.strftime("%Y-%m-%d")
    players, pf, players_today = count_prefix(
        [f"bbnexdo-ludo-players1-81a59018-s{s}" for s in range(32)], "u-", today)
    games, gf, games_today = count_prefix(
        [f"bbnexdo-ludo-games1-81a59018-s{s}" for s in range(128)], "g-", today)
    rooms, rf = count_rooms()
    rec = {
        "date": today,
        "at": now.strftime("%Y-%m-%d %H:%M:%S %z"),
        "players_today": players_today,
        "games_today": games_today,
        "rooms_today": None,  # filled from delta vs previous snapshot below
        "players_cumulative": players,
        "games_cumulative": games,
        "rooms_cumulative": rooms,
        "failed_shards": {"players": pf, "games": gf, "rooms": rf},
    }
    prev = None
    if LOG.exists():
        lines = [l for l in LOG.read_text().splitlines() if l.strip()]
        if lines:
            try:
                prev = json.loads(lines[-1])
            except Exception:
                prev = None
    if prev and isinstance(prev.get("rooms_cumulative"), int):
        rec["rooms_today"] = rooms - prev["rooms_cumulative"]
    with LOG.open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False))
    if prev:
        print("delta vs prev snapshot:",
              "players", players - prev.get("players_cumulative", players),
              "games", games - prev.get("games_cumulative", games),
              "rooms", rooms - prev.get("rooms_cumulative", rooms),
              "prev at", prev.get("at"))


if __name__ == "__main__":
    main()
