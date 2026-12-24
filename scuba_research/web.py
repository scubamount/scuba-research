"""Load an address of the open web: by the rules of its robots.txt, one request a second for each host, never inside a private network."""
from __future__ import annotations

import contextlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import zlib
from typing import Callable, NamedTuple
from urllib.parse import quote, unquote, urljoin, urlsplit

from . import __version__

NAME = "scuba-research"
AGENT = f"{NAME}/{__version__} (+https://github.com/scubamount/{NAME})"
SIZE = 5_000_000            # bytes of one page
STEPS = 8                   # redirects in a row
QUIET = 10                  # seconds that a site may be silent
TURNS = 12                  # seconds that a page may wait until its site can be asked again
OPEN: set[str] = set()      # the tests put the address of their own server here, nothing else does
NAT64, GLOBAL = ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("2000::/3")
CLOSED = ipaddress.ip_network("192.0.0.0/24"), ipaddress.ip_network("3fff::/20")       # not public either, which old versions of Python do not know
TLS = ssl.create_default_context()
LOCK = threading.Lock()
TURN: dict[str, float] = {}         # when the next request to a host may start
PAUSE: dict[str, float] = {}        # until when a host wants no request, after an answer with Retry-After
RULES: dict[str, list] = {}         # robots.txt of a site: a lock, and then the rules or why there are none


class Unread(Exception):
    """An address that gives no text. The message says why. 'gone': the page is not there or its site cannot be reached, but nobody refused it."""

    def __init__(self, why: str, status: int = 0, gone: bool = False):
        super().__init__(why)
        self.status, self.gone = status, gone or status in (404, 410)


class Answer(NamedTuple):
    url: str            # after all redirects
    kind: str           # such as text/html
    charset: str
    data: bytes


def public(address: str) -> bool:
    """Is this an address of the open internet? An IPv4 address inside of an IPv6 one counts as itself."""
    ip = ipaddress.ip_address(address.partition("%")[0])
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ipaddress.ip_address(int(ip) & 0xFFFFFFFF) if ip in NAT64 else None)
        if inner:
            return public(str(inner))
    return ip.is_global and not ip.is_multicast and (ip.version == 4 or ip in GLOBAL) and not any(ip in net for net in CLOSED)


def connect(host: str, port: int, seconds: float) -> socket.socket:
    """Look the name up once, and connect only to an address that was checked, and that is not one of this computer."""
    why: Exception = Unread("an address of a private network or of this computer")
    try:
        places = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise Unread("no such host", gone=True) from None
    for family, kind, proto, _, place in places:
        opened = f"{place[0]}:{port}" in OPEN
        if opened or public(place[0]):
            sock = socket.socket(family, kind, proto)
            sock.settimeout(seconds)
            try:
                sock.connect(place)
                if opened or sock.getsockname()[0] != sock.getpeername()[0]:        # the same address at both ends: this computer has a public one
                    return sock
            except OSError as error:
                why = error
            sock.close()
    raise why


def tidy(url: str) -> str:
    """An address in the form that goes over the wire."""
    url = url.strip()
    try:
        parts = urlsplit(url if re.match(r"[a-zA-Z][\w+.-]*:(?!\d)", url) else f"https://{url}")
        host, port = parts.hostname or "", parts.port
        host = f"[{host}]" if ":" in host else host.encode("idna").decode()
        path, query = quote(parts.path or "/", safe="/%:=&~+!$,;@()*'"), quote(parts.query, safe="/%:=&~+!$,;@()*?")
    except ValueError:
        raise Unread("not an address") from None
    if parts.scheme not in ("http", "https") or not host:
        raise Unread("only addresses with http or https are read")
    if parts.username is not None:
        raise Unread("an address with a user name")
    port = f":{port}" if port not in (None, 443 if parts.scheme == "https" else 80) else ""
    return f"{parts.scheme}://{host}{port}{path}{'?' if query else ''}{query}"


