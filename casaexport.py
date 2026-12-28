"""CasaXPS comment lines for what CasaXPS did not write itself (Tk-free).

A CasaXPS fit read from a file is written back as it was read.  A fit the
``.kfit`` or ``.vgp`` reader built has no such lines: :func:`lines_for` makes
them.  Line shapes CasaXPS does not have (``VOIGT``, ``LAG``, ``AV``) are
written as the closest it has (:func:`for_casaxps`), with the originals in
comment lines that :func:`restore` puts back.  eXPoSe Fit does the same
(``xps_fit::casa`` and ``casa_export``), so either app reads the other's files.
"""

from __future__ import annotations

import functools
import json
import math
import os
import re

import casafit
import lineshapes

WRITTEN = "Shape written for CasaXPS : "
FITTED = "Shape as fitted : "
FORMULA = ("VOIGT", "LAG", "AV", "AVP")     # drawn here, unknown to CasaXPS
_GAP = 0.005          # a background this far off (of the data range) is said

_COMP = re.compile(r"^\s*CASA comp \(\*(.*?)\*\) \(\*(.*?)\*\)")
_ELEMENT = re.compile(r"\s*([A-Z][a-z]?)(?=[ \d]|$)")
_MASSES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "assets", "atomic_masses.json")


def _g(v) -> str:
    return f"{float(v):.10g}"


@functools.lru_cache(maxsize=None)
def _masses() -> dict:
    try:
        with open(_MASSES, encoding="utf-8") as fh:
            return json.load(fh)["masses"]
    except (OSError, ValueError, KeyError):
        return {}


def _mass(name) -> float:
    """The atomic mass of the element ``name`` starts with, else 0."""
    m = _ELEMENT.match(str(name or ""))
    return float(_masses().get(m.group(1), 0.0)) if m else 0.0


def _tag(text) -> str:
    """``text`` as it can stand inside a ``(*...*)`` tag."""
    return re.sub(r"[\r\n]+", " ", str(text)).replace("*)", "* )")


def is_foreign(fit) -> bool:
    """A fit with no CasaXPS lines of its own."""
    return bool(fit) and not (fit.block or fit.lines)


def _background(kind) -> str:
    t = str(kind or "").strip().lower()
    if t == "none":
        return "Zero"            # another program's "none" is zero
    if t == "linear":
        return "Linear"
    return "Tougaard" if "tougaard" in t else "Shirley"


def lines_for(fit):
    """``(lines, why)``: the CasaXPS section for ``fit``, or no lines and why
    it cannot be written."""
    unknown = []
    for c in fit.components:
        kind = lineshapes.parse_shape(c.shape)["kind"]
        if kind == "KFUNKNOWN" or lineshapes.check_shape(c.shape):
            unknown.append(c.line if kind == "KFUNKNOWN" and c.line
                           else "a peak with no model named")
    if unknown:
        return [], ("no CasaXPS line shape for "
                    + ", ".join(sorted(set(unknown))))
    out = ["Casa Info Follows", "0", "0", str(len(fit.regions))]
    for reg in fit.regions:
        name = _tag(reg.name)
        mass = _mass(reg.name)
        rsf = reg.rsf or 0.0
        tail = " 0" if not mass else f" {_g(mass)} 0" + (
            f" {_g(rsf)}" if rsf > 0 else "")
        lo, hi = sorted((reg.start_ke, reg.end_ke))
        out.append(
            f"CASA region (*{name}*) (*{_background(reg.background)}*) "
            f"{_g(lo)} {_g(hi)} {_g(rsf)} {max(1, reg.avg)} 0 0 0 0 0 0 "
            f"(*{name}*){tail}")
    out.append(str(len(fit.components)))
    for c in fit.components:
        region = c.region or (fit.regions[0].name if fit.regions else "")
        rsf = c.rsf or 0.0
        line = (
            f"CASA comp (*{_tag(c.name)}*) (*{c.shape}*) "
            f"Area {_g(c.area)} 0 {_g(max(1e9, 10 * c.area))} -1 1 "
            f"MFWHM {_g(c.fwhm)} {_g(min(0.02, c.fwhm))} "
            f"{_g(max(20.0, c.fwhm))} -1 1 "
            f"Position {_g(c.pos_ke)} {_g(c.pos_ke - 50)} {_g(c.pos_ke + 50)} "
            f"-1 1 RSF {_g(rsf)} MASS {_g(_mass(c.name) or _mass(region))} "
            f"INDEX {c.index} (*{_tag(region)}*)")
        if rsf > 0:
            line += f" CONST (**) UNCORRECTEDRSF {_g(rsf)}"
        out.append(line)
    return out, ""


