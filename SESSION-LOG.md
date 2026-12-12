# Session Log — Full Project Dump

> Purpose: a complete, mineable record of the entire hotspot-cafe project so a
> future agent can reconstruct full context without re-doing discovery.
> This is a chronological narrative of everything done across the build,
> the time-cap bug fix, the profile-hardening work, and the slow-internet
> debugging. Pair with `README.md` (reference) and the `mikrotik/` + `droplet/`
> runbooks (as-built scripts).
>
> ⚠️ All passwords, PSKs, keys and the RADIUS site secret are **redacted** below.
> Repo is public — keep it that way (do not reintroduce live values).

---

## PART 0 — Background & architecture goal

Build a captive-portal WiFi hotspot for **Njeremoto Internet Cafe**:

- MikroTik hAP lite runs the portal + hotspot (single 2.4 GHz radio, 32 MB RAM).
- A DigitalOcean droplet runs **RADIUSDesk + FreeRADIUS 3.0** (CakePHP 4).
- Router ↔ droplet linked by **WireGuard**, so RADIUS survives Starlink's
  changing public IP (CGNAT).
- Vouchers (user=pass, time-limited) + permanent users, both rate-limited.

## PART 1 — Router bring-up (Phases 1–3)

Router: hAP lite RB941-2nD, RouterOS 7.22.2, identity `njeremoto-cafe-01`.

Phase 1 (`01-network-wan.rsc`):
- Removed `wlan1` from the bridge → becomes the WAN uplink (station to the Cudy).
- **Gotcha 1**: QuickSet left wlan1 in `station-pseudobridge`, which flaps
  endlessly when unbridged → `mode=station`.
- **Gotcha 2**: the Cudy 2.4 GHz PSK differs from the 5 GHz PSK (both redacted);
  the QuickSet-stored PSK was stale.
- WAN DHCP client `cudy-starlink-wan` → bound `192.168.1.137/24`, gw `192.168.1.1`.
- DNS set for future clients (later switched to AdGuard).

Phase 2 (`02-wireguard.rsc`):
- `wg1` = `10.10.10.2/32`, listen-port 13231, mtu 1420, peer → droplet
  `165.232.33.196:51820`, keepalive 25 s.
- **Gotcha 3**: RouterOS did NOT auto-create a route from the peer's
  allowed-address → `/ip route add dst-address=10.10.10.1/32 gateway=wg1`.
- Droplet `update-wireguard-peer.sh` swapped the dead (factory-reset) peer key.

Phase 3 (`03-hotspot-radius.rsc`):
- `/radius` (service=hotspot, secret = site-wide, 5000 ms,
  `require-message-auth=yes-for-request-resp`), `/radius incoming accept=yes port=1700`.
- `wg1` into LAN list (lets CoA + tunnel SSH through the input firewall).
- Replaced defconf DHCP with hotspot pool `192.168.88.2-254`, lease 1 h.
- **Gotcha 4**: MAC-bypass the management laptop **before** enabling the hotspot
  (the hotspot's dynamic firewall blocks SSH/WinBox to 192.168.88.1 for
  non-bypassed hosts). Mgmt laptop MAC bound as `bypassed` in `/ip hotspot ip-binding`.
- **Gotcha 5**: disabled `fasttrack` — fasttracked traffic bypasses queues, so
  per-user `Mikrotik-Rate-Limit` would silently not apply.
- `hsprof1`: `use-radius=yes radius-accounting=yes radius-interim-update=00:10:00
  login-by=http-chap,http-pap,cookie html-directory=hotspot`.
- `hotspot1` on bridge, `idle-timeout=5m`.
- Break-glass local user `admin` (local, no RADIUS accounting; password redacted).
- Custom Njeremoto portal uploaded to `hotspot/` (voucher tab auto-fills
  username=password; md5.js does the CHAP).

Portal CHAP flow (for scripting a login):
`chap-response = hex(md5(chap-id_byte + password + 16-byte-chap-challenge))`.
The challenge is embedded in the served login page as octal escapes, e.g.
`hexMD5('\107' + pwd + '\112\045...')`. POST to `http://192.168.88.1/login` with
`username`, `password` (hex), `popup=true`.

## PART 2 — Droplet + RADIUSDesk onboarding

