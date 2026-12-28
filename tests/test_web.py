import gzip
import os
import socket
import ssl
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from scuba_research import __version__, web
from scuba_research.web import Unread, allowed, get, public, rules, tidy

from .net import HTML, REAL, NetCase, article

ROOT = Path(__file__).resolve().parent.parent


def soon(seconds=5):
    return time.monotonic() + seconds


class Addresses(unittest.TestCase):
    def test_only_the_open_internet(self):
        inner = [f"{net}.7" for net in ("127.0.0", "10.1.2", "172.16.0", "172.31.9", "192.168.1", "169.254.169", "100.64.0", "0.0.0", "198.18.0", "224.0.0", "255.255.255", "192.0.0", "192.0.2", "240.0.0")] + ["192.0.0.8"]
        for address in (*inner, *(f"::ffff:{address}" for address in inner), "::1", "::", "fe80::1", "fe80::1%en0", "fc00::1", "ff02::1", "::127.0.0.1", "2002:7f00:1::", "2002:a00:1::",
                        "64:ff9b::7f00:1", "64:ff9b:1::7f00:1", "2001:db8::1", "2001::1", "3fff::1", "5f00::1", "100::1"):
            self.assertFalse(public(address), address)
        for address in ("93.184.215.14", "2606:4700::6810:84e5", "::ffff:93.184.215.14", "64:ff9b::5db8:d70e"):
            self.assertTrue(public(address), address)

    def test_an_address_is_put_in_order(self):
        self.assertEqual(tidy(" HTTP://Reef.EXAMPLE:80/a b/\u00e4?q=\u00fc&x=%20#part "), "http://reef.example/a%20b/%C3%A4?q=%C3%BC&x=%20")
        self.assertEqual(tidy("reef.example"), "https://reef.example/")
        self.assertEqual(tidy("reef.example:8080/x"), "https://reef.example:8080/x")
        self.assertEqual(tidy("https://m\u00fcnchen.example/"), "https://xn--mnchen-3ya.example/")

    def test_no_other_kind_of_address(self):
        for url in ("file:///etc/passwd", "http://reef.example/\ud800", "ftp://reef.example/", "javascript:alert(1)", "data:text/html,x", "http://", "", "http://[::1", "http://a..b/", "http://reef.example:99999/",
                    "http://user:word@reef/"):
            with self.assertRaises(Unread, msg=url):
                get(url, soon())


class Private(NetCase):
    def test_odd_spellings_of_this_computer(self):
        with mock.patch.object(web.socket, "getaddrinfo", REAL):
            for host in ("127.0.0.1", "2130706433", "0x7f000001", "127.1", "[::1]", "[::ffff:127.0.0.1]", "[::]", "0", "localhost", "\u2460\u2461\u2466.\u24ea.\u24ea.\u2460"):
                with self.assertRaisesRegex(Unread, "of this computer|no such host", msg=host):         # no system reads all of these spellings
                    get(f"http://{host}:{self.port}/", soon(), page=False)
        self.assertEqual(self.asked, [])

    def test_a_public_address_of_this_computer(self):
        """A server has one, and a computer at home with IPv6. A site knows it and can redirect to it."""
        with mock.patch.object(web, "public", lambda address: True), mock.patch.object(web, "OPEN", set()):
            with self.assertRaisesRegex(Unread, "of this computer"):
                get("http://reef.example/", soon(), page=False)
        self.assertEqual(self.asked, [])

    def test_a_name_that_points_inside(self):
        for host in ("inside.example", "six.example", "meta.example", "mapped.example"):
            with self.assertRaisesRegex(Unread, "private network", msg=host):
                get(f"http://{host}/", soon())

    def test_a_redirect_that_leads_inside(self):
        for i, where in enumerate(("http://inside.example/", "http://meta.example/latest/", "file:///etc/passwd", f"http://127.0.0.1:{self.port}/", "http://[::1]/", "//six.example/")):
            self.pages["reef.example", f"/{i}"] = 302, {"Location": where}, b""
            with self.assertRaisesRegex(Unread, "private network|http or https", msg=where):
                get(f"http://reef.example/{i}", soon())

    def test_the_switch_of_the_tests_is_off(self):
        code = f"from scuba_research import web; print(web.OPEN)\ntry: web.get('http://127.0.0.1:{self.port}/', 1e12, page=False)\nexcept web.Unread as e: print(e)"
        run = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, env={**os.environ, "OPEN": "127.0.0.1", "SCUBA_RESEARCH_OPEN": "127.0.0.1"})
        self.assertEqual(run.stdout.splitlines(), ["set()", "an address of a private network or of this computer"], run.stderr)
        self.assertEqual(self.asked, [])


