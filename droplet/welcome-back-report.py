#!/usr/bin/env python3
"""Welcome-back tracker report (temporary, added 2026-11-30).

Reads the rd-wb.gif hits the login page's tracker leaves in nginx's access log
(njeremoto.js section 5) and checks every "connect" against RADIUS: did that
device start a session within CONNECT_WINDOW seconds of tapping Connect?

Run on the droplet (it needs the nginx logs and local MySQL socket auth),
from a laptop:

    ssh -i ~/.ssh/<droplet-key> root@165.232.33.196 'python3 -' < droplet/welcome-back-report.py

nginx and MySQL both run on UTC on the droplet, so timestamps compare directly.
Delete this script together with the tracker once the feature is proven.
"""

from __future__ import annotations

import collections
import datetime as dt
import glob
import gzip
import re
import subprocess
import urllib.parse

LOGS = "/var/log/nginx/access.log*"
CONNECT_WINDOW = 120  # seconds from "connect" tap to RADIUS session start

LINE_RE = re.compile(
    r'\[(?P<time>[^\]]+)\] "GET [^"]*?/rd-wb\.gif\?(?P<query>[^" ]*) HTTP[^"]*" \d+ \S+ "[^"]*" "(?P<ua>[^"]*)"'
)


def platform(ua: str) -> str:
    if re.search(r"iPhone|iPad|iPod", ua):
        return "iPhone/iPad"
    if "Android" in ua:
        return "Android"
    return "other"


def mac_key(mac: str) -> str:
    """12 uppercase hex digits, or "" — compared format-insensitively in SQL."""
    digits = re.sub(r"[^0-9A-Fa-f]", "", mac or "").upper()
    return digits if len(digits) == 12 else ""


def show_mac(mac: str) -> str:
    return "-".join(mac[i : i + 2] for i in range(0, 12, 2)) if mac else "(no mac)"


def read_events():
    events = []
    for path in sorted(glob.glob(LOGS)):
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", errors="replace") as fh:
            for line in fh:
                if "rd-wb.gif" not in line:
                    continue
                m = LINE_RE.search(line)
                if not m:
                    continue
                q = urllib.parse.parse_qs(m["query"])
                events.append(
                    {
                        "time": dt.datetime.strptime(m["time"], "%d/%b/%Y:%H:%M:%S %z").replace(tzinfo=None),
                        "event": (q.get("e") or ["?"])[0],
                        "mac": mac_key((q.get("mac") or [""])[0]),
                        "status": (q.get("status") or [""])[0],
                        "platform": platform(m["ua"]),
                    }
                )
    return sorted(events, key=lambda e: e["time"])


def session_after(mac: str, when: dt.datetime) -> tuple[str, str] | str | None:
    """First RADIUS session from this MAC starting within CONNECT_WINDOW of
    when, None if there is none, or an error string if MySQL failed."""
    if not mac:
        return None
    start = when.strftime("%Y-%m-%d %H:%M:%S")
    end = (when + dt.timedelta(seconds=CONNECT_WINDOW)).strftime("%Y-%m-%d %H:%M:%S")
    sql = (
        "SELECT username, acctstarttime FROM ("
        " SELECT username, acctstarttime, callingstationid FROM radacct"
        " UNION ALL SELECT username, acctstarttime, callingstationid FROM radacct_history"
        # RouterOS sends 3E-37-08-...; compare on hex digits so any format matches.
        f") s WHERE REPLACE(REPLACE(UPPER(callingstationid), '-', ''), ':', '') = '{mac}'"
        f" AND acctstarttime BETWEEN '{start}' - INTERVAL 5 SECOND AND '{end}'"
        " ORDER BY acctstarttime LIMIT 1"
    )
    try:
        out = subprocess.run(["mysql", "-N", "rd", "-e", sql], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as err:
        return f"LOOKUP ERROR: {getattr(err, 'stderr', '') or err}".strip()
    row = out.strip().split("\t")
    return (row[0], row[1]) if len(row) == 2 else None


def main():
    events = read_events()
    if not events:
        print("No tracker events yet.")
        return

    print(f"Tracker events {events[0]['time']} .. {events[-1]['time']} UTC\n")
    counts = collections.Counter((e["event"], e["platform"]) for e in events)
    platforms = sorted({e["platform"] for e in events})
    print(f"{'event':<10}" + "".join(f"{p:>14}" for p in platforms) + f"{'total':>8}")
    for event in ("miss", "fail", "error", "shown", "connect"):
        row = [counts[(event, p)] for p in platforms]
        print(f"{event:<10}" + "".join(f"{n:>14}" for n in row) + f"{sum(row):>8}")
    devices = {e["mac"] for e in events if e["event"] == "shown" and e["mac"]}
    print(f"\nDevices shown the banner: {len(devices)}")

    connects = [e for e in events if e["event"] == "connect"]
    if connects:
        print(f"\nConnect taps -> RADIUS session from the same device within {CONNECT_WINDOW}s:")
        ok = 0
        for e in connects:
            hit = session_after(e["mac"], e["time"])
            if isinstance(hit, tuple):
                ok += 1
                result = f"OK  {hit[0]} started {hit[1]}"
            else:
                result = hit or "NO SESSION FOUND"
            print(f"  {e['time']}  {e['platform']:<12} {show_mac(e['mac']):<18} {result}")
        print(f"\n{ok}/{len(connects)} taps got the device back online.")

    fails = [e for e in events if e["event"] == "fail"]
    if fails:
        print("\nLookup failures (network/CORS/timeout) by platform:", dict(collections.Counter(e["platform"] for e in fails)))
    errors = [e for e in events if e["event"] == "error"]
    if errors:
        print("ERPNext error replies by status:", dict(collections.Counter(e["status"] or "?" for e in errors)))


if __name__ == "__main__":
    main()
