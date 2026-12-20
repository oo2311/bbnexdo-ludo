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


def count_prefix(namespaces, prefix):
    total, failed = 0, 0
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        for entries in ex.map(list_ns, namespaces):
            if entries is None:
                failed += 1
            else:
                total += sum(1 for e in entries if e.get("path", "").startswith(prefix))
    return total, failed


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
    players, pf = count_prefix(
        [f"bbnexdo-ludo-players1-81a59018-s{s}" for s in range(32)], "u-")
    games, gf = count_prefix(
        [f"bbnexdo-ludo-games1-81a59018-s{s}" for s in range(128)], "g-")
    rooms, rf = count_rooms()
    tz = datetime.timezone(datetime.timedelta(hours=8))
    now = datetime.datetime.now(tz)
    rec = {
        "date": now.strftime("%Y-%m-%d"),
        "at": now.strftime("%Y-%m-%d %H:%M:%S %z"),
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