class Robots(NetCase):
    def test_the_rules(self):
        paths, pause = rules("""User-agent: other\nDisallow: /\n\nUser-agent: *\nDisallow: /a\nAllow: /a/b\nDisallow: /*.pdf$ # a remark\nDisallow: /x*y*z\nCrawl-delay: 2.5""")
        self.assertEqual(pause, 2.5)
        for path, right in (("/", True), ("/a", False), ("/abc", False), ("/a/b/c", True), ("/q.pdf", False), ("/q.pdf?x", True), ("/x1y2z", False), ("/x1z", True), ("/%61", False)):
            self.assertEqual(allowed(paths, f"http://reef.example{path}"), right, path)

    def test_the_group_with_our_name_counts_alone(self):
        self.assertEqual(rules("User-agent: *\nDisallow: /\n\nUser-agent: a\nUser-agent: Scuba-Research\nDisallow: /q"), ([("/q", False)], 1))
        self.assertEqual(rules("User-agent: scuba-research\nDisallow:\n\nUser-agent: *\nDisallow: /"), ([], 1))
        self.assertEqual(rules("<html>no such file</html>"), ([], 1))

    def test_a_rule_that_costs_no_time(self):
        begun = time.monotonic()
        allowed([("/" + "*a" * 5000 + "b", False)], "http://reef.example/" + "a" * 5000)
        self.assertLess(time.monotonic() - begun, 5)

    def test_a_page_that_is_not_for_programs(self):
        for host, mark in (("reef.example", b""), ("bay.example", b"\xef\xbb\xbf")):            # some editors put a mark before the first letter
            self.pages[host, "/robots.txt"] = 200, {}, mark + b"User-agent: *\nDisallow: /private"
            self.pages[host, "/private"] = self.pages[host, "/open"] = article("Reef", "Text")
            self.assertEqual(get(f"http://{host}/open", soon()).kind, "text/html")
            with self.assertRaisesRegex(Unread, "robots.txt"):
                get(f"http://{host}/private", soon())
            self.assertEqual([path for name, path, _ in self.asked if name == host], ["/robots.txt", "/open"])

    def test_a_site_in_trouble_is_left_alone(self):
        for host, status in (("reef.example", 503), ("bay.example", 429)):
            self.pages[host, "/robots.txt"] = status, {}, b""
            self.pages[host, "/open"] = self.pages[host, "/next"] = article("Reef", "Text")
            for path in ("open", "next"):
                with self.assertRaisesRegex(Unread, f"{status}", msg=host):
                    get(f"http://{host}/{path}", soon())
            self.assertEqual([path for name, path, _ in self.asked if name == host], ["/robots.txt"])          # one question, and none for the second page