def background_gaps(region, fit, lines) -> list:
    """``[(source type, written type, gap)]`` where the background CasaXPS
    will draw for ``lines`` differs from the one ``fit`` has: by name, or by
    ``gap`` (a fraction of the data range)."""
    if not region.photon_energy:
        return []
    dwell, scans = region.dwell_and_scans()

    def draw(f):
        return casafit.curves(f, region.energy, region.counts,
                              region.photon_energy, dwell, scans)
    out = []
    for old, new in zip(draw(fit), draw(casafit.parse(lines))):
        gap = 0.0
        if old.background is not None and new.background is not None:
            both = [(a, b, y) for a, b, y in
                    zip(old.background, new.background, region.counts)
                    if a == a and b == b]
            if both:
                span = max(y for *_, y in both) - min(y for *_, y in both)
                if span > 0:
                    gap = max(abs(a - b) for a, b, _ in both) / span
        was, now = old.background_type, new.background_type
        same = was.strip().lower() == now.lower() or (
            was.strip().lower() == "none" and now == "Zero")
        if gap > _GAP or not same:
            out.append((was, now, gap))
    return out


# -- line shapes CasaXPS does not have ----------------------------------------

def _exp(v):
    return round(min(max(v, 0.2), 12.0), 4)


def _mix(v):
    return round(min(max(v, 0.0), 100.0), 2)


def _width_n(v):
    return float(round(min(max(v * 100.0, 0.0), 1401.0)))


def _tail_k(v):
    return round(math.exp(min(max(v, -5.0), 6.0)), 4)


_EXPS, _WIDTHS = (0.6, 1.0, 1.6, 2.6), (0.0, 1.0, 2.5, 5.0)
_TAILS = [[m, math.log(k)] for m in (0.0, 30.0, 70.0) for k in (0.5, 2.0, 8.0)]

# family: (shape string from its parameters, starting points, first steps);
# the Gaussian width of an LA is searched in hundreds of its samples
_FAMILIES = {
    "GL": (lambda p: f"GL({_g(_mix(p[0]))})",
           [[m] for m in (0.0, 30.0, 60.0, 100.0)], [15.0]),
    "SGL": (lambda p: f"SGL({_g(_mix(p[0]))})",
            [[m] for m in (0.0, 30.0, 60.0, 100.0)], [15.0]),
    "LA sym": (lambda p: f"LA({_g(_exp(p[0]))},{_g(_exp(p[0]))},"
                         f"{_g(_width_n(p[1]))})",
               [[a, n] for a in _EXPS for n in _WIDTHS], [0.3, 0.8]),
    "LA": (lambda p: f"LA({_g(_exp(p[0]))},{_g(_exp(p[1]))},"
                     f"{_g(_width_n(p[2]))})",
           [[a, b, n] for a in _EXPS for b in _EXPS for n in _WIDTHS],
           [0.3, 0.3, 0.8]),
    # the form of an Avantage exponential tail
    "GLT": (lambda p: f"GL({_g(_mix(p[0]))})T({_g(_tail_k(p[1]))})",
            _TAILS, [15.0, 0.5]),
    "SGLT": (lambda p: f"SGL({_g(_mix(p[0]))})T({_g(_tail_k(p[1]))})",
             _TAILS, [15.0, 0.5]),
}


def _simplex(x0, steps, evals, f):
    """Downhill simplex: the parameters that make ``f`` smallest."""
    n = len(x0)
    pts = []
    for i in range(n + 1):
        x = list(x0)
        if i:
            x[i - 1] += steps[i - 1]
        pts.append((x, f(x)))
    used = len(pts)
    while used < evals:
        pts.sort(key=lambda p: p[1])
        if pts[n][1] - pts[0][1] <= 1e-10 * max(pts[0][1], 1e-12):
            break
        centre = [sum(p[0][k] for p in pts[:n]) / n for k in range(n)]
        worst = pts[n][0]

        def at(t):
            x = [centre[k] + t * (centre[k] - worst[k]) for k in range(n)]
            return x, f(x)
        r = at(1.0)
        used += 1
        if r[1] < pts[0][1]:
            e = at(2.0)
            used += 1
            pts[n] = e if e[1] < r[1] else r
        elif r[1] < pts[n - 1][1]:
            pts[n] = r
        else:
            c = at(0.5 if r[1] < pts[n][1] else -0.5)
            used += 1
            if c[1] < min(r[1], pts[n][1]):
                pts[n] = c
            else:
                best = pts[0][0]
                for i in range(1, n + 1):
                    x = [b + 0.5 * (v - b) for v, b in zip(pts[i][0], best)]
                    pts[i] = (x, f(x))
                    used += 1
    return min(pts, key=lambda p: p[1])


