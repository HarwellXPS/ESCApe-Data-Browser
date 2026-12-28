"""Plain-character names in a written VAMAS file (Tk-free).

CasaXPS and KherveFitting read a VAMAS file in the computer's own code page, so
a name such as π–π* or Ti³⁺ cannot be written as it is: the file holds it
spelled out (pi-pi*, Ti3+), and each block (and the header) keeps what was
typed in pairs of comment lines, which reading puts back.  A value another
program has changed no longer matches its pair and stays as that program wrote
it.  eXPoSe Fit writes and reads the same pairs.
"""

import re

SPELLED = "Spelled for other programs : "
TYPED = "As typed here : "

_TAG = re.compile(r"\(\*(.*?)\*\)")     # CasaXPS's name tags, (*name*)
_ESCAPE = re.compile(r"\\u\{([0-9a-fA-F]+)\}|\\\\")

_GREEK = ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu "
          "nu xi omicron pi rho sigma sigma tau upsilon phi chi psi omega"
          ).split()

_PLAIN = {}
for _to, _chars in (
        ("0", "⁰₀"), ("1", "¹₁"), ("2", "²₂"), ("3", "³₃"), ("4", "⁴₄"),
        ("5", "⁵₅"), ("6", "⁶₆"), ("7", "⁷₇"), ("8", "⁸₈"), ("9", "⁹₉"),
        ("+", "⁺₊"), ("-", "⁻₋‐‑‒–—―−"), ("n", "ⁿ"), ("x", "ₓ×"),
        ("(", "⁽₍"), (")", "⁾₎"), ("deg", "°"), ("A", "ÅÀÁÂÃÄÅ"),
        ("+/-", "±"), ("/", "÷"), (".", "·•⋅"), ("'", "‘’‚′"),
        ('"', "“”„″«»"), ("...", "…"), ("->", "→"), ("<-", "←"), ("<->", "↔"),
        ("~", "≈"), ("<=", "≤"), (">=", "≥"), ("!=", "≠"), ("sqrt", "√"),
        ("inf", "∞"), ("(c)", "©"), ("(r)", "®"),
        (" ", "\u00a0\u2009\u202f"), ("AE", "Æ"), ("C", "Ç"), ("E", "ÈÉÊË"),
        ("I", "ÌÍÎÏ"), ("N", "Ñ"), ("O", "ÒÓÔÕÖØ"), ("U", "ÙÚÛÜ"),
        ("Y", "Ý"), ("ss", "ß"), ("a", "àáâãäå"), ("ae", "æ"), ("c", "ç"),
        ("e", "èéêë"), ("i", "ìíîï"), ("n", "ñ"), ("o", "òóôõöø"),
        ("u", "ùúûüµ"), ("y", "ýÿ"), ("OE", "Œ"), ("oe", "œ"),
        ("theta", "ϑ"), ("phi", "ϕ"), ("epsilon", "ϵ")):
    for _c in _chars:
        _PLAIN[_c] = _to
for _i, _name in enumerate(_GREEK):
    _PLAIN[chr(0x3B1 + _i)] = _name
    if 0x391 + _i != 0x3A2:
        _PLAIN[chr(0x391 + _i)] = _name.capitalize()


def spell(text: str) -> str:
    """``text`` in ASCII."""
    if text.isascii():
        return text
    out = []
    for i, c in enumerate(text):
        nxt = text[i + 1:i + 2]
        if c.isascii():
            out.append(c)
        elif c == "μ" and nxt and nxt in "msAglLV":      # micro
            out.append("u")
        elif (c == "·" and out and out[-1].endswith(" ") and nxt == " "):
            out.append("-")     # a spaced middle dot separates
        else:
            out.append(_PLAIN.get(c) or "U+%04X" % ord(c))
    return "".join(out)


def _escape(text):
    return "".join("\\\\" if c == "\\" else c if c.isascii()
                   else "\\u{%x}" % ord(c) for c in text)


def _unescape(text):
    return _ESCAPE.sub(
        lambda m: "\\" if m.group(1) is None else chr(int(m.group(1), 16)),
        text)


def spell_stretch(lines: list, start: int, end: int, count: int) -> None:
    """Spell out ``lines[start:end]`` and record what was typed at the end of
    their comment, whose line count is ``lines[count]``."""
    typed, plain = {}, set()      # as written -> as typed (None: ambiguous)
    for i in range(start, end):
        if i == count:
            continue
        line = str(lines[i])
        for v in (_TAG.findall(line) or [line]):
            v = v.strip()
            if not v:
                continue
            if v.isascii():
                plain.add(v)
            else:
                written = spell(v).strip()
                if typed.setdefault(written, v) != v:
                    typed[written] = None
        if not line.isascii():
            lines[i] = spell(line)
    pairs = []
    for written, was in sorted(typed.items()):
        if written and was is not None and written not in plain:
            pairs += [SPELLED + written, TYPED + _escape(was)]
    if pairs:
        n = int(lines[count])
        at = min(count + 1 + n, len(lines))
        lines[count] = str(n + len(pairs))
        lines[at:at] = pairs


def restore(comments: list, fields: dict = None, keys=()) -> None:
    """Put back what was typed: take the pairs out of ``comments``, then
    restore each comment line, name tag and ``fields[key]`` that still reads as
    it was written."""
    typed, i = {}, 0
    while i + 1 < len(comments):
        written, was = comments[i].strip(), comments[i + 1].strip()
        if written.startswith(SPELLED.strip()) and was.startswith(TYPED.strip()):
            typed[written[len(SPELLED.strip()):].strip()] = _unescape(
                was[len(TYPED.strip()):].strip())
            del comments[i:i + 2]
        else:
            i += 1
    if not typed:
        return

    def tag(m):
        return "(*%s*)" % typed.get(m.group(1).strip(), m.group(1))

    for i, line in enumerate(comments):
        if line.strip() in typed:
            comments[i] = line.replace(line.strip(), typed[line.strip()])
        elif "(*" in line:
            comments[i] = _TAG.sub(tag, line)
    for key in keys:
        value = str(fields.get(key, "")).strip()
        if value in typed:
            fields[key] = typed[value]