class Loading(NetCase):
    def test_what_a_site_gets_to_know(self):
        self.pages["reef.example", "/"] = article("Reef", "Text")
        get("http://reef.example/", soon())
        headers = self.asked[-1][2]
        self.assertEqual(headers["User-Agent"], f"scuba-research/{__version__} (+https://github.com/scubamount/scuba-research)")
        self.assertEqual(set(headers), {"Host", "User-Agent", "Accept", "Accept-Encoding", "Accept-Language", "Connection"})

    def test_a_key_stays_with_the_first_host(self):
        self.pages["reef.example", "/"] = 302, {"Location": "http://bay.example/"}, b""
        self.pages["bay.example", "/"] = article("Bay", "Text")
        get("http://reef.example/", soon(), page=False, key="secret")
        self.assertEqual([headers.get("Authorization") for _, _, headers in self.asked], ["Bearer secret", None])

    def test_redirects(self):
        self.pages["reef.example", "/a"] = 301, {"Location": "b?x=1"}, b""
        self.pages["reef.example", "/b?x=1"] = 308, {"Location": "http://bay.example/\u00e4".encode().decode("latin-1")}, b""
        self.pages["bay.example", "/%C3%A4"] = article("Bay", "Text")
        self.assertEqual(get("http://reef.example/a", soon()).url, "http://bay.example/%C3%A4")
        self.pages["reef.example", "/loop"] = 302, {"Location": "/loop"}, b""
        with self.assertRaisesRegex(Unread, "more than 8 redirects"):
            get("http://reef.example/loop", soon())

    def test_no_page(self):
        for status in (401, 403, 404, 410, 429, 500, 503):
            self.pages["reef.example", "/"] = status, HTML, b"<title>Not what you want</title>"
            with self.assertRaisesRegex(Unread, f"status {status}") as error:
                get("http://reef.example/", soon())
            self.assertEqual(error.exception.status, status)
        for again, said in (("7300", "429 Too Many Requests, again in 122 min"), *((odd, "429 Too Many Requests") for odd in ("0", "Fri, 31 Dec 1999 23:59:59 GMT", "9" * 5000))):
            self.pages["reef.example", "/"] = 429, {"Retry-After": again}, b""
            with self.assertRaisesRegex(Unread, f"^status {said}$"):
                get("http://reef.example/", soon())
        self.pages["reef.example", "/"] = 403, {"X-RateLimit-Remaining": "0"}, b""
        with self.assertRaisesRegex(Unread, "^status 403 Forbidden, too many requests$"):
            get("http://reef.example/", soon())
        with self.assertRaisesRegex(Unread, "no such host"):
            get("http://nowhere.invalid/", soon())

    def test_too_large(self):
        def endless(site):
            site.send_response(200)
            site.end_headers()
            try:
                while True:
                    site.wfile.write(b"x" * 100_000)
            except OSError:
                pass
        self.pages["reef.example", "/endless"] = endless
        self.pages["reef.example", "/said"] = 200, {"Content-Length": "9" * 11}, b"x"
        self.pages["reef.example", "/bomb"] = 200, {"Content-Encoding": "gzip"}, gzip.compress(b"\0" * 50_000_000)
        for path in ("endless", "said", "bomb"):
            with self.assertRaisesRegex(Unread, "larger than 5 MB", msg=path):
                get(f"http://reef.example/{path}", soon())

    def test_too_slow(self):
        def drip(site):
            site.send_response(200)
            site.end_headers()
            try:
                while True:
                    site.wfile.write(b"x")
                    time.sleep(0.05)
            except OSError:
                pass
        self.pages["reef.example", "/"] = drip
        with self.assertRaisesRegex(Unread, "too slow"):
            get("http://reef.example/", soon(1))

    def test_silent_and_broken_servers(self):
        self.pages["reef.example", "/silent"] = lambda site: time.sleep(4)
        self.pages["reef.example", "/cut"] = 200, {"Content-Length": "1000"}, b"half a page"
        self.pages["reef.example", "/noise"] = lambda site: site.wfile.write(b"what?\r\n\r\n")
        self.pages["reef.example", "/zip"] = 200, {"Content-Encoding": "gzip"}, b"this is no gzip"
        with mock.patch.object(web, "QUIET", 1):
            for path, why in (("silent", "no answer in time"), ("cut", "no answer in time|broke off"), ("noise", "no connection"), ("zip", "broken data")):
                with self.assertRaisesRegex(Unread, why, msg=path):
                    get(f"http://reef.example/{path}", soon())

    def test_a_site_that_cannot_be_reached(self):
        for i, (error, why) in enumerate(((ssl.SSLError(1, "bad certificate"), "no safe connection"), (socket.timeout(), "no answer in time"), (ConnectionResetError(), "no connection: ConnectionResetError"))):
            with mock.patch.object(web, "connect", mock.Mock(side_effect=error)), self.assertRaisesRegex(Unread, why) as caught:
                get(f"https://reef{i}.example/", soon())
            self.assertTrue(caught.exception.gone)

    def test_a_packed_page(self):
        self.pages["reef.example", "/"] = 200, {**HTML, "Content-Encoding": "gzip"}, gzip.compress(b"<p>packed</p>")
        self.assertEqual(get("http://reef.example/", soon()).data, b"<p>packed</p>")

    def test_the_wayback_machine_has_a_copy(self):
        self.pages["archive.example", "/wayback/available?url=http%3A%2F%2Freef.example%2Fold"] = 200, {}, b'{"archived_snapshots": {"closest": {"timestamp": "20190304050607"}}}'
        self.pages["web.archive.example", "/web/20190304050607id_/http://reef.example/old"] = article("Old", "Text")
        real = web.get
        with mock.patch.object(web, "get", lambda url, *args, **more: real(url.replace("https://", "http://").replace("archive.org", "archive.example"), *args, **more)):
            answer, day = web.copy("http://reef.example/old", soon(), Unread("status 404", 404))
            self.assertEqual((day, b"Old" in answer.data), ("2019-03-04", True))
            with self.assertRaisesRegex(Unread, "status 404"):
                web.copy("http://reef.example/never", soon(), Unread("status 404", 404))