@functools.lru_cache(maxsize=None)
def _closest(shape, fwhm):
    """``(shape, width, area, shift, misfit)`` of the CasaXPS shape closest to
    ``shape``: its width and area as multiples of the original's, its position
    moved by ``shift`` widths, ``misfit`` the largest difference of the curves
    as a fraction of the original's height."""
    import numpy as np
    at = 1000.0
    x = at + fwhm * (np.arange(301) - 150) * 0.04
    target = lineshapes.component_curve(x, shape, at, fwhm, 1.0)
    height = max(float(np.abs(target).max()), 1e-300)
    symmetric = bool(np.all(np.abs(target - target[::-1]) <= 1e-6 * height))
    names = ("GL", "SGL", "LA sym") if symmetric else ("LA", "GLT", "SGLT")
    best = None
    for name in names:
        make, starts, steps = _FAMILIES[name]
        k = len(steps)

        def drawn(p):
            text = make(p[:k])
            width = math.exp(min(max(p[k], -2.0), 2.0))
            shift = min(max(p[k + 1], -1.0), 1.0) if len(p) > k + 1 else 0.0
            y = lineshapes.component_curve(x, text, at + shift * fwhm,
                                           width * fwhm, 1.0)
            yy = float(y @ y)
            area = float(y @ target) / yy if yy > 0 else 0.0
            return text, width, area, shift, y

        def cost(p):
            _, _, area, _, y = drawn(p)
            d = area * y - target
            return float(d @ d) / (height * height)
        free = [0.0] if symmetric else [0.0, 0.0]
        start = min((list(s) + free for s in starts), key=cost)
        step = list(steps) + ([0.15] if symmetric else [0.15, 0.1])
        found = _simplex(start, step, 500, cost)
        # once more from where it stopped: the Gaussian width of a table
        # shape is a whole number of samples
        found = _simplex(found[0], step, 300, cost)
        text, width, area, shift, y = drawn(found[0])
        misfit = float(np.abs(area * y - target).max()) / height
        if best is None or misfit < best[4]:
            best = (text, width, area, shift, misfit)
    return best


def _param_at(tokens, key):
    """Where the five numbers after ``key`` start, or None."""
    if key not in tokens:
        return None
    p = tokens.index(key)
    if p + 5 >= len(tokens):
        return None
    try:
        [float(t) for t in tokens[p + 1:p + 6]]
    except ValueError:
        return None
    return p + 1