def wait(host: str, gap: float, until: float) -> None:
    """One request after the other for each host."""
    with LOCK:
        now = time.monotonic()
        start = max(now, TURN.get(host, 0))
        if start > min(until, now + TURNS):
            raise Unread(f"the site wants {gap:.0f} seconds between two pages" if gap > 1 else "no time was left")
        TURN[host] = start + gap
    time.sleep(start - now)
    if time.monotonic() < PAUSE.get(host, 0):
        raise Unread("the site asked for a pause")


def get(url: str, until: float, page: bool = True, gap: float = 1, accept: str = "text/html,text/plain,*/*;q=0.5", key: str = "") -> Answer:
    """Load an address. Each redirect is checked like the first address. A database (page=False) has its own rules instead of robots.txt."""
    url = tidy(url)
    for _ in range(STEPS):
        parts, secure = urlsplit(url), url.startswith("https:")
        site, port = f"{parts.scheme}://{parts.netloc}", parts.port or (443 if secure else 80)
        if page:
            paths, gap = robots(site, until)
            if not allowed(paths, url):
                raise Unread("robots.txt of the site does not allow it")
        wait(parts.netloc, gap, until)
        try:
            with contextlib.closing(http.client.HTTPConnection(parts.hostname, port)) as link:
                link.default_port = 443 if secure else 80           # the Host header names only an unusual port
                link.sock = connect(parts.hostname, port, max(0.1, min(QUIET if page else 60, until - time.monotonic())))
                if secure:
                    link.sock = TLS.wrap_socket(link.sock, server_hostname=parts.hostname)
                link.request("GET", url[len(site):], headers={
                    "User-Agent": AGENT, "Accept": accept, "Accept-Encoding": "gzip", "Accept-Language": "en,*;q=0.5", "Connection": "close",
                    **({"Authorization": f"Bearer {key}"} if key else {})})
                with link.getresponse() as reply:
                    if reply.status in (301, 302, 303, 307, 308) and reply.headers["Location"]:
                        url, key = tidy(urljoin(url, reply.headers["Location"].encode("latin-1", "replace").decode("utf-8", "replace"))), ""
                        continue
                    if reply.status != 200:
                        again, left = re.fullmatch(r"[1-9]\d{0,6}", reply.headers.get("Retry-After", "")), reply.headers.get("X-RateLimit-Remaining")
                        more = f", again in {int(again[0]) // 60 + 1} min" if again else ", too many requests" if left == "0" and reply.status == 403 else ""
                        if again:
                            PAUSE[parts.netloc] = time.monotonic() + int(again[0])
                        raise Unread(f"status {reply.status} {http.client.responses.get(reply.status, '')}".strip() + more, reply.status)
                    return Answer(url, reply.headers.get_content_type(), reply.headers.get_content_charset() or "", body(reply, until))
        except ssl.SSLError as error:
            raise Unread(f"no safe connection: {getattr(error, 'reason', '') or 'TLS error'}", gone=True) from None
        except socket.timeout:
            raise Unread("no answer in time", gone=True) from None
        except zlib.error:
            raise Unread("broken data") from None
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise Unread(f"no connection: {type(error).__name__}", gone=True) from None
    raise Unread(f"more than {STEPS} redirects")


def copy(url: str, until: float, gone: Unread) -> tuple[Answer, str]:
    """The last copy of a page in the Wayback Machine, and its day. Without one the page stays gone."""
    try:
        asked = get(f"https://archive.org/wayback/available?url={quote(url, safe='')}", min(until, time.monotonic() + QUIET), page=False)
        stamp = json.loads(asked.data)["archived_snapshots"]["closest"]["timestamp"]
        return get(f"https://web.archive.org/web/{stamp}id_/{url}", until), f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
    except (Unread, ValueError, KeyError, TypeError):
        raise gone from None


