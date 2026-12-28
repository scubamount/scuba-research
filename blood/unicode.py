"""Write unicode.blood: what Python knows about characters. Only needed for a new version of Unicode.

python3 blood/unicode.py > blood/unicode.blood
"""

import sys
import unicodedata

ALL = [chr(n) for n in range(0x80, 0x110000)]


def ranges(test) -> list[int]:
    """First and last of each run of characters with this property, in one flat list."""
    out: list[int] = []
    for c in ALL:
        if test(c):
            if out and out[-1] == ord(c) - 1:
                out[-1] += 1
            else:
                out += [ord(c), ord(c)]
    return out


def table(name: str, what: str, numbers: list[int], kind: str = "u32") -> None:
    print(f"// {what}\npriv const {name}: [{kind}; {len(numbers)}] = [")
    line = "   "
    for n in numbers:
        if len(line) > 130:
            print(line)
            line = "   "
        line += f" {n},"
    print(f"{line}\n]\n")


def plain(c: str) -> str:
    return "".join(
        x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)
    )


def main() -> None:
    print(
        f"namespace research\n\n// Made by unicode.py from Python {sys.version.split()[0]} with Unicode {unicodedata.unidata_version}. Do not edit.\n"
    )
    digits = [ord(c) for c in ALL if c.isdecimal() and unicodedata.digit(c) == 0]
    table("DIGITS", "The zeros. The other nine digits follow each of them.", digits)
    table(
        "WORDS",
        "Letters and numbers, as in \\w. First and last of each run, as in all tables of runs.",
        ranges(str.isalnum),
    )
    lower = [
        (ord(c), ord(c.lower())) for c in ALL if len(c.lower()) == 1 and c.lower() != c
    ]
    assert [c for c in ALL if len(c.lower()) > 1] == ["\u0130"]
    table(
        "LOWER",
        "A character and its small letter. U+0130 has two and stands in the code.",
        [n for pair in lower for n in pair],
    )
    ignored = [
        c
        for c in ALL
        if ("A\u03a3" + c + "A").lower()[1] == "\u03c3"
        and ("A\u03a3" + c).lower()[1] == "\u03c2"
    ]
    table(
        "IGNORED",
        "Runs of characters that a sigma at the end of a word does not see.",
        ranges(set(ignored).__contains__),
    )
    table(
        "CASED",
        "Runs of the letters that it does see.",
        ranges(lambda c: ("A\u03a3" + c).lower()[1] == "\u03c3"),
    )
    table(
        "HIDDEN",
        "Runs of characters that repr() writes as a number.",
        ranges(lambda c: not c.isprintable()),
    )
    table(
        "ACCENTS",
        "Runs of accents and other marks that go with a letter.",
        ranges(unicodedata.combining),
    )
    parts = {
        ord(c): plain(c)
        for c in ALL
        if plain(c) not in ("", c) and not "\uac00" <= c <= "\ud7a3"
    }
    places, text = [0], ""
    for part in parts.values():
        text += part
        places.append(len(text))
    table(
        "PARTS",
        "Characters that fall into simpler ones (NFKD, without the marks).",
        list(parts),
    )
    table("PARTS_AT", "Where the simpler ones of each begin.", places)
    table("PARTS_TEXT", "The simpler ones.", [ord(c) for c in text])


if __name__ == "__main__":
    main()
