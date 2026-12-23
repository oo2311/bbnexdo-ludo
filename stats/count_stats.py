#!/usr/bin/env python3
"""Daily snapshot of BBNEXDO飞行棋 hidden counters (妈咪 2026-12-20: 每天记下数量方便看/写简历).

Counters live in MantleDB namespaces hardcoded in the game code, NOT tied to
any GitHub account: if the game moves to a new account with the same
index.html, counting continues into the same pool and these numbers stay
retrievable by exporting:
  players: bbnexdo-ludo-players1-81a59018-s{0..31}   players/u- entries (1 per device, body.first)
  games:   bbnexdo-ludo-games1-81a59018-s{0..127}    g- entries (1 per game, body.t)
  rooms:   bbnexdo-ludo-81a59018 + -s{00..ff}        room- entries (distinct codes, body.createdAt)

零点口径 (2026-12-24 修正): GitHub Actions 常把 23:59 的任务延迟到次日凌晨才跑,
旧版直接数"跑的那一刻"的累计总数,会把次日凌晨的新增混进前一天那行
(例: 12-23 那行凌晨 4:56 才记,累计玩家写成 439,零点时其实是 431)。
现在所有数字都按条目自己的时间戳切分: *_today 只数目标日当天(Asia/Shanghai),
*_cumulative 只数时间戳 <= 目标日 24:00 的条目。无论任务几点跑,
记的都是目标日零点那一刻的数。重跑同一天会替换那一行,不重复追加。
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
TZ = datetime.timezone(datetime.timedelta(hours=8))


def export_ns(ns, tries=3):
    for i in range(tries):
        req = urllib.request.Request(f"https://mantledb.sh/v2/export/{ns}", headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read() or b"null").get("entries", {})
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            time.sleep(0.6 * (i + 1))
        except Exception:
            time.sleep(0.6 * (i + 1))
    return None  # failed: caller records the gap instead of a fake 0


def entry_date(body):
    """Asia/Shanghai calendar date an entry was created, from its own
    timestamp: games body.t / rooms body.createdAt (ms epoch),
    players body.first (ISO string). None if unparseable."""
    if not isinstance(body, dict):
        return None
    for key in ("t", "createdAt"):
        ts = body.get(key)
        if isinstance(ts, (int, float)) and ts > 0:
            return datetime.datetime.fromtimestamp(ts / 1000, TZ).strftime("%Y-%m-%d")
    first = body.get("first")
    if first:
        try:
            dt = datetime.datetime.fromisoformat(str(first).replace("Z", "+00:00"))
            return dt.astimezone(TZ).strftime("%Y-%m-%d")
        except Exception:
            return str(first)[:10]
    return None


def count_asof(namespaces, prefix, target_date, dedupe=False):
    """(cumulative, failed_shards, today_count) as of target_date 24:00.
    Entries timestamped after target_date (e.g. next-morning players when
    the runner is delayed past midnight) are excluded from both numbers.
    Entries with no parseable timestamp count toward cumulative only,
    since they cannot be proven to be after the cutoff."""
    cumulative, failed, today_count = 0, 0, 0
    seen = set()
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        for entries in ex.map(export_ns, namespaces):
            if entries is None:
                failed += 1
                continue
            if isinstance(entries, list):
                entries = {e.get("path", ""): e for e in entries}
            for path, body in entries.items():
                if not path.split("/")[-1].startswith(prefix):
                    continue
                if dedupe:
                    if path in seen:
                        continue
                    seen.add(path)
                d = entry_date(body)
                if d is not None and d > target_date:
                    continue  # created after the cutoff: next day's data
                cumulative += 1
                if d == target_date:
                    today_count += 1
    return cumulative, failed, today_count


def main():
    now = datetime.datetime.now(TZ)
    # Scheduled 23:59; if the runner starts late past midnight, still
    # record the day that just ended. Counts are cut off at that day's
    # 24:00 by entry timestamp, so a delayed run stays accurate.
    target = now if now.hour >= 12 else now - datetime.timedelta(days=1)
    today = target.strftime("%Y-%m-%d")
    players, pf, players_today = count_asof(
        [f"bbnexdo-ludo-players1-81a59018-s{s}" for s in range(32)], "u-", today)
    games, gf, games_today = count_asof(
        [f"bbnexdo-ludo-games1-81a59018-s{s}" for s in range(128)], "g-", today)
    base = "bbnexdo-ludo-81a59018"
    rooms, rf, rooms_today = count_asof(
        [base] + [f"{base}-s{n:02x}" for n in range(256)], "room-", today,
        dedupe=True)
    rec = {
        "date": today,
        "at": now.strftime("%Y-%m-%d %H:%M:%S %z"),
        "players_today": players_today,
        "games_today": games_today,
        "rooms_today": rooms_today,
        "players_cumulative": players,
        "games_cumulative": games,
        "rooms_cumulative": rooms,
        "failed_shards": {"players": pf, "games": gf, "rooms": rf},
    }
    rows = []
    if LOG.exists():
        for line in LOG.read_text().splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    # Re-running a recorded date replaces that row instead of duplicating it.
    rows = [r for r in rows if r.get("date") != today]
    rows.append(rec)
    rows.sort(key=lambda r: r.get("date", ""))
    LOG.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
    print(json.dumps(rec, ensure_ascii=False))


if __name__ == "__main__":
    main()