- Droplet `165.232.33.196`; SSH `root@...` (key `~/.ssh/<droplet-key>`).
- UFW: `51820/udp`, `1812/udp` + `1813/udp` from `10.10.10.2`.
- RADIUSDesk: `https://radius.giftmugweni.com/` (admin `root`, password redacted).
- Site-wide secret (redacted) in `/etc/freeradius/3.0/sites-enabled/dynamic-clients`.
- Onboarded router: dynamic client id 37 "Njeremoto Cafe Router", type=mikrotik,
  `session_auto_close=3600`, `avail_for_all=1`. Deleted the orphan
  `unknown_dynamic_clients` row for `njeremoto-cafe-01`.
- `cloud_id=23`, realm "Dev" (id 19), timezone id 24.

RADIUSDesk v4 API pattern (important — differs from older docs):
- Auth: `POST /cake4/rd_cake/dashboard/authenticate.json` with body
  `token=&username=root&password=...` → returns `data.token`.
- All further calls: `POST /cake4/rd_cake/<controller>/<action>.json` with
  `token=<token>` in the **body** (not headers). `cloud_id` must be included
  where the controller requires it.
- Profile create: `profiles/simple-add.json` with `speed_limit_enabled`,
  `speed_download_amount`/`speed_download_unit`, `speed_upload_*`,
  `session_limit_enabled` + `session_limit` (→ `Simultaneous-Use`). WISPr
  attributes are what the API writes; `Mikrotik-Rate-Limit` (with burst) is set
  by direct radgroupreply edit.
- Voucher create: `vouchers/add.json` with `realm_id`, `profile_id`, `cloud_id`,
  `single_field=true` (user=pass), `never_expire=true`, `quantity`.
- Permanent user create: `permanent-users/add.json` with `realm_id`,
  `profile_id`, `username`, `password`, `active`. The realm "Dev" auto-appends
  `@dev` suffix → `owner@dev`.

## PART 3 — Verification (Phase 6, original 5M/5M build)

Verified end-to-end with voucher `fullchickens` (then 5M/5M profile):
tunnel pings, captive redirect, custom page, CHAP login, `SESSION-TIME-LEFT`
countdown, dynamic queue `limit-at=5M/5M`, accounting Start/Stop, CoA
disconnect (Admin-Reset), reboot self-recovery (Accounting-On retried until
tunnel up). Steady-state CPU 2 %, ~8.8 MiB free RAM.

## PART 4 — Time-cap bug (perpetual re-login) + fix

Problem: a time-capped profile (e.g. 2 min) auto-logged-out at the cap but the
same voucher could immediately re-login for a fresh full quota; `vouchers.time_used`
stayed NULL.

Root cause (two-fold):
1. `Rd-Used-Time` was computed from `user_stats` as
   `TIMESTAMPDIFF(created, timestamp)` — always ~0 because triggers insert
   `user_stats` rows with `created == timestamp`.
2. The cron jobs (`AccountingShell`, `VoucherShell`, `UsageTask`) weren't running.

Fix (chosen: repoint query + restore cron):
- `/etc/freeradius/3.0/policy.d/radiusdesk`: 6 `Rd-Used-Time` queries →
  `... (SELECT SUM(acctsessiontime) FROM radacct WHERE username=... AND
  acctstoptime IS NOT NULL)`.
- `src/Shell/Task/UsageTask.php`: `time_usage`, `time_usage_for_mac`,
  `find_no_reset_time_usage` likewise.
- `/etc/cron.d/radiusdesk`: 6 jobs (accounting, voucher, permanent-users
  sync-expiration, update_user_stats, rd auto_close, update_user_stats_dailies),
  paths normalized to `/var/www/rdcore/cake4/rd_cake` (symlink
  `/var/www/html/cake4 -> ../rdcore/cake4`).
- **Gotcha**: a leftover `.bak` inside `policy.d/` silently overrode edits
  (`$INCLUDE policy.d/` loads every file). Backups moved to `/root/freeradius-backups/`.

Verified both directions: exhausted voucher → `Reply-Message "Maximum usage
exceeded"`; fresh voucher accepted; full 2-min lifecycle re-test passed. Test
artifacts (`2min-test`, `scornfulwine`, `obesereaction`) deleted.

## PART 5 — Capacity analysis & profile hardening (this session)

Capacity reasoning (hardware-grounded):
- 650 MHz CPU + 32 MB RAM + fasttrack OFF → software-NAT ceiling ≈ 25–40 Mbps.
- Per-device budget: 480p ≈ 1–1.5 Mbps, 720p ≈ 2.5–4 Mbps.
- 2 Mbps/1 Mbps → ~15 concurrent streamers; idle devices up to ~30–50.

