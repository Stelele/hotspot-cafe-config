# Phase 7 - Send DHCP join events to the droplet (connection funnel)
# Goal: record every device that joins the WiFi, including phones that never
# open the captive portal. The router forgets a device once it leaves, so its
# DHCP "assigned" log lines go to rsyslog on the droplet over WireGuard, where
# droplet/funnel-report.py reads them.
#
# Log line shape (RouterOS manual, Log page):
#   dhcp,info defconf assigned 192.168.88.37 for B0:E4:5C:27:EF:F2 Samsung
#
# PREREQS (droplet, do these FIRST - see droplet/README.md "Connection funnel"):
#   rsyslog listening on UDP 514 (droplet/funnel/30-njeremoto-router.conf)
#   ufw allow from 10.10.10.2 to any port 514 proto udp
#
# Run over SSH (NOT /import - the parser is stricter).

/system logging action
add name=droplet target=remote remote=10.10.10.1 remote-port=514 \
    src-address=10.10.10.2 remote-log-format=syslog

/system logging
add topics=dhcp,!debug action=droplet

# --- verify ---
# :put [/system logging print]
# Join a phone to the WiFi, then on the droplet:
#   tail /var/log/njeremoto-router.log   -> a line containing "assigned ... for <MAC>"
#
# ROLLBACK:
#   /system logging remove [find action=droplet]
#   /system logging action remove [find name=droplet]