def body(reply: http.client.HTTPResponse, until: float) -> bytes:
    said = re.fullmatch(r"\d{1,12}", reply.headers.get("Content-Length", ""))
    whole = int(said[0]) if said and not reply.chunked else None
    unzip = zlib.decompressobj(47) if reply.headers.get("Content-Encoding", "").lower() in ("gzip", "x-gzip", "deflate") else None
    data, loaded = bytearray(), 0
    while loaded != whole and (chunk := reply.read1(65536)):
        loaded += len(chunk)
        data += unzip.decompress(chunk, SIZE + 1 - len(data)) if unzip else chunk
        if max(len(data), whole or 0) > SIZE:
            raise Unread(f"larger than {SIZE // 1_000_000} MB")
        if time.monotonic() > until:
            raise Unread("too slow")
    if whole and loaded < whole:
        raise Unread("the page broke off")
    return bytes(data)


def robots(site: str, until: float) -> tuple[list[tuple[str, bool]], float]:
    """The rules of a site for this program. They are loaded once in a run."""
    with LOCK:
        kept = RULES.setdefault(site, [threading.Lock()])
    with kept[0]:
        if len(kept) == 1:
            try:
                kept.append(rules(get(f"{site}/robots.txt", min(until, time.monotonic() + QUIET), page=False).data.decode("utf-8-sig", "replace")))
            except Unread as error:         # RFC 9309: no such file, no rules. A site that is in trouble or has too many requests is left alone.
                kept.append(([], 1) if 400 <= error.status < 500 and error.status != 429 else error)
        if isinstance(kept[1], Unread):
            raise kept[1]
        return kept[1]


def rules(text: str) -> tuple[list[tuple[str, bool]], float]:
    """Read a robots.txt: the paths, each with 'allowed', and the seconds between two pages."""
    groups: dict[str, list[tuple[str, str]]] = {}
    names: list[str] = []
    begun = True
    for line in text.splitlines():
        what, _, value = (part.strip() for part in line.partition("#")[0].partition(":"))
        if what.lower() == "user-agent":
            names = [value.lower()] if begun else [*names, value.lower()]
            begun = False
        elif what.lower() in ("allow", "disallow", "crawl-delay"):
            begun = True
            for name in names:
                groups.setdefault(name, []).append((what.lower(), value))
    mine = groups.get(NAME, groups.get("*", []))
    pauses = [float(value) for what, value in mine if what == "crawl-delay" and re.fullmatch(r"\d{1,6}(\.\d+)?", value)]
    return [(value, what == "allow") for what, value in mine if what != "crawl-delay" and value], max([1, *pauses])


def allowed(paths: list[tuple[str, bool]], url: str) -> bool:
    """The longest rule that fits decides, and with two of one length the kinder one."""
    parts = urlsplit(url)
    path = unquote(parts.path + (f"?{parts.query}" if parts.query else ""))
    return max(((len(rule), ok) for rule, ok in paths if fits(unquote(rule), path)), default=(0, True))[1]


def fits(rule: str, path: str) -> bool:
    """Does a path begin like the rule? '*' stands for anything, and '$' for the end."""
    parts, at = rule.removesuffix("$").split("*"), 0
    for i, part in enumerate(parts):
        last = rule.endswith("$") and i == len(parts) - 1
        spot = path.rfind(part) if last and i else path.find(part, at)
        if spot < at or not i and spot or last and spot + len(part) < len(path):
            return False
        at = spot + len(part)
    return True


def together(jobs: list[Callable], until: float) -> list:
    """Do all jobs at the same time. The result of each is its value or its error. What is late is left behind."""
    out: list = [Unread("not done in time")] * len(jobs)

    def work(i: int) -> None:
        try:
            out[i] = jobs[i]()
        except Exception as error:          # one page never stops the others
            out[i] = error
    threads = [threading.Thread(target=work, args=(i,), daemon=True) for i in range(len(jobs))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0, until - time.monotonic()))
    return list(out)