Decisions made with the owner:
- Q1: rate → **2 Mbps down / 1 Mbps up** ("480p comfy, ~15 users").
- Q2: vouchers → **time only** (1 h), no data cap.
- Robustness: **1** (conn-limit), **2** (verify Simultaneous-Use), **4** (burst),
  **5** (ad-blocking), **6** (HTTPS) → later **deferred 6**, and **dropped 3**
  (voucher auto-expiry: irrelevant once the time cap blocks re-login).

Implementation:
- Profile `1 Hour Uncapped` (id 49) → rate `Mikrotik-Rate-Limit := 2M/1M 4M/2M
  2M/1M 5/5` (burst). (Simultaneous-Use=1 + 3600 s hard cap already present.)
- New profile `Permanent` (id 51) via API → unlimited time, Simultaneous-Use=1,
  then WISPr attrs replaced with `Mikrotik-Rate-Limit` burst string.
- Router: conn-limit firewall rule (rule 23) `connection-limit=300,32`; DNS →
  AdGuard `94.140.14.14,94.140.15.15`.
- Seed data: voucher `easyactor`, permanent user `owner@dev`.

Verification (all live):
- `easyactor` login → queue `max-limit=2M/1M burst-limit=4M/2M burst-time=5s/5s`,
  `session-time-left` counting from 1 h.
- 2nd auth → `Access-Reject "Simultaneous connections limited to 1"` (C3).
- `owner@dev` → no `session-time-left`, same burst queue (C4).
- 350-conn flood → 299 opened / 51 dropped at the cap (C5). *(Note: the laptop's
  ethernet profile has `never-default`, so its internet went out WiFi and the
  first flood bypassed the router — re-ran with a temporary route
  `sudo ip route add 165.232.33.196/32 via 192.168.88.1 dev enp59s0`.)*
- AdGuard: `doubleclick.net` → `0.0.0.0`, `google.com` resolves (C6).
- Cleanup: test voucher deleted; `owner@dev` kept (owner account).

## PART 6 — "Internet is really slow" debugging (final)

Symptom: owner plugged a *separate* laptop into the cable; 1 device on the
network and it was "really slow".

Findings, in order:
1. Client `shadowylaugh` (voucher) on `192.168.88.252`, queue `max-limit=2M/1M`,
   **34,881 dropped download packets** → it was slamming into the 2 M cap.
2. Router `wlan1` RX ≈ 1.28 Mbps live; RouterOS `/tool fetch` gave ~0.6–0.85 Mbps.
   First hypothesis: 2.4 GHz WAN uplink is the bottleneck.
3. RF looked perfect (SNR 83 dB, CCQ 95 %, 144 Mbps phy) → "congestion" theory.
4. Cross-check from the mgmt laptop's WiFi (Cudy → Starlink, no router): **84 Mbps**.
   → Starlink is fine.
5. Owner connected the laptop to the **same 2.4 GHz Cudy** (Cudy-Outdoor, ch 11):
   **30 Mbps**. → the 2.4 GHz band/AP is fine too.
6. **Conclusion:** the "~1 Mbps WAN" reading was an artifact of RouterOS's weak
   single-stream `fetch` (small TCP window over the satellite RTT ≈ 50 ms →
   ~8 KB window ⇒ ~1.3 Mbps). The real link is ~30 Mbps. The actual cause of the
   slowness was the **2 Mbps profile cap**.
7. **Fix:** raised both profiles to `10M/5M 15M/8M 10M/5M 5/5`. Owner confirmed
   "yup it's good now".

Key lesson (for future agents): **never measure throughput with RouterOS
`/tool fetch` or `/tool speed-test`/`bandwidth-test` from the router** — both
underreport dramatically on high-latency (satellite) links. Measure from a real
client (`curl` on a device behind the router), or watch `/interface
monitor-traffic` during a real client download. Also, a dynamic simple queue
cannot be edited in place (`/queue simple set` on a dynamic queue fails) — the
client must re-login to pick up a new profile rate.

## PART 7 — Current final state (handoff)

- Profiles: `1 Hour Uncapped` (49) and `Permanent` (51), both
  `10M/5M 15M/8M 10M/5M 5/5`, Simultaneous-Use=1. Voucher time cap = 3600 s hard.
- Permanent user `owner@dev` (password redacted).
- Vouchers: none (owner deleted all; ERP will batch-generate).
- Router hardening: conn-limit 300/IP (rule 23), AdGuard DNS.
- All config is live and verified. Repo files are untracked (`?? README.md ??
  droplet/ ?? mikrotik/`) — not yet committed/pushed.

## PART 8 — Open items / future work

- Commit + (if desired) push the repo — but first decide on secrets (see
  README security note).
- Optional robustness still open: **HTTPS login page** (deferred), **burst**
  already applied, **voucher auto-expiry** (dropped as unnecessary).
