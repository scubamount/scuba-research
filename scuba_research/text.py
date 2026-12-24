"""Turn a page into a title and plain text: headings, paragraphs, list items, and tables with one row in a line."""
from __future__ import annotations

import io
import logging
import re
from html import unescape
from urllib.parse import urljoin, urlsplit

from .web import Answer, Unread

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
DROP = frozenset("script style noscript template svg iframe object canvas audio video button select textarea dialog head".split())
HEAD = frozenset("base link meta noscript template".split())            # any other element ends the head of a page
BLOCK = frozenset("""address article blockquote caption center dd details div dl dt fieldset figcaption figure form h1 h2 h3 h4 h5 h6 header hr li main
menu ol p pre section summary table td th tr ul""".split())
# A start tag also closes an open element of the second column, but not outside of the third.
ENDS = {tag: (ends.split(), within.split()) for tag, ends, within in (
    ("li", "li", "ul ol menu"), ("dt", "dt dd", "dl"), ("dd", "dt dd", "dl"), ("tr", "tr", "table"), ("td", "td th", "tr table"), ("th", "td th", "tr table"),
    ("p", "p", "div section article main td th li dd blockquote"))}
NOISE = frozenset("""ads advertisement alertdialog ambox aside banner breadcrumb breadcrumbs catlinks complementary contentinfo cookie-banner dialog footer menu
mw-cite-backlink mw-editsection mw-jump-link nav navbar navbox navigation newsletter printfooter search share sharing sidebar site-footer site-header skip-link
skip-to-main-content-link social toc""".split())       # a tag, a role, an id or a class
MAIN = frozenset("""article article-body article-content bodycontent content entry-content main main-content maincontent markdown-body mw-content-text post
post-content readme story-body""".split())
UNSEEN = re.compile(r"display:none|visibility:hidden|font-size:0(?!\.)")            # a style
LABEL = re.compile(r"(?<!not-)sr-only|visually-?hidden|screen-reader-text")         # a class of what only a screen reader says
# Control characters, all that Unicode calls "default ignorable", the marks of a note between the lines, and the blank of Braille.
HIDDEN = re.compile("[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0"
                    "\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
# A login, an error page or a guard against programs: how its title or its text begins, and what stands somewhere in it.
WALL = re.compile(r"""\W*(?:just a moment|one moment|please wait|attention required|access (?:to this page has been )?denied|verify|are you a? ?(?:human|robot)
|robot check|security check|checking your browser|human verification|client challenge|captcha|log ?in|sign ?in|(?:page |file )?not found|40\d\b|50\d\b|error
|forbidden|unauthori[sz]ed|service unavailable|temporarily|request rejected|pardon our interruption|enable javascript|subscribe to (?:read|continue))""".replace("\n", ""), re.I)
GUARD = re.compile(r"\b(?:support|ray|incident|request) id\b|you are (?:a )?human|not a robot|unusual traffic|enable cookies|requested url was rejected", re.I)
SHORT = 1500        # letters; a login or an error page has fewer
DEEP = 100          # elements inside of each other


TAG = re.compile(r"</?([a-zA-Z][^\s/><]*)")
SKIP = re.compile(r"<!--(?:-?>|.*?(?:-->|\Z))|<[!?/][^>]*>?", re.S)        # comments and the like
ATTR = re.compile(r"""[\s/]*([^\s/><=\"']+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s><\"']+)))?""")
EDGE = re.compile("[^<>]*>?")       # up to the end of a tag, or to the next one
RAW = ("script", "style", "title", "textarea", "iframe", "xmp")        # no tags inside


class Node:
    def __init__(self, tag: str, attrs: dict[str, str]):
        self.tag, self.attrs, self.kids, self.size = tag, attrs, [], 0
        self.names = {tag, attrs.get("role", ""), attrs.get("id", "").lower(), *attrs.get("class", "").lower().split()}
        self.unseen = (tag in DROP or "hidden" in attrs or attrs.get("aria-hidden") == "true" and tag != "math"
                       or bool(UNSEEN.search("".join(attrs.get("style", "").lower().split())) or LABEL.search(attrs.get("class", ""))))
        self.noise = self.unseen            # weigh() looks at the names

    def below(self) -> list[Node]:
        out = [kid for kid in self.kids if isinstance(kid, Node) and not kid.noise]
        for node in out:
            out += [kid for kid in node.kids if isinstance(kid, Node) and not kid.noise]
        return out


class Tree:
    """A page as a tree. Each part of the page is looked at once, so that a broken page takes no longer than a good one."""

    def __init__(self, page: str):
        self.root = Node("body", {})
        self.open, self.title, self.password = [self.root], "", False
        at = 0
        while (start := page.find("<", at)) >= 0:
            self.open[-1].kids.append(unescape(page[at:start]))
            tag, skip = TAG.match(page, start), SKIP.match(page, start)
            if tag:
                at = (self.start if page[start + 1] != "/" else self.shut)(tag[1].lower(), page, tag.end())
            elif skip:
                at = skip.end()
            else:
                self.open[-1].kids.append("<")
                at = start + 1
        self.open[-1].kids.append(unescape(page[at:]))

    def start(self, tag: str, page: str, at: int) -> int:
        """Open an element. Back comes the place behind its start tag."""
        attrs: dict[str, str] = {}
        while found := ATTR.match(page, at):
            attrs.setdefault(found[1].lower(), unescape(found[2] or found[3] or found[4] or ""))
            at = found.end()
        at = EDGE.match(page, at).end()
        self.password = self.password or attrs.get("type", "").lower() == "password"
        if tag in RAW:
            end = re.compile(f"</{tag}", re.I).search(page, at)
            text, at = page[at:end.start()] if end else page[at:], end.start() if end else len(page)
            self.title = self.title or tag == "title" and unescape(text) or ""
            return at
        if tag in ENDS:
            self.close(*ENDS[tag])
        if self.open[-1].tag == "head" and tag not in HEAD:
            self.open.pop()
        node = Node(tag, attrs)
        self.open[-1].kids.append(node)
        if tag not in VOID and len(self.open) < DEEP:
            self.open.append(node)
        return at

    def shut(self, tag: str, page: str, at: int) -> int:
        self.close([tag], [] if tag in ("table", "tbody", "thead", "tfoot", "tr", "td", "th") else ["td", "th", "table"])
        return EDGE.match(page, at).end()

    def close(self, tags: list[str], within: list[str]) -> None:
        """Close the last open element of these kinds, if none of the other kinds is in between."""
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i].tag in tags:
                del self.open[i:]
                return
            if self.open[i].tag in within:
                return


