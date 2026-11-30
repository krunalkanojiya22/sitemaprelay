FROM alpine:3.22
RUN apk add --no-cache iptables ip6tables iproute2
COPY firewall.sh /usr/local/bin/firewall.sh
ENTRYPOINT ["/bin/sh", "/usr/local/bin/firewall.sh"]