- Possible future improvement: wire the Cudy → router with ethernet to sidestep
  the 2.4 GHz hop entirely (currently not needed — 30 Mbps is fine).
- ERP integration for voucher batch generation (the API patterns in PART 2 are
  what the ERP should call).

## PART 9 — Embedded voucher purchase (2026-09-13, feature branch)

Feature branch `feat/hotspot-embed-voucher-purchase`.

- **Buy Voucher tab → full-page CTA.** `login.html` links out (not iframes) to
  `https://njeremoto.jh.erpnext.com/voucher-checkout/?embed=1`, carrying the
  router's `linklogin`/`linkorig` (URL-escaped). **Decision 2026-09-13:**
  Frappe Cloud's edge sends `X-Frame-Options: SAMEORIGIN` site-wide → iframing
  is not possible (a support ticket could exempt the route; `login.html` keeps
  a dormant postMessage receiver for that case).
- **`#rd-voucher=` fragment auto-login via PAP.** On payment the portal
  redirects back to the router login URL with the code in the hash; the page
  auto-submits it as PAP (username=password=code) — no typing. sessionStorage
  rescue banner retries ≤2, then shows the code for manual entry.
- **Portal side (frappe app):** embed mode + validated `linklogin`/`linkorig`,
  rate limits, and a fulfilment retry scheduler.
- **Walled garden + DoT/DoH blocks (deployed 2026-09-15):** Phase 4
  `04-walled-garden.rsc` — pre-auth walled-garden ip for
  `njeremoto.jh.erpnext.com`, drops DoT/DoH (tcp/udp 853) and known public
  resolvers (1.1.1.1/1.0.0.1, 8.8.8.8/8.8.4.4, 9.9.9.9/149.112.112.112) so
  clients must use the router's DNS. Requires `login-by` to include
  `http-pap` (it does).

Status: **deployed to router 2026-09-15** (see PART 10); device QA in
progress (spec: radius_desk
`docs/superpowers/specs/2026-09-12-hotspot-embed-voucher-purchase-design.md`).

## PART 10 — Buy Voucher rollout to live router (2026-09-15)

- Pre-flight: ROS 7.22.2, `hsprof1` as-built (`login-by=cookie,http-chap,http-pap`).
  Config backup `pre-buyvoucher.{rsc,backup}` on router + downloaded to
  `~/hotspot-backup-20260915/` together with the old `login.html`
  (byte-identical to repo `276efb9`).
- `login.html` (Buy Voucher CTA + fragment receiver) uploaded; round-trip
  byte-verified; rollback drill executed (old file restored + verified, new
  file re-deployed).
- Walled garden + DoT/DoH drops applied over SSH (not import). Two RouterOS
  gotchas found and fixed in the repo script (`8f6f734`, `8be1af1`):
  - menu is `/ip hotspot walled-garden ip` (space, not hyphenated)
  - action is `accept` (`allow` is hostname-menu only; the import parser
    rejects `action=allow` here — that was the import syntax error)
