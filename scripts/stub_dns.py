"""A tiny DNS server for local release testing: python3 scripts/stub_dns.py RECORDS.json

Answers TXT queries from a JSON file {"name": "value"} (read on every query) and NXDOMAIN
for everything else. It lets the stack run its real ownership-proof code without any
change to real DNS. Local proof only; never expose it.
"""

import json
import socket
import struct
import sys


def question_end(packet: bytes) -> int:
    i = 12
    while packet[i]:
        i += 1 + packet[i]
    return i + 5  # root byte, type, class


def qname(packet: bytes) -> str:
    labels, i = [], 12
    while packet[i]:
        labels.append(packet[i + 1 : i + 1 + packet[i]].decode("ascii", "replace"))
        i += 1 + packet[i]
    return ".".join(labels).lower()


def reply(packet: bytes, records: dict[str, str]) -> bytes:
    end = question_end(packet)
    qtype = struct.unpack("!H", packet[end - 4 : end - 2])[0]
    value = records.get(qname(packet)) if qtype == 16 else None
    flags = 0x8180 if value is not None else 0x8183
    header = packet[:2] + struct.pack("!HHHHH", flags, 1, 1 if value is not None else 0, 0, 0)
    out = header + packet[12:end]
    if value is not None:
        text = value.encode()[:255]
        out += b"\xc0\x0c" + struct.pack("!HHIH", 16, 1, 30, len(text) + 1) + bytes([len(text)]) + text
    return out


def main(path: str) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", 53))
    print("stub dns listening on :53", flush=True)
    while True:
        packet, peer = sock.recvfrom(1024)
        try:
            with open(path) as handle:
                records = {k.lower(): v for k, v in json.load(handle).items()}
            sock.sendto(reply(packet, records), peer)
        except Exception as exc:  # keep serving whatever arrives
            print("ignored bad packet:", type(exc).__name__, flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