def weigh(node: Node, menus: bool = False) -> int:
    """Count the letters below each node that are no link, with or without those in menus."""
    node.noise = node.unseen or not menus and bool(NOISE & node.names)
    node.size = 0 if node.noise or node.tag == "a" else sum(len(kid.strip()) if isinstance(kid, str) else weigh(kid, menus) for kid in node.kids)
    return node.size


def main_part(node: Node) -> Node:
    """The smallest part with a name like 'main' or 'article' that has the text."""
    found, wanted, todo = node, node.size * 0.5, [node]
    while todo:
        n = todo.pop()
        if n.size >= wanted:
            if n.names & MAIN:
                found, wanted = n, n.size * 0.9
            todo += [kid for kid in n.kids if isinstance(kid, Node)]
    return found


def squeeze(text: str) -> str:
    return " ".join(HIDDEN.sub("", text).split())


def inside(node: Node | str) -> str:
    """All text below a node, without the noise."""
    if isinstance(node, str) or node.tag == "br":
        return node if isinstance(node, str) else "\n"
    text = "" if node.noise else "".join(map(inside, node.kids))
    if node.tag == "math":
        return re.sub(r"^\{\\(?:display|text)style (.*)\}$", r"\1", node.attrs.get("alttext", "")) or squeeze(text)
    if node.tag == "sup":               # a link up there is a footnote
        text = "" if any(n.tag == "a" for n in node.below()) else squeeze(text)
        return f"^{text}" if re.fullmatch(r"[-+\u2212]?[\dn]+", text) else text
    return f" {text} " if node.tag in BLOCK and node.tag != "pre" else text