- Portal-side production checks passed: pinned `Hotspot Login URL`
  (http://192.168.88.1/login) accepts the real router URL, drops other
  private IPs (`10.66.66.6` → null) and public hosts (evil.com → null);
  portal answers 200 in ~0.65s.
- NOTE: bypassed mgmt clients get WebFig on router port 80, NOT the hotspot
  login page — the login page can only be verified from an unauthenticated
  hotspot client.
- Finding: the break-glass hotspot user `admin` was present on the live
  router but with an **empty password** (export showed no `password=`) and
  had been authenticated ~39s prior — an open login. Set a strong password
  (held out-of-band; NOT committed to this public repo). Verify via the
  Username/Password tab if RADIUS ever breaks.
- Removed the droplet keep-alive cron from docs (unverified hibernation
  premise; dedicated FC benches don't auto-sleep).

Status: router-side rollout complete; device QA checklist pending.

## PART 11 — WAN switched to ether1 (2026-11-29)

- Owner cabled ether1 to the Cudy. ether1 was already in the WAN list and not
  bridged, so firewall/NAT needed nothing.
- Added DHCP client on ether1 (bound `192.168.1.227/24`, gw `192.168.1.1`) and
  disabled wlan1's client: both lease from the same Cudy subnet, so keeping
  both would fight over the connected route.
- Verified: ping 8.8.8.8 ~30ms, WireGuard tunnel to 10.10.10.1 up, RADIUS
  replying. Throughput from a bypassed LAN laptop: ~17-46 Mbps (Starlink varies)
  with router CPU at 94% — the hAP lite CPU is now the bottleneck.
- Disabled the wlan1 radio (`/interface wireless disable wlan1`): customers
  join via a separate AP on ether2, so the radio only wasted power/CPU. Done
  over the droplet hop (`root@droplet` -> `admin@10.10.10.2`); internet and
  tunnel re-verified afterwards.
- Rollback: enable wlan1, disable the ether1 client, enable the wlan1 client.

## PART 12 — Fair use: torrent/P2P block (2026-11-29)

- Trigger: Starlink copyright notice for a customer torrenting.
- `mikrotik/06-fair-use.rsc`, applied live via the droplet hop with `/import`:
  - `fair-use` chain jumped from forward for NEW customer->WAN connections.
    Allows TCP 80/443, email (465/587/993/995), WhatsApp/push
    (5222/5223/5228/2197), Zoom TCP 8801-8802, call UDP ranges
    (3478-3497, 19302-19309, 8801-8810, FaceTime), NTP, IPsec 500/4500, ICMP;
    drops the rest. QUIC (UDP 443) stays blocked from phase 4.
  - Exempt by MAC: mgmt laptop ethernet `B0:7B:...`, mgmt laptop wifi
    `3E:37:...` (randomized MAC, logs in with a voucher), osmond-work.
  - Per-device connection cap 300 -> 150.
  - DNS -> AdGuard Family `94.140.14.15,94.140.15.16`.
- Verified from the laptop with its exemption disabled for 45s (router re-enabled
  it itself): TCP 443/80/5222 open; 6881 (BitTorrent), 51413 (Transmission)
  and 22 blocked; https://www.google.com 200; pornhub.com -> 94.140.14.35
  (AdGuard block), wikipedia resolves normally.
- Fair-use notice added under the Buy button on the RADIUSDesk login page
  (`droplet/login-bootstrap5/njeremoto.js`, deployed to
  `/var/www/rdcore/login/bootstrap5/js/`; backup `/root/njeremoto.js.bak-20261129`).
  RADIUSDesk's own T&C option was not used: the bootstrap5 theme never wires
  `t_c_url` into the link and only enforces the checkbox on click-to-connect.
- Rollback: see the end of `06-fair-use.rsc`.

## PART 13 — `5 GB 5 Days` profile (2026-11-30)

- Owner asked for a data bundle: 5 GB, 5 days, generous speed. Chosen: valid
  5 days from first login, 5 GiB hard cap, 20M/10M (burst 30M/15M), one device.
  Not sold in ERPNext yet (no Voucher Plan / Item) — RADIUSDesk only.
- Profile id 56, component `SimpleAdd_56`; attributes in README section 4.
- Verified with radclient from the droplet against a throwaway voucher
  `zz-5gb-test` (NAS-Identifier njeremoto-cafe-01):
  - fresh: Accept, `Mikrotik-Total-Limit` 1 GiB + 1 gigaword (= 5 GiB),
    `Session-Timeout 432000`, rate 20M/10M.
  - first login 4 days ago + 4.5 GiB used: Accept, ~512 MiB left,
    `Session-Timeout 86400`.
  - 5 GiB used: Reject "you have used all your data allowance".
  - first login 6 days ago: Reject "The time for voucher ... is depleted".
  - test rows removed afterwards.

## PART 14 — Welcome back: re-offer a phone's voucher (2026-11-30)

- Problem: phones auto-login after a guest-portal purchase and the
  captive-portal window closes before the customer sees the code.
- **Customers see the custom droplet page `login/njeremoto/index.html`**
  (RADIUSDesk detail 21 `theme='Custom'`), not the stock bootstrap5 page.
  bootstrap5 + `js/njeremoto.js` only runs if detail 21 is rolled back to
  `Default`. The PART 12 fair-use notice had gone into bootstrap5 only, so
  customers never saw it; it is now on the custom pages too.
- `droplet/login-njeremoto/index.html` (deployed 2026-11-30; backup of the
  previous index/usage in `/root/login-njeremoto.bak-20261130/`):
  - fair-use notice under the Buy button;
  - the Buy link carries `mac=` (the router passes the device MAC to the page);
  - on load, unless a purchase is arriving (`#rd-voucher=`), and only on
    `radius.giftmugweni.com` (the one CORS-allowed origin), it calls ERPNext
    `get_welcome_back_voucher?mac=` and shows "Welcome back! Your <plan>
    voucher is <code>" with a Connect button that goes through the
    page's server-side `submitVoucher` (api-login.php).
- `usage.html`: fair-use notice and `mac=` on its Buy link. No welcome back:
  it's usually reached by typing the status host, without router context.
- radius_desk PR #10 (merged, deployed 2026-11-30): `client_mac` on Voucher
  Sale, the guest lookup (Completed Web sales from that MAC in the last 5 days,
  an age limit removed by radius_desk PR #14 in PART 15,
  skipping vouchers RadiusDesk reports depleted/expired/100% used), CORS for the
  portal origin only, plus a fix to the RadiusDesk voucher lookup
  (needs `cloud_id` + JSON `filter`, rows under `items`).
- Live checks 2026-11-30: lookup 200 `{"found": false}` for an unknown MAC,
  ACAO only for radius.giftmugweni.com, POST refused (403). The custom page in a
  390x844 window: fair-use notice shown, Buy link carries mac, lookup 200, no box,
  `miss` tracked.
- End-to-end live test 2026-11-30 (owner's EcoCash, $0.50 3 Hour plan):
  checkout opened with `?embed=1&mac=02:00:00:00:00:01` -> paid -> voucher
  created (RadiusDesk voucher id 81, extra_value `RD-VS-20261130-00060`). The
  lookup returned it (also when queried as `02-00-...`); the live login page
  opened as that MAC showed "Welcome back! Your 3 Hour voucher is <code>",
  pre-filled the code and tracked `shown`. Connect was not pressed (that needs
  the cafe network); the voucher stays `new` and usable.
- No one technical is on site this week, so real-phone proof comes from a
  TEMPORARY tracker in index.html: the page requests
  `img/rd-wb.gif?e=miss|fail|error|shown|connect&mac=` and nginx logs it with
  the browser. `droplet/welcome-back-report.py` counts events by Android/iPhone
  and checks each Connect tap against a RADIUS session from the same MAC
  within 120 s. Run:
  `ssh root@droplet 'python3 -' < droplet/welcome-back-report.py`.
  Remove the tracker, `img/rd-wb.gif` and the script once proven.

## PART 15 — Time caps counted only the last hour; welcome back while a voucher lasts (2026-12-01)

- Found while checking a 24 Hour voucher: it had 15h 28m used, but the router
  gave its next session `session-time-left=23:35:39`, a full day.
- **Root cause.** The PART 2 fix pointed `Rd-Used-Time` (FreeRADIUS) and
  `UsageTask.php` (RadiusDesk's `perc_time_used`) at finished sessions in
  `radacct`. RadiusDesk 8.095 splits accounting:
  - the `manage_user_stats_after_update` trigger copies a session to
    `radacct_history` when it stops;
  - the MySQL event `cleanup_radacct` deletes finished sessions from `radacct`
    every hour.

  So time used was forgotten an hour after each session ended.
  - **Hour plans could be stretched indefinitely by reconnecting.** A single
    long session was still cut off at its limit.
  - **The usage percentages were wrong:** 15.8h used showed as 0%.
  - **The 5 GB plan was unaffected.** Its data cap is counted from `user_stats`
    and its expiry from `radacct_history`.
- **Fix, live 2026-12-01 ~12:00 UTC.**
  - In `policy.d/radiusdesk`, `sed` repointed the 6 `Rd-Used-Time` lines to
    `FROM radacct_history`.
  - The same change went into the 5 time-sum queries in `UsageTask.php`.
  - `freeradius -CX` passed, then `systemctl restart freeradius`.
  - Backups are at `/root/freeradius-backups/*.20261201-120016`.
- **Online sessions were left running.** Router sessions don't depend on
  FreeRADIUS once they're approved.
  - One phone dropped by keepalive timeout at the moment of the restart, and its
    Accounting-Stop was lost. With the owner's approval, its radacct row was
    closed by hand at the router's logout time (Lost-Carrier). The trigger
    copied it to history.
- **Recalculated every used voucher.** Each one was queued in `new_accountings`
  (latest MAC from history), then `bin/cake accounting` was run as www-data.
  - Percentages now match real usage (for example 58199 s → 67%).
  - Backup: `/root/rd-vouchers-bak-20261201.sql`.
- **radius_desk PR #14.** Welcome back no longer has a 5-day limit.
  - It checks the device's 10 newest web sales and offers the first that
    RadiusDesk reports as not depleted, expired, 100% used or deleted.
  - It depends on the percentage fix above.
- **To verify.** On the next reconnect of a used Hour voucher, the router's
  `session-time-left` should equal the cap minus its history total.


## PART 16 — `5 GB 5 Days` now valid 7 days (2026-12-06)

- Owner asked for the 5 GB plan to last 7 days instead of 5.
- `radgroupcheck` id 173 (`SimpleAdd_56`, `Rd-Voucher`): `05-00-00-00` -> `07-00-00-00`.
  Backup of the group's rows: `/root/rd-simpleadd56-bak-20261206.sql` on the droplet.
  Rollback: `UPDATE radgroupcheck SET value='05-00-00-00' WHERE id=173;`
- No vouchers existed on profile 56 at the time, so no customer was affected.
- Verified by re-reading the row. Not re-tested with radclient (the expiry check
  reads the group attribute, so the PART 13 logic is unchanged).
- Profile name is still `5 GB 5 Days`; rename pending the owner's decision.

## PART 17 — Work laptop skips the hotspot login (2026-12-06)

- `mugweni-inspiron3542`, Wi-Fi `wlp6s0` MAC `AC:D1:B8:DB:1F:DF` (192.168.88.212).
- `/ip hotspot ip-binding add mac-address=AC:D1:B8:DB:1F:DF type=bypassed server=all
  comment="mugweni-inspiron3542 work laptop"` (binding #2, after ngift-pc and osmond-work).
- Verified: hotspot host now flagged `P` (bypassed); router pings the laptop.
- Only the Wi-Fi MAC is bypassed. Its ethernet `enp7s0` (`20:47:47:25:7F:BD`) is not.
- Rollback: `/ip hotspot ip-binding remove [find mac-address=AC:D1:B8:DB:1F:DF]`.

## PART 18 — Clear messages for expired / unknown vouchers (2026-12-06)

- Customers saw "Invalid voucher or username/password." for every reject. The
  router's API trap already carries the RADIUS Reply-Message; the nginx error
  log showed customers mostly hit `Maximum usage exceeded` (time used up) and
  `User <code> not registered` (typo / unknown code).
- `api-login.php` `rejectMessage()` maps the trap to:
  time used up / 5-day(7-day) expiry -> "This voucher has expired ... buy a new voucher";
  data allowance -> "used all its data"; already logged in / "Simultaneous connections limited to 1" (the text actually sent) -> "in use on another
  device"; disabled/suspended/terminated -> "ask a staff member";
  not registered -> "could not find that voucher code or username".
  Anything else keeps the old generic text. `usage.html` uses the same endpoint.
- Deployed 2026-12-06 (php -l clean; endpoint answers). Backup of the previous
  file: `/root/api-login.php.bak-20261206`. Rollback: copy it back.
- Not yet seen with a real expired voucher on the cafe network.

## PART 19 — Three more data bundles (2026-12-10)

- Owner asked for 2 GB / 30 days, 20 GB / 20 days, 50 GB / 30 days. They will
  set up the ERPNext Voucher Plans / Items themselves.
- Created by direct SQL copying profile 56 (`profiles`, `profile_components`,
  `radusergroup`, `radgroupcheck`, `radgroupreply`), one transaction:
  - `2 GB 30 Days`  -> profile 57, `SimpleAdd_57`, 2147483648 B, `Rd-Voucher 30-00-00-00`
  - `20 GB 20 Days` -> profile 58, `SimpleAdd_58`, 21474836480 B, `Rd-Voucher 20-00-00-00`
  - `50 GB 30 Days` -> profile 59, `SimpleAdd_59`, 53687091200 B, `Rd-Voucher 30-00-00-00`
  - All: hard data cap, never resets, one device, 20M/10M (burst 30M/15M).
- Backup before the change: `/root/rd-profiles-bak-20261210.sql`.
- Not yet tested with radclient (unlike PART 13). The first real voucher on
  each profile is the first live test.

## PART 20 — Connection funnel (2026-12-11)

- Owner wanted to know how many devices join the WiFi without buying, and
  whether they reach the payment page. Some phones never auto-open the portal.
- Router log check before building: about 20 phones joined on 2026-12-11 and
  none started a RADIUS session that day.
- Droplet: `/etc/rsyslog.d/30-njeremoto-router.conf` (UDP 514 ->
  `/var/log/njeremoto-router.log`), `/etc/logrotate.d/njeremoto-router`
  (26 weeks), `ufw allow from 10.10.10.2 to any port 514 proto udp`.
  nginx logs now kept 180 days (was 14); backup `/root/logrotate-nginx.bak-20261211`.
- Login page: tracker events `open`, `buy`, `paid` deployed; backup
  `/root/njeremoto-index.html.bak-20261211`.
- Router: `/system logging action` `droplet` + rule `topics=dhcp,!debug`
  (`mikrotik/07-join-logging.rsc`). Path verified with a temporary `script`
  rule (removed); test line is the first line of the log.
- Report: `droplet/funnel-report.py` (see `droplet/README.md` section 7).
- Rollback: router per the `.rsc`; delete the two droplet files, restart
  rsyslog, `ufw delete allow from 10.10.10.2 to any port 514 proto udp`; copy
  the index.html backup back.
- Owner's web page (same day): `https://radius.giftmugweni.com/funnel/`, basic
  auth user `njeremoto` (password given to the owner, not stored here).
  `/opt/njeremoto/funnel-report.py --html` from `/etc/cron.d/njeremoto-funnel`
  every 15 min; nginx snippet `/etc/nginx/snippets/njeremoto-funnel.conf`
  included in the radius.giftmugweni.com 443 block (backup
  `/root/nginx-default.bak-20261211`). Errors: `/var/log/njeremoto-funnel.log`.
- "Saw the login page" now counts the `index.html?...&mac=` request itself, not
  the page's `open` event (removed): an Infinix phone's sign-in window fetched
  the page at 16:18 and closed before any script or image loaded. This also
  gives that step the 14 days of nginx history from before the funnel.

## PART 21 — Buy button experiment (2026-12-11)

- Owner's experiment: the Buy button on `index.html` and `usage.html` reads
  "Buy Voucher with EcoCash" (was "Buy a WiFi Voucher") from 17:04 UTC
  (19:04 cafe time). Measure on the funnel page: Tapped Buy / Saw the login page.
- Buy taps were only tracked from 16:09 UTC the same day, so the old text has
  under an hour of baseline.
- Backup of the previous usage.html: `/root/njeremoto-usage.html.bak-20261211`.
  Rollback: put the old text back in both files and redeploy.

## PART 22 — Why joined phones never see the login page (2026-12-12)

- Funnel showed most joined phones never load the login page. Findings:
  - Many phones change MAC on every reconnect (ZTE-Blade-A36 x4, CTR-L91 x3),
    inflating the count. Funnel now counts same-name MACs as one phone.
  - Huawei/Honor phones almost never reach the droplet (26 redirect POSTs in
    14 days vs 314 for other Android) though they were ~40% of joins. Not the
    walled garden; not DNS: the router's upstream is AdGuard Family
    (94.140.14.15/15.16) and every captive-check domain (hicloud, dbankcloud,
    hihonorcloud, gstatic, apple, msft) resolves normally there.
  - Overnight joins (23:09, 02:35, 04:22 cafe) are saved-network auto-joins.
- RADIUS monitor (router up ~20 h): 9 requests, 1 accept, 2 rejects, 6
  timeouts. Both portal logins in that time got answers (unknown user, used-up
  voucher); the timeouts were not customer logins, most likely right after the
  2026-12-11 ~12:00 UTC reboot before the tunnel was up. No sales since Dec 10.
- One-hour DNS query logging (router rule `topics=dns`, removed by a one-shot
  scheduler at 10:56 cafe time; verified gone). No Huawei joined in the window.
  Redmi-A2 x2: connectivitycheck.gstatic.com, then radius.giftmugweni.com 13 s
  later (portal opened). Galaxy-A71-5G: connectivitycheck.gstatic.com at
  08:01:22, then only app traffic (WhatsApp, TikTok, Facebook), never the
  portal: the phone saw the captive portal but the sign-in was never opened.
- Next: test with a Huawei phone in the cafe; signage telling customers to tap
  "Sign in to network" or open status-radius.giftmugweni.com.

## PART 23 — Typed status address works without the router IP (2026-12-12)

- Owner: typing status-radius.giftmugweni.com "sometimes doesn't work", has to
  type 192.168.88.1. Cause: usage.html only knew the device from `?ip=` or a
  remembered IP (localStorage), and login needs the MAC, which only the router
  supplies. Typed/QR visits on a new phone could never log in ("Invalid
  voucher..."), and a remembered IP could show another customer's session
  after DHCP reuse.
- Fix: usage.html with no ip (or no session and no mac) goes once to
  `http://192.168.88.1/status` (60 s loop guard), remembered IP removed.
  Router `hotspot/status.html` replaced by `mikrotik/hotspot-redirect/status.html`:
  a logged-in phone is sent back with `ip`, `mac`, `link_logout`; a phone that
  is not logged in gets redirect.html -> login -> login.html stub (RouterOS
  manual: fstatus.html absent).
- Backups: `/root/router-status.html.bak-20261212` (router's previous
  status.html, on the droplet), `/root/njeremoto-usage.html.bak-20261212`.
- Not yet tested on a phone in the cafe (logged in and logged out).