class Pace(NetCase):
    waits = True

    def test_one_request_a_second_for_each_host(self):
        for host in ("reef.example", "bay.example"):
            for path in "abc":
                self.pages[host, f"/{path}"] = article("Reef", "Text")
        begun, starts, real = time.monotonic(), {}, web.connect

        def connect(host, *rest):
            starts.setdefault(host, []).append(time.monotonic())
            return real(host, *rest)
        with mock.patch.object(web, "connect", connect):
            web.together([lambda h=h, p=p: get(f"http://{h}/{p}", soon(20), page=False) for h in ("reef.example", "bay.example") for p in "abc"], soon(20))
        self.assertLess(time.monotonic() - begun, 4.9)            # one host after the other would take five seconds
        self.assertEqual([len(at) for at in starts.values()], [3, 3])
        for at in starts.values():
            self.assertGreater(min(b - a for a, b in zip(sorted(at), sorted(at)[1:])), 0.5)

    def test_a_site_that_wants_more_time_than_there_is(self):
        self.pages["reef.example", "/robots.txt"] = 200, {}, b"User-agent: *\nCrawl-delay: 30"
        self.pages["reef.example", "/a"] = self.pages["reef.example", "/b"] = article("Reef", "Text")
        self.assertTrue(get("http://reef.example/a", soon()).data)
        begun = time.monotonic()
        with self.assertRaisesRegex(Unread, "wants 30 seconds"):
            get("http://reef.example/b", soon(60))
        self.assertLess(time.monotonic() - begun, 2)

    def test_a_site_that_asks_for_a_pause(self):
        """It is not asked again in this run, not even for a page that waits for its turn already. Other sites go on."""
        self.pages["reef.example", "/a"] = self.pages["reef.example", "/b"] = 503, {"Retry-After": "60"}, b""
        self.pages["bay.example", "/"] = article("Bay", "Text")
        said = web.together([lambda path=path: get(f"http://reef.example/{path}", soon()) for path in "ab"], soon())
        self.assertEqual(sorted(map(str, said)), ["status 503 Service Unavailable, again in 2 min", "the site asked for a pause"])
        self.assertEqual(get("http://bay.example/", soon()).kind, "text/html")
        with self.assertRaisesRegex(Unread, "^the site asked for a pause$"):
            get("http://reef.example/c", soon())
        self.assertEqual(sorted(host for host, path, _ in self.asked if path != "/robots.txt"), ["bay.example", "reef.example"])

    def test_what_is_late_is_left_behind(self):
        begun = time.monotonic()
        out = web.together([lambda: "here", lambda: time.sleep(9), lambda: 1 / 0], soon(0.8))
        self.assertLess(time.monotonic() - begun, 5)
        self.assertEqual((out[0], str(out[1]), type(out[2])), ("here", "not done in time", ZeroDivisionError))
