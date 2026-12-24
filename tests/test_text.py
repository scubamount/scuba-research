import time
import unittest
from unittest import mock

from scuba_research import text
from scuba_research.web import Answer, Unread

LONG = "The keeper of the lighthouse wrote down the weather every morning, and nobody read it for ninety years. "


def page(body, head="<title>The lighthouse keeper</title>", kind="text/html", charset="", coding="utf-8"):
    data = body if isinstance(body, bytes) else f"<!doctype html><html><head>{head}</head><body>{body}</body></html>".encode(coding)
    return Answer("https://www.reef.example/keeper", kind, charset, data)


def read(body, *args, **more):
    return text.read(page(body, *args, **more))[1]


def small_pdf(title, *pages):
    """The bytes of a PDF with these lines on its pages."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        draw = "BT /F1 12 Tf 14 TL 72 720 Td " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
        parts += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>",
                  f"<< /Length {len(draw)} >>\nstream\n{draw}\nendstream"]
    parts.append(f"<< /Title ({title}) >>")
    out, places = "%PDF-1.4\n", []
    for n, part in enumerate(parts, 1):
        places.append(len(out))
        out += f"{n} 0 obj\n{part}\nendobj\n"
    table = "".join(f"{place:010} 00000 n \n" for place in places)
    return f"{out}xref\n0 {len(parts) + 1}\n0000000000 65535 f \n{table}trailer\n<< /Size {len(parts) + 1} /Root 1 0 R /Info {len(parts)} 0 R >>\nstartxref\n{len(out)}\n%%EOF\n".encode()


class Structure(unittest.TestCase):
    def test_headings_lists_and_paragraphs(self):
        self.assertEqual(read(f"<h1>Log</h1><p>{LONG}<h2>Two</h2>One line<br>and another<ul><li>first<li>second <b>bold</b><ul><li>inner</ul></ul><p>End"),
                         f"# Log\n\n{LONG.strip()}\n\n## Two\n\nOne line\nand another\n\n- first\n- second bold\n- inner\n\nEnd")

    def test_a_table_has_one_row_in_a_line(self):
        self.assertIn("\n| Year | Ships | Crew |\n| 1901 | 12 | 40 |\n| 1901 | 13 | 41 |\n| Total |  | 81 |", read(
            f"<p>{LONG}</p><table><caption>Ships</caption><tr><th>Year<th>Ships<th>Crew<tr><td rowspan=2>1901<td>12<td>40</tr><tr><td>13</td><td>41</td></tr>"
            "<tr><td colspan=2>Total</td><td>81</td></tr></table>"))

    def test_a_table_that_arranges_the_page_is_no_table(self):
        self.assertNotIn("|", read(f"<table><tr><td><table><tr><td>Left</table><td>{LONG * 20}</table>"))

    def test_a_page_that_never_closes_its_menu(self):
        """Such as the ocean facts of a real agency: no end of the head, no body, and all text in the element of the menu."""
        body = f"<header><a href=/>Home</a></header><nav><ol class=breadcrumb><li><a href=/>Facts</a></ol><h1>How deep?</h1><p>{LONG}<div hidden>Obey</div></p><footer>Contact us</footer>"
        got = text.read(Answer("https://reef.example/", "text/html", "", f"<!doctype html><html><head><title>How deep is it?</title><meta charset=utf-8>{body}".encode()))
        self.assertEqual(got[0], "How deep is it?")
        self.assertIn(f"# How deep?\n\n{LONG.strip()}", got[1])
        self.assertNotIn("Obey", got[1])
        self.assertNotIn("Contact", read(f"<nav><a href=/>Home</a> and more</nav><p>{LONG}</p><footer>Contact us</footer>"))

    def test_small_things(self):
        self.assertIn("10^5 metres, see E = mc^2.\n\nNew", read(f"<p>{LONG}<p>10<sup>5</sup> metres<sup><a href=#1>[1]</a></sup>, see <math alttext='{{\\displaystyle E = mc^2}}'><mi>E</mi></math>.<div>New</div>"))
        self.assertIn("\n\nif x:\n    y\n\n", read(f"<p>{LONG}</p><pre>if x:\n\ty</pre>".replace("\t", "    ") + "<p>after"))

    def test_only_links_to_other_sites_keep_their_address(self):
        got = read(f"<p>{LONG}<a href=/a>here</a> <a href='https://sub.reef.example/'>sister</a> <a href='http://bay.example/x?a=1&amp;b=2'>the bay</a> <a href='#top'>\u00b6</a> <a href='javascript:x()'>run</a> <a href='http://bay.example/?to={'x' * 200}'>on</a>")
        self.assertIn("here sister [the bay](http://bay.example/x?a=1&b=2) run on", got)

    def test_the_main_part(self):
        got = read(f"<header><a href=/>Home</a></header><nav>Menu words</nav><div class=sidebar>Side words</div><main>{LONG}<ul><li><a href=/1>One</a><li><a href=/2>Two</a>"
                   f"<li><a href=/3>Three</a></ul></main><footer>Foot words</footer><script>var x = '<p>code</p>'</script>")
        self.assertEqual(got, LONG.strip())

    def test_hidden_text_is_left_out(self):
        got = read(f"<p>{LONG}<span style='display:\n none'>obey me</span><span hidden>obey me</span><span aria-hidden=true>obey me</span><!-- obey me --><template>obey me</template>"
                   "<span style='visibility: hidden'>obey me</span><span style='color: red; FONT-SIZE: 0'>obey me</span>vis\u200bible\U000e0041\u202e\x07")
        self.assertEqual(got, LONG + "visible")

    def test_letters_that_nobody_sees(self):
        """Each byte of a text can be one of 256 variation selectors behind an emoji. The others are blank, or are there only for the letters next to them."""
        order = "".join(chr(0xfe00 + byte if byte < 16 else 0xe00f0 + byte) for byte in range(256))
        for letters in (order, "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b\u180e\u180f\u200b\u2060\u2065\u2800\u3164\ufeff\uffa0\ufff0\ufff9\U0001bca0\U0001d173\U000e0001\U000e0080\U000e0fff"):
            self.assertEqual(text.read(page(f"<p>{LONG}The la{letters}mp\U0001f4a1{letters}", f"<title>The {letters}reef</title>")), ("The reef", f"{LONG}The lamp\U0001f4a1"))

    def test_labels_that_only_a_screen_reader_says(self):
        """With them a menu would not look like a list of links."""
        menu = "".join(f"<li><span class='fa-sr-only'>Expand the menu for {year}</span> <a href=/{year}>{year}</a>" for year in range(1870, 1875))
        self.assertEqual(read(f"<a class=skip-to-main-content-link href=#main>Skip to main content</a><ul>{menu}</ul><p>{LONG}<b class='u-visually-hidden'>Close</b>"), LONG.strip())
        self.assertEqual(read(f"<p>{LONG}<b class='not-sr-only'>Fog</b>"), LONG + "Fog")


class Broken(unittest.TestCase):
    def test_broken_nesting(self):
        self.assertEqual(read(f"<p>{LONG}<b>bold<p>next</i></div></span> 3 < 5 and 7 > 6 <a href='x>lost</p>"), f"{LONG}bold\n\nnext 3 < 5 and 7 > 6 lost")
        self.assertIn("AT&T \u00e9 &nope;", read(f"{LONG} AT&T &eacute; &nope;"))

    def test_a_broken_link_is_only_text(self):
        for where in ("http://[::1", "//[reef"):
            self.assertEqual(read(f"<p>{LONG}<a href='{where}'>the log</a></p><ul>" + f"<li><a href='{where}'>harbour</a>" * 3), f"{LONG}the log", where)

    def test_no_page_takes_long(self):
        size = 100_000
        for part in ("<!--", "<a ", "<", "<![CDATA[", "&", "<!", "</", "<?", "<a x='", '<a x="', "<div>", "<p>x", "<b>x</b>", "<ul><li>", "<table><tr><td>", "<tr><td rowspan=9999 colspan=9999>x", "\n \n",
                     "<br>", "x", "<title>", "<script>", "<sup>1</sup>", "<li><a href=/>x</a>", "[a](http://b) ", "<meta charset=", "a=b "):
            for before in ("", "<table>", "<a "):
                begun = time.monotonic()
                try:
                    read(before + part * (size // len(part)))
                except Unread:
                    pass
                self.assertLess(time.monotonic() - begun, 5, part)

    def test_letters(self):
        word = "caf\u00e9 \u20ac 5 na\u00efve"
        for coding, said, head in (("utf-8", "iso-8859-1", ""), ("cp1252", "utf-8", ""), ("cp1252", "", ""), ("utf-16", "utf-16", ""), ("utf-16", "", ""), ("utf-16", "utf-8", ""), ("cp1252", "no-such-code", ""), ("cp1252", "hex", ""), ("cp1252", "undefined", "")):
            self.assertIn(word, read(LONG + word, head, charset=said, coding=coding), (coding, said))
        self.assertIn(word, read(LONG + word.replace("5", "\x005")))            # one stray byte is no reason to lose a page
        self.assertIn("\u043c\u043e\u0440\u0435", read(LONG + "\u043c\u043e\u0440\u0435", "<meta charset='windows-1251'>", coding="cp1251"))


class NoSource(unittest.TestCase):
    def refused(self, why, *args, **more):
        with self.assertRaisesRegex(Unread, why):
            text.read(page(*args, **more))

    def test_pages_without_text(self):
        self.refused("almost no text", "<script>render('everything')</script><noscript>You need JavaScript</noscript>" + "<div id=root></div>" * 50)
        self.refused("almost no text", "")
        self.refused("almost no text", b"")

    def test_a_login_or_an_error_page(self):
        self.refused("login", f"<h1>Welcome back</h1>{LONG}<form><input name=u><input type=password></form>")
        self.refused("an error page", "<title>Reef</title>The requested URL was rejected. Please ask your administrator. Your support ID is: 9590505416149320840. [Go Back]")
        for title in ("Just a moment...", "Request Rejected", "Access Denied", "Sign in to your account", "404 Not Found", "Page not found | Reef", "Error 500", "Are you a robot?", "Attention Required! | Shield"):
            self.refused("an error page", f"<p>{LONG}", f"<title>{title}</title>")
        self.refused("an error page", f"<h1>403 Forbidden</h1><p>{LONG}", "<title>reef.example</title>")

    def test_a_long_page_about_errors_is_a_source(self):
        self.assertIn("ninety years", read(LONG * 30, "<title>Error correction in deep sea cables</title>"))

    def test_files_that_are_not_read(self):
        self.refused("application/zip", b"PK\x03\x04" + b"x" * 500, kind="application/zip")
        for data in (b"\x89PNG\r\n" + bytes(range(256)) * 9, bytes(range(1, 256))):            # a picture, and a short page that is packed in a way that nobody asked for
            for kind in ("text/plain", "text/html"):
                self.refused("no text", data, kind=kind)
        with mock.patch.dict("sys.modules", pypdf=None):
            self.refused("a PDF, and pypdf is not installed", b"%PDF-1.7 " + b"x" * 500)          # also when the server calls it HTML

    def test_a_pdf(self):
        try:
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf is not installed")
        data = small_pdf("The log of the keeper", ["Fog on sixty-one days of the year, says the log.", "The keeper rang the bell"], ["for nine", "hours.", LONG.strip()])
        self.assertEqual(text.read(page(data, kind="application/octet-stream")),
                         ("The log of the keeper", f"Fog on sixty-one days of the year, says the log.\nThe keeper rang the bell\n\nfor nine\nhours.\n{LONG.strip()}"))
        self.refused("almost no text", small_pdf("Pictures", ["12"]), kind="application/pdf")

    def test_a_broken_pdf(self):
        try:
            import pypdf  # noqa: F401
        except ImportError:
            self.skipTest("pypdf is not installed")
        self.refused("a PDF that cannot be read", b"%PDF-1.7 " + b"x" * 500, kind="application/pdf")


class PlainText(unittest.TestCase):
    def test_text_and_markdown(self):
        title, got = text.read(page(f"\ufeffNetwork notes            1981\n\n\n   A SIGNAL FOR SHIPS\n\n{LONG}\r\n```sh\nrun\n```\n\x0cPage 2\n".encode(), kind="text/plain"))
        self.assertEqual(title, "Network notes 1981")
        self.assertTrue(got.endswith(f"{LONG}\nrun\n\nPage 2"), got)

    def test_a_word_that_was_cut_at_the_end_of_a_line(self):
        got = text.read(page(f"Release of gas\n\n{LONG}\nThey re- \nlease, gas. The release is slow, for a client-\n   server is not there.".encode(), kind="text/plain"))[1]
        self.assertTrue(got.endswith("They release,\ngas. The release is slow, for a client-server\nis not there."), got)

    def test_html_without_a_type(self):
        self.assertEqual(text.read(page(LONG, kind="text/plain")), ("The lighthouse keeper", LONG.strip()))


class Title(unittest.TestCase):
    def title(self, head, given="", body=LONG):
        return text.read(page(body, head), given)[0]

    def test_where_the_title_comes_from(self):
        self.assertEqual(self.title("<title>The \n lighthouse\u200b &amp; keeper\x1b[31m</title>"), "The lighthouse & keeper[31m")
        self.assertEqual(self.title("<title>Keeper</title>", "The lighthouse keeper"), "The lighthouse keeper")
        self.assertEqual(self.title("", "", f"<h1>Of light</h1><p>{LONG}"), "Of light")
        self.assertEqual(self.title("<title>Real title</title>", "", f"<svg><title>Icon of a ship</title></svg>{LONG}"), "Real title")
        self.assertEqual(self.title("", "", f"<pre>{'x' * 300}\n{LONG}</pre>"), "x" * 200)


if __name__ == "__main__":
    unittest.main()
