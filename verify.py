"""Run a fixed set of policy checks from the intended lab networks."""
import argparse
import errno
from ipaddress import IPv4Address
import json
import socket
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

HTTP = build_opener(ProxyHandler({}))
EXPECTED_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


def health(url, role, headers=None):
    with HTTP.open(url, timeout=4) as response:
        body = json.load(response)
        if response.status != 200 or body != {"status": "ok", "role": role}:
            raise ValueError(f"unexpected health response: HTTP {response.status}, {body!r}")
        for name, expected in (headers or {}).items():
            actual = response.headers.get(name)
            if actual != expected:
                raise ValueError(f"{name}: expected {expected!r}, got {actual!r}")
        return f"HTTP 200, role={role}" + (", headers present" if headers else "")


def blocked_route():
    try:
        with HTTP.open("http://gateway:8080/ops/health", timeout=4) as response:
            raise ValueError(f"expected HTTP 404, got HTTP {response.status}")
    except HTTPError as error:
        code = error.code
        error.close()
        if code != 404:
            raise ValueError(f"expected HTTP 404, got HTTP {code}") from error
        return "HTTP 404"


def hidden_dns(host, visible_host):
    # A working local lookup distinguishes a missing cross-network name from a
    # broken resolver. Docker may return SERVFAIL for names it cannot forward.
    socket.getaddrinfo(visible_host, None, type=socket.SOCK_STREAM)
    try:
        socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        missing_name = {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)}
        if error.errno in missing_name:
            return "name does not resolve"
        if error.errno == socket.EAI_AGAIN:
            socket.getaddrinfo(visible_host, None, type=socket.SOCK_STREAM)
            return f"name unresolved; local DNS control ({visible_host}) resolved"
        raise
    raise ValueError(f"{host!r} unexpectedly resolves on this network")


def blocked_tcp(ops_ip):
    address = IPv4Address(ops_ip)
    if not address.is_private or address.is_loopback or address.is_link_local:
        raise ValueError("expected the private IPv4 address of the operations container")
    try:
        with socket.create_connection((str(address), 8000), timeout=2):
            raise ValueError("operations accepted a direct TCP connection from edge")
    except TimeoutError:
        return "TCP connection timed out"
    except OSError as error:
        if error.errno in {errno.ECONNREFUSED, errno.EHOSTUNREACH, errno.ENETUNREACH}:
            return f"TCP connection blocked ({errno.errorcode[error.errno]})"
        raise


CHECKS = {
    "edge": [
        ("Gateway serves application health with security headers",
         lambda: health("http://gateway:8080/health", "application", EXPECTED_HEADERS)),
        ("Gateway denies the unconfigured operations route", blocked_route),
        ("Application DNS name is hidden from edge", lambda: hidden_dns("app", "gateway")),
        ("Operations DNS name is hidden from edge", lambda: hidden_dns("ops", "gateway")),
    ],
    "ops": [
        ("Operations health is reachable on the operations network",
         lambda: health("http://ops:8000/health", "operations")),
        ("Gateway DNS name is hidden from operations", lambda: hidden_dns("gateway", "ops")),
    ],
}


def run(network, ops_ip=None):
    checks = list(CHECKS[network])
    if network == "edge":
        checks.append(("Operations TCP port is unreachable directly from edge",
                       lambda: blocked_tcp(ops_ip)))
    print(f"## {network.upper()} network\n")
    print("| Check | Result | Evidence |")
    print("| --- | --- | --- |")
    failures = 0
    for name, check in checks:
        try:
            evidence = check()
        except (OSError, ValueError) as error:
            failures += 1
            result, evidence = "FAIL", str(error)
        else:
            result = "PASS"
        cell = " ".join(evidence.split()).replace("|", "\\|")
        print(f"| {name} | {result} | {cell} |")
    print(f"\n{len(checks) - failures}/{len(checks)} checks passed.\n")
    return int(failures > 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("network", choices=CHECKS)
    parser.add_argument("--ops-ip", help="IPv4 address of the local Compose operations container")
    args = parser.parse_args()
    if args.network == "edge" and not args.ops_ip:
        parser.error("edge checks require --ops-ip")
    raise SystemExit(run(args.network, args.ops_ip))