def site(url: str) -> str:
    """The part of a host name that belongs to one owner, such as nasa.gov or example.co.uk."""
    names = (urlsplit(url).hostname or "").split(".")
    return ".".join(names[-3 if names[1:] and len(names[-2]) < 4 else -2:])


class Writer:
    """Write a part of a page as blocks of plain text."""

    def __init__(self, base: str, node: Node):
        self.base, self.site = base, site(base)
        self.blocks: list[str] = []
        self.parts: list[str] = []
        self.lead = ""
        self.write(node)
        self.end()

    def end(self, lead: str = "") -> None:
        """Close the paragraph. The next one begins with 'lead'."""
        for part in re.split(r"\n\s*\n", HIDDEN.sub("", "".join(self.parts))):
            text = "\n".join(filter(None, (" ".join(line.split()) for line in part.split("\n"))))
            if text:
                self.blocks.append(self.lead + text)
                self.lead = ""
        self.parts, self.lead = [], lead or self.lead

    def write(self, node: Node | str) -> None:
        if isinstance(node, str):
            self.parts.append(re.sub(r"\s+", " ", node))
        elif node.noise or node.tag in ("br", "math", "sup"):
            self.parts.append(inside(node))
        elif node.tag in ("ul", "ol") and self.menu(node):
            self.end()
        elif node.tag == "a":
            self.parts.append(self.link(node))
        elif node.tag == "pre":
            self.end()
            text = HIDDEN.sub("", inside(node)).expandtabs().rstrip().strip("\n")
            self.blocks += [text] if text else []
        elif node.tag == "table" and self.table(node):
            pass
        else:
            block = node.tag in BLOCK
            if block:
                self.end("- " if node.tag == "li" else "#" * int(node.tag[1]) + " " if re.fullmatch("h[1-6]", node.tag) else "")
            for kid in node.kids:
                self.write(kid)
            if block:
                self.end()
                self.lead = ""

    def link(self, node: Node) -> str:
        """Only a link to another site keeps its address, and a very long one is for tracking."""
        text, where = squeeze(inside(node)), self.away(node)
        if not re.match(r"https?://[^\s()]{1,200}$", where) or re.search(r"[\[\]]|https?://", text):
            return text if re.search(r"\w", text) else ""
        return f"[{text}]({where})" if text else ""

    def away(self, node: Node) -> str:
        """The address of a link that leaves this site. A broken one leads nowhere."""
        try:
            where = urljoin(self.base, node.attrs.get("href", "#"))
            return "" if site(where) == self.site else where
        except ValueError:
            return ""

    def menu(self, node: Node) -> bool:
        """Is this only a list of links to the same site?"""
        links = [n for n in node.below() if n.tag == "a"]
        own = sum(len(squeeze(inside(n))) for n in links if not self.away(n))
        return len(links) > 2 and own > 0.8 * len(squeeze(inside(node)))

    def table(self, node: Node) -> bool:
        """Write a table with all cells of a row in one line. A table that only arranges the page is left to the caller."""
        parts = node.below()
        rows = [[c for c in n.kids if isinstance(c, Node) and c.tag in ("td", "th")] for n in parts if n.tag == "tr"]
        if any(n.tag == "table" for n in parts) or any(len(inside(c)) > SHORT for row in rows for c in row):
            return False
        for n in node.kids:
            if isinstance(n, Node) and n.tag == "caption":
                self.write(n)
        self.end()
        out: list[list[str]] = []
        held: dict[int, tuple[str, int]] = {}           # by column: a cell that reaches into so many rows below
        for row in rows:
            line = {x: text for x, (text, _) in held.items()}
            held, x = {x: (text, more - 1) for x, (text, more) in held.items() if more > 1}, 0
            for cell in row:
                while x in line:
                    x += 1
                wide, high = (min(int(size), 30) if re.fullmatch(r"[1-9]\d{0,3}", size := cell.attrs.get(k, "")) else 1 for k in ("colspan", "rowspan"))
                line[x] = squeeze(inside(cell)).replace("|", "/")
                if high > 1:
                    held[x] = line[x], high - 1
                x += wide
            if any(line.values()):
                out.append([line.get(x, "") for x in range(max(line) + 1)])
        if all(sum(map(bool, line)) == 1 for line in out):
            self.blocks += ["".join(line) for line in out]
        else:
            self.blocks.append("\n".join(f"| {' | '.join(line)} |" for line in out))
        return True