def for_casaxps(lines):
    """``(lines, substitutions)``: every ``CASA comp`` line of a shape CasaXPS
    lacks rewritten with the closest it has, the originals appended.  Each
    substitution is ``(name, from, to, misfit, area factor)``.  Lines with
    none come back as they were."""
    comps = []          # (line number, name, shape, numbers start, closest)
    for i, raw in enumerate(lines):
        m = _COMP.match(str(raw))
        if not m:
            continue
        found = None
        sp = lineshapes.parse_shape(m.group(2))
        if sp["kind"] in FORMULA:
            tokens = str(raw)[m.end():].split()
            p = _param_at(tokens, "MFWHM")
            fwhm = float(tokens[p]) if p and float(tokens[p]) > 0 else 1.0
            # only an Avantage tail (per data channel) depends on the width
            per_channel = (sp["kind"] in ("AV", "AVP")
                           and lineshapes._avantage_tail(sp))
            found = (_closest(m.group(2), fwhm if per_channel else 1.0), fwhm)
        comps.append((i, m.group(1), m.group(2), m.end(), found))
    if not any(c[4] for c in comps):
        return list(lines), []
    # (area factor, width factor, position change in eV), in link order
    change = [(c[4][0][2], c[4][0][1], c[4][0][3] * c[4][1]) if c[4]
              else (1.0, 1.0, 0.0) for c in comps]
    out, notes, said = [str(l) for l in lines], [], []
    for i, (at, name, shape, head, found) in enumerate(comps):
        original = str(lines[at])
        tokens = original[head:].split()
        changed = found is not None
        for key, which in (("Area", 0), ("MFWHM", 1), ("Position", 2)):
            p = _param_at(tokens, key)
            if p is None:
                continue
            value, link, x = (float(tokens[p]), float(tokens[p + 3]),
                              float(tokens[p + 4]))
            own = change[i][which]

            def apply(n):
                return n + own if which == 2 else n * own

            def put(k, new, old):
                nonlocal changed
                if abs(new - old) > 1e-12 * max(abs(old), 1.0):
                    tokens[p + k] = _g(new)
                    changed = True
            put(0, apply(value), value)
            if link < 0:
                for k in (1, 2):
                    old = float(tokens[p + k])
                    put(k, apply(old), old)
            elif int(link) < len(change):
                # the tie still has to hold between the substituted values
                to = change[int(link)][which]
                put(4, x + own - to if which == 2 else x * own / to, x)
        if not changed:
            continue
        new_shape = found[0][0] if found else shape
        start = original[:head]
        k = start.rfind(f"(*{shape}*)")
        start = start if k < 0 else f"{start[:k]}(*{new_shape}*)"
        out[at] = f"{start} {' '.join(tokens)}"
        notes += [WRITTEN + out[at], FITTED + original]
        if found:
            said.append((name, shape, new_shape, found[0][4], found[0][2]))
    return out + notes, said


def _same_line(a, b) -> bool:
    """The same line, numbers compared as numbers."""
    a, b = a.split(), b.split()
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x == y:
            continue
        try:
            p, q = float(x), float(y)
        except ValueError:
            return False
        if abs(p - q) > 1e-6 * max(abs(p), 1.0):
            return False
    return True


def restore(lines: list) -> None:
    """Put the original comp lines back where ``lines`` still hold what was
    written for them, and take the pairs out.  A line changed since (refitted
    in CasaXPS) stays, as does one whose shape is not drawn here."""
    pairs, kept, written = [], [], None
    for line in lines:
        text = str(line)
        if text.startswith(WRITTEN):
            written = text[len(WRITTEN):]
        elif text.startswith(FITTED):
            if written is not None:
                pairs.append((written, text[len(FITTED):]))
            written = None
        else:
            kept.append(line)
    done = set()
    for w, f in pairs:
        m = _COMP.match(f)
        if not m or lineshapes.parse_shape(m.group(2))["kind"] not in FORMULA:
            continue
        for i, line in enumerate(kept):
            if i not in done and _same_line(str(line), w):
                kept[i] = f
                done.add(i)
                break
    lines[:] = kept


def export_notes(written, lost, gaps, shapes) -> list:
    """What to tell the user after a VAMAS export: ``written`` foreign fits
    put in, ``lost`` ``(spectrum, why)`` left out, ``gaps`` ``{(from, to):
    gap}`` of backgrounds, ``shapes`` the substitutions of :func:`for_casaxps`.
    """
    notes = []
    if written:
        notes.append(
            f"{written} fit{'' if written == 1 else 's'} from KherveFitting or "
            f"Avantage {'was' if written == 1 else 'were'} written as "
            f"{'a CasaXPS fit' if written == 1 else 'CasaXPS fits'} (CasaXPS "
            "quantifies them with the RSFs alone; the other program's energy "
            "terms are not kept).")
    if gaps:
        said = "; ".join(
            f"{a if a.lower() == b.lower() else f'{a} as {b}'} (up to "
            f"{100 * gap:.1f} % of the data range apart)"
            for (a, b), gap in gaps.items())
        notes.append("The background is worked out again as CasaXPS would, "
                     f"not copied: {said}. Check those fits there.")
    if shapes:
        worst = {}
        for _name, was, now, misfit, _area in shapes:
            worst[(was, now)] = max(misfit, worst.get((was, now), 0.0))
        said = "; ".join(f"{a} as {b} (within {100 * m:.1f} % of the peak "
                         "height)" for (a, b), m in worst.items())
        notes.append("Line shapes CasaXPS does not have were written as the "
                     f"closest it has: {said}. SpectraDeck and eXPoSe Fit "
                     "read the originals back.")
    if lost:
        said = ", ".join(f"{name} ({why})" for name, why in lost)
        notes.append(f"Not written (a VAMAS file cannot hold these fits): "
                     f"{said}.")
    return notes
