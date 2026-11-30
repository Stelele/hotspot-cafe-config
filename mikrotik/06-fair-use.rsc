# Phase 6 - Fair use: stop torrents / P2P and other Starlink AUP violations
# Why: 2026-11-29 the Starlink account received a copyright notice because a
# hotspot customer was torrenting. Starlink can suspend accounts that keep
# getting these, so customer traffic is limited to what normal phones and
# laptops actually use.
#
# Layers (cheap on the 650 MHz single-core hAP lite -- no Layer-7, no p2p matcher):
#  1. Port allowlist: NEW customer connections to the internet are only allowed
#     on web/email/messaging/call/VPN ports. Torrent clients use random high
#     ports, so peers, DHT and most trackers fail. Already-established traffic
#     is accepted earlier by the defconf rule, so this costs one jump per
#     new connection.
#  2. Tighter per-device connection cap (300 -> 150): a torrent client opens
#     hundreds of sockets; a phone uses 20-60.
#  3. Filtering DNS: AdGuard Family (ads + trackers as before, plus adult and
#     malware sites). Customers are already forced onto router DNS by the
#     hotspot port-53 redirect + the 853/public-resolver blocks in phase 4.
#     NOTE: no free resolver has a "P2P / piracy" category; layer 1 is what
#     actually stops torrents.
#  4. (Not on the router) the fair-use notice on the RADIUSDesk login page:
#     droplet/login-njeremoto/index.html + usage.html (the live custom pages;
#     also in droplet/login-bootstrap5/njeremoto.js for the fallback theme).
#
# Staff devices are exempt by MAC (SSH to the droplet, git over port 22, VPNs).
# Add a device: copy one of the `return src-mac-address=` lines.
#
# Applied live 2026-11-29 over SSH via the droplet hop. All rules carry a
# comment starting with "fair-use" so rollback is one line.
#
# Rule order: the jump is appended to the END of the forward chain, after
# accept-established/related, drop-invalid, per-device conn limit, the QUIC
# drop and the DNS-bypass drops. Hotspot dynamic rules (hs-unauth) run before
# all of it, so pre-login traffic is still handled by the hotspot first.

# ---- 1. port allowlist ------------------------------------------------------
/ip firewall filter
add chain=forward action=jump jump-target=fair-use src-address=192.168.88.0/24 \
    out-interface-list=WAN connection-state=new comment="fair-use: customer port allowlist"

add chain=fair-use action=return src-mac-address=B0:7B:25:65:98:51 comment="fair-use: exempt mgmt laptop ngift-pc (ethernet)"
add chain=fair-use action=return src-mac-address=3E:37:08:80:94:3C comment="fair-use: exempt mgmt laptop ngift-pc (wifi)"
add chain=fair-use action=return src-mac-address=96:0C:13:F0:35:56 comment="fair-use: exempt osmond-work"

add chain=fair-use action=accept protocol=tcp dst-port=80,443 comment="fair-use: web"
add chain=fair-use action=accept protocol=tcp dst-port=465,587,993,995 comment="fair-use: email"
add chain=fair-use action=accept protocol=tcp dst-port=5222,5223,5228,2197 \
    comment="fair-use: WhatsApp / Telegram / Google and Apple push"
add chain=fair-use action=accept protocol=tcp dst-port=8801-8802 comment="fair-use: Zoom"
add chain=fair-use action=accept protocol=udp \
    dst-port=3478-3497,19302-19309,8801-8810,16384-16387,16393-16402 \
    comment="fair-use: voice/video calls (WhatsApp, Meet, Zoom, Teams, FaceTime)"
add chain=fair-use action=accept protocol=udp dst-port=123 comment="fair-use: NTP"
add chain=fair-use action=accept protocol=udp dst-port=500,4500 comment="fair-use: work VPN (IPsec)"
add chain=fair-use action=accept protocol=icmp comment="fair-use: ping"
add chain=fair-use action=drop log=no comment="fair-use: drop everything else (torrents, P2P)"

# ---- 2. tighter per-device connection cap -------------------------------------
/ip firewall filter set [find comment="per-device conn limit"] connection-limit=150,32

# ---- 3. filtering DNS ---------------------------------------------------------
# AdGuard Family = AdGuard default (ads/trackers) + adult content + safe search.
/ip dns set servers=94.140.14.15,94.140.15.16
/ip dns cache flush

# ---- verify -------------------------------------------------------------------
# /ip firewall filter print stats where chain=fair-use
#   -> "web" and "drop everything else" counters climb; drop stays small for
#      normal browsing, jumps when someone starts a torrent client.
# From a customer device (not an exempt MAC):
#   https sites load; WhatsApp message + call works;
#   nc -vz -w5 portquiz.net 6881   -> times out (blocked)
#   nc -vz -w5 portquiz.net 443    -> succeeds
#   nslookup pornhub.com 192.168.88.1 -> 94.140.14.35 (AdGuard block page)

# ---- rollback -----------------------------------------------------------------
# /ip firewall filter remove [find comment~"^fair-use"]
# /ip firewall filter set [find comment="per-device conn limit"] connection-limit=300,32
# /ip dns set servers=94.140.14.14,94.140.15.15