def decode(answer: Answer) -> str:
    """Bytes to text. Valid UTF-8 is UTF-8, whatever the page says."""
    said = answer.charset or (m := re.search(rb"<meta[^>]+charset=[\"' ]*([\w-]+)", answer.data[:4096], re.I)) and m[1].decode() or ""
    for name in ("utf-8-sig", "utf-16" if answer.data[:2] in (b"\xff\xfe", b"\xfe\xff") else said, "cp1252"):
        try:
            page = answer.data.decode(name)
            break
        except (UnicodeError, LookupError):
            continue
    else:
        page = answer.data.decode("cp1252", "replace")
    if len(re.findall("[\x00-\x08\x0e-\x1f]", page)) > len(page) / 100:          # a picture, or a page that is packed in a way that nobody asked for
        raise Unread("a file that is no text")
    return page


def read(answer: Answer, title: str = "") -> tuple[str, str]:
    """The title and the text of a page. 'title' is the one that a database gave. A login page, an error page and an empty page are no source."""
    if answer.data.startswith(b"%PDF-"):
        own, text = pdf(answer.data)
    elif answer.kind in ("text/html", "application/xhtml+xml") or re.match(rb"\s*<(?:!doctype html|html)", answer.data[:200], re.I):
        tree = Tree(decode(answer))
        if weigh(tree.root, True) > 2 * weigh(tree.root):       # the text stands in a menu, or a menu was never closed
            weigh(tree.root, True)
        own, text = squeeze(tree.title), "\n\n".join(Writer(answer.url, main_part(tree.root)).blocks)
        text = re.sub(r"(?m)^(- .*)\n\n(?=- )", r"\1\n", text)
        if len(text) < SHORT and (tree.password or WALL.match(own) or WALL.match(text) or GUARD.search(text)):
            raise Unread(f"a login or an error page: {own[:60]}")
    elif answer.kind.startswith("text/"):
        own, text = "", HIDDEN.sub("", re.sub(r"\r\n?|\f", "\n", decode(answer))).strip("\n")
        text = re.sub(r"(?m)^ *(?:```|~~~).*\n?", "", text)
    else:
        raise Unread(f"a file of the kind {answer.kind}, which is not read")
    if len(text) < 100:
        raise Unread("almost no text. It may need JavaScript, or have only pictures")
    words = set(re.findall(r"[^\W\d_]+", text))         # a word that was cut at the end of a line: "re-" and "lease"
    text = re.sub(r"\b([^\W\d_]+)- ?\n[ \t]*([a-z]+)(\S*) ?", lambda m: f"{m[1]}{'' if m[1] + m[2] in words else '-'}{m[2]}{m[3]}\n", text)
    if len(own.split()) < 2:            # a short paragraph near the top is a title as well
        parts = [part.strip("# \n") for part in re.split(r"\n\s*\n", text[:5000])]
        own = title or own or next((part for part in parts[:4] if "\n" not in part and 0 < len(part) < 120), parts[0].split("\n")[0])
    return squeeze(own)[:200] or "A page without a title", text


def pdf(data: bytes) -> tuple[str, str]:
    try:
        import pypdf
    except ImportError:
        raise Unread("a PDF, and pypdf is not installed") from None
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        text = "\n\n".join(page.extract_text().strip() for page in reader.pages)
        own = str(reader.metadata.title or "") if reader.metadata else ""
    except Exception as error:          # a broken file can raise anything
        raise Unread(f"a PDF that cannot be read: {type(error).__name__}") from None
    return own, "\n".join(" ".join(line.split()) for line in HIDDEN.sub("", text).split("\n")).strip()
