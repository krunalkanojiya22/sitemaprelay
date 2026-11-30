#!/bin/sh
# Outbound rules for the network namespace the worker shares. They back up the
# crawler's own checks: even a bug there cannot reach private addresses.
#   allowed: loopback (including Docker's DNS), PostgreSQL on attached networks,
#            and HTTPS to public addresses.
set -eu
rm -f /tmp/firewall-ready

iptables -P OUTPUT DROP
iptables -F OUTPUT
iptables -A OUTPUT -o lo -j ACCEPT
iptables -A OUTPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
for subnet in $(ip -4 route show scope link | awk '{print $1}'); do
  iptables -A OUTPUT -p tcp -d "$subnet" --dport 5432 -j ACCEPT
done
for range in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 \
  192.0.0.0/24 192.0.2.0/24 192.88.99.0/24 192.168.0.0/16 198.18.0.0/15 198.51.100.0/24 \
  203.0.113.0/24 224.0.0.0/4 240.0.0.0/4; do
  iptables -A OUTPUT -d "$range" -j REJECT
done
iptables -A OUTPUT -p tcp --dport 443 -j ACCEPT
iptables -A OUTPUT -j REJECT

# The crawler has no IPv6 route; refuse it outright if the kernel offers IPv6.
if [ -s /proc/net/if_inet6 ]; then
  ip6tables -P OUTPUT DROP
  ip6tables -F OUTPUT
  ip6tables -A OUTPUT -o lo -j ACCEPT
  ip6tables -A OUTPUT -j REJECT
fi

touch /tmp/firewall-ready
echo "worker firewall active"
trap 'exit 0' TERM INT
while :; do sleep 3600 & wait $!; done
