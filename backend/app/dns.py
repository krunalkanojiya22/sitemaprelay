from collections.abc import Callable

import dns.exception
import dns.resolver

TxtLookup = Callable[[str], list[str]]


class DnsUnavailable(Exception):
    pass


def txt_lookup(nameservers: list[str]) -> TxtLookup:
    def lookup(name: str) -> list[str]:
        try:
            resolver = dns.resolver.Resolver(configure=not nameservers)
            if nameservers:
                resolver.nameservers = nameservers
            answer = resolver.resolve(name, "TXT", lifetime=5, search=False)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except (dns.exception.DNSException, OSError) as exc:
            raise DnsUnavailable(type(exc).__name__) from exc
        return [b"".join(record.strings).decode("utf-8", "replace") for record in answer]

    return lookup
