#!/usr/bin/env python3
"""Connection funnel: how far each device gets, per day.

Steps, each counted as unique devices (MAC addresses) per day:

  joined  got an address from the router's DHCP (any device on the WiFi,
          even if no captive page ever opens) - /var/log/njeremoto-router.log,
          see mikrotik/07-join-logging.rsc
  opened  loaded the login page             - tracker e=open  (nginx log)
  buy     tapped "Buy a WiFi Voucher"       - tracker e=buy   (nginx log)
  paid    came back from checkout with a voucher - tracker e=paid
  online  started a RADIUS session          - radacct + radacct_history

Run on the droplet (it needs the logs and local MySQL socket auth), from a
laptop:

    ssh -i ~/.ssh/<droplet-key> root@165.232.33.196 'python3 - --days 14' < droplet/funnel-report.py

Logs and MySQL are UTC on the droplet; days are reported in cafe time.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import gzip
import re
import subprocess
import urllib.parse
from zoneinfo import ZoneInfo

CAFE_TZ = ZoneInfo("Africa/Harare")
JOIN_LOGS = "/var/log/njeremoto-router.log*"
NGINX_LOGS = "/var/log/nginx/access.log*"
# Cafe equipment, not customers: the customer AP and the hotspot bypass list
# (router /ip hotspot ip-binding). Keep in step with the router.
NOT_CUSTOMERS = {
    "D40DAB062830",  # AP3000-Outdoor (customer access point on ether2)
    "B07B25659851",  # mgmt laptop ngift-pc
    "960C13F03556",  # osmond-work
    "ACD1B8DB1FDF",  # mugweni-inspiron3542 work laptop
}
STEPS = ("joined", "opened", "buy", "paid", "online")
TRACKER_STEPS = {"open": "opened", "buy": "buy", "paid": "paid"}

# "<RFC 3339 receive time> <raw syslog> ... assigned 192.168.88.37 for B0:E4:5C:27:EF:F2 Samsung"
# \b keeps "deassigned" (lease released) out.
JOIN_RE = re.compile(r"^(?P<time>\S+) .*\bassigned \S+ for (?P<mac>[0-9A-Fa-f:]{17})")
TRACKER_RE = re.compile(r'\[(?P<time>[^\]]+)\] "GET [^"]*?/rd-wb\.gif\?(?P<query>[^" ]*) HTTP')


def mac_key(mac: str) -> str:
    """12 uppercase hex digits, or "" when it is not a MAC."""
    digits = re.sub(r"[^0-9A-Fa-f]", "", mac or "").upper()
    return digits if len(digits) == 12 else ""


def cafe_day(utc: dt.datetime) -> dt.date:
    return utc.replace(tzinfo=dt.timezone.utc).astimezone(CAFE_TZ).date()


def log_lines(pattern: str):
    for path in sorted(glob.glob(pattern)):
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", errors="replace") as fh:
            yield from fh


def read_joins(seen, since: dt.datetime) -> None:
    for line in log_lines(JOIN_LOGS):
        m = JOIN_RE.search(line)
        if not m:
            continue
        when = dt.datetime.fromisoformat(m["time"]).astimezone(dt.timezone.utc).replace(tzinfo=None)
        if when >= since:
            seen["joined"][cafe_day(when)].add(mac_key(m["mac"]))


def read_tracker(seen, since: dt.datetime) -> None:
    for line in log_lines(NGINX_LOGS):
        if "rd-wb.gif" not in line:
            continue
        m = TRACKER_RE.search(line)
        if not m:
            continue
        q = urllib.parse.parse_qs(m["query"])
        step = TRACKER_STEPS.get((q.get("e") or [""])[0])
        mac = mac_key((q.get("mac") or [""])[0])
        if not step or not mac:
            continue
        when = dt.datetime.strptime(m["time"], "%d/%b/%Y:%H:%M:%S %z").astimezone(dt.timezone.utc).replace(tzinfo=None)
        if when >= since:
            seen[step][cafe_day(when)].add(mac)


def read_online(seen, since: dt.datetime) -> None:
    start = since.strftime("%Y-%m-%d %H:%M:%S")
    sql = (
        f"SELECT callingstationid, acctstarttime FROM radacct WHERE acctstarttime >= '{start}'"
        f" UNION ALL SELECT callingstationid, acctstarttime FROM radacct_history WHERE acctstarttime >= '{start}'"
    )
    out = subprocess.run(["mysql", "-N", "-B", "rd", "-e", sql], capture_output=True, text=True, check=True).stdout
    for row in out.splitlines():
        mac, _, started = row.partition("\t")
        mac = mac_key(mac)
        if mac and started and started != "NULL":
            seen["online"][cafe_day(dt.datetime.strptime(started, "%Y-%m-%d %H:%M:%S"))].add(mac)


def print_row(label: str, sets: dict[str, set[str]]) -> None:
    joined = sets["joined"]
    counts = [len(sets[s]) for s in STEPS]
    not_opened = len(joined - sets["opened"])
    not_online = len(joined - sets["online"])
    print(f"{label:<12}" + "".join(f"{n:>8}" for n in counts) + f"{not_opened:>12}{not_online:>12}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=14, help="cafe days to report, today included (default 14)")
    args = parser.parse_args()

    today = dt.datetime.now(CAFE_TZ).date()
    first = today - dt.timedelta(days=args.days - 1)
    since = dt.datetime.combine(first, dt.time(), CAFE_TZ).astimezone(dt.timezone.utc).replace(tzinfo=None)

    seen: dict[str, dict[dt.date, set[str]]] = {s: collections.defaultdict(set) for s in STEPS}
    read_joins(seen, since)
    read_tracker(seen, since)
    read_online(seen, since)

    for step in seen.values():
        for macs in step.values():
            macs -= NOT_CUSTOMERS

    print(f"Connection funnel {first} .. {today} (cafe time), unique devices\n")
    print(f"{'day':<12}" + "".join(f"{s:>8}" for s in STEPS) + f"{'not opened':>12}{'not online':>12}")
    total: dict[str, set[str]] = {s: set() for s in STEPS}
    day = first
    while day <= today:
        sets = {s: seen[s].get(day, set()) for s in STEPS}
        print_row(str(day), sets)
        for s in STEPS:
            total[s] |= sets[s]
        day += dt.timedelta(days=1)
    print_row("all days", total)

    print(
        "\nnot opened = joined but the login page never loaded that day."
        "\nnot online = joined but no RADIUS session started that day."
        "\nonline can exceed paid: counter vouchers, welcome back and permanent users skip checkout."
    )
    if not total["joined"]:
        print("\nNo join lines found: is mikrotik/07-join-logging.rsc deployed?")


if __name__ == "__main__":
    main()
