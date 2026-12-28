r"""CasaXPS fits carried in VAMAS block comments: reading them, reconstructing
the curves and writing them back.

CasaXPS stores a fit in the block comment as lines like::

    Calib M = 455.59 A = 458.6 BE ADD
    CASA region (*Ti 2p*) (*Shirley*) 1019.03 1034.88 2.001 1 ... (*Ti 2p*) 47.88
    8
    CASA comp (*Ti 2p3/2 Ti(IV)*) (*GL(30)*) Area 3394.1 0.001 1e7 -1 1 MFWHM 1.27 ...
        Position 1028.11 1014.59 1034.69 -1 1 RSF 2.001 MASS 47.88 INDEX -1 (*Ti 2p*)

Region limits and component positions are **kinetic energies**. Which frame
they are in depends on the ``Calib`` line that shifted the spectrum: the
spectrum's own abscissa is never shifted, the ``Calib`` lines (assigned -
measured, summed) give the offset. Without the ``Regions`` / ``Comps`` flags
the limits / positions are in the *calibrated* frame, so a component sits at
raw KE ``position + shift`` and at binding energy ``hv - position - shift``.
With ``Calib M = 281.88 A = 284.8 Regions Comps BE ADD`` CasaXPS moved the
regions and components together with the spectrum, so they are already raw
KE. Intensities are counts per second: the file's counts divided by
dwell x scans. (All checked against real CasaXPS files: see
``tests/test_casafit.py``.)

Because the positions are anchored in KE, moving a spectrum's binding-energy
axis (the app's calibration, which moves the photon energy with it) moves the
fit with it and needs no adjustment.

The dataclasses hold the parsed numbers and the original ``lines``, which are
what is written back to VAMAS (unchanged, so CasaXPS reopens its own fit).
numpy is needed for ``curves``; parsing is plain Python.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import lineshapes

_TAG = re.compile(r"\(\*(.*?)\*\)")
_NUM = re.compile(r"^-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?$")
_CALIB = re.compile(
    r"^Calib\s+M\s*=\s*([-\d.eE+]+)\s+A\s*=\s*([-\d.eE+]+)(.*)$")


@dataclass
class FitRegion:
    name: str
    background: str = "Shirley"
    start_ke: float = 0.0            # KE as stored (see Fit.shift_of_regions)
    end_ke: float = 0.0
    rsf: float = 1.0
    avg: int = 1                     # end-point averaging width (points)
    mass: float = 0.0
    params: tuple = ()               # the six numbers after the averaging
                                     # width (background parameters)
    line: str = ""
    known_background: tuple | None = None   # a background curve the file
        # already computed (e.g. KherveFitting's own "Bkg Y"), same order
        # and units as the spectrum's own counts -- when set, curves() uses
        # it directly instead of computing one from `background`/`params`
    csv_curves: "CsvCurves | None" = None   # literal curves matched from a
        # CasaXPS ASCII export (casacsv.py) -- independent of known_background,
        # only used when curves() is called with prefer_csv=True
    note: str = ""                   # a caveat about how this region's
        # background is drawn (an Avantage "Smart" background drawn as
        # Shirley), added to Curves.notes
    casa: bool = False               # read from a ``CASA region`` line, so its
        # background follows CasaXPS's own end-level window and "None" type
        # (lineshapes.background(ctx=)); regions built by other readers (an
        # Avantage project, KherveFitting) keep their own conventions


@dataclass
class FitComponent:
    name: str
    shape: str = "GL(30)"
    area: float = 0.0                # counts/s x eV
    fwhm: float = 1.0                # eV
    pos_ke: float = 0.0              # KE as stored (see Fit.shift_of_comps)
    rsf: float = 1.0
    mass: float = 0.0
    index: int = -1                  # INDEX: chemical-state group (>= 0)
    group: str = ""                  # the group's tag, e.g. "Metal"
    region: str = ""                 # name of the region it belongs to
    line: str = ""
    area_p: float | None = None      # the source's own area (Avantage's Area
                                     # (P)), which a quantification uses in
                                     # place of ``area`` (the drawn shape's)
    tx: float | None = None          # the transmission function at the peak
                                     # (Avantage's TXFN column) a quantification
                                     # divides by; None = none
    mfp: str = ""                    # "tpp2m": a quantification also divides
                                     # by the TPP-2M mean free path at the
                                     # peak's KE (Avantage's ALTHERMO1)
    ecsf: float = 0.0                # exponent of the kinetic-energy term a
                                     # quantification divides by (Avantage's
                                     # library ECSF, 0.6 for ALTHERMO1; 0 = none)


@dataclass
class Fit:
    regions: list = field(default_factory=list)
    components: list = field(default_factory=list)
    calib_shift: float = 0.0         # eV added to BE by the Calib lines
    region_shift: float | None = None   # part of it the region limits are
    comp_shift: float | None = None     # / component positions do NOT include
                                        # (None: all of calib_shift)
    lines: list = field(default_factory=list)   # the CASA/Calib lines, as read
    block: list = field(default_factory=list)   # the whole CasaXPS section of
                                                # the comment, verbatim

    def is_empty(self) -> bool:
        return not (self.regions or self.components)

    def shift_of_regions(self) -> float:
        """eV to add to a stored region limit to get the raw kinetic energy."""
        if self.region_shift is None:
            return self.calib_shift
        return self.region_shift

    def shift_of_comps(self) -> float:
        """eV to add to a stored component position to get the raw KE."""
        if self.comp_shift is None:
            return self.calib_shift
        return self.comp_shift

    def region_components(self, region):
        """Components of a region (all of them when the file has just one
        region or the comp lines name none)."""
        mine = [c for c in self.components if c.region == region.name]
        if mine or len(self.regions) != 1:
            return mine
        return list(self.components)

    def group_of(self, comp):
        """Colour/legend group key: components sharing an INDEX >= 0 are one
        chemical state; others stand alone."""
        return f"i{comp.index}" if comp.index >= 0 else f"c{id(comp)}"


def colour_slots(indexes, n):
    """Palette slot (``0 <= slot < n``) of each component of ONE region, from
    their CasaXPS INDEX numbers in order. Stateless, so the same INDEX has the
    same colour in every region, file, page and theme (the slot is resolved
    against the palette at draw time): INDEX >= 0 takes ``index % n``; the
    k-th ungrouped (INDEX < 0) component takes the k-th slot that no INDEX
    group of this region uses (every slot when none is free), wrapping. Two
    components sharing an INDEX share a colour on purpose. Mirrored by
    ``V.fitSlots`` in viewer.js (``tests/test_htmlbrowser.py`` /
    ``viewer_test.js`` compare them)."""
    if n < 1:
        return [0] * len(indexes)
    used = {int(i) % n for i in indexes if i is not None and i >= 0}
    free = [s for s in range(n) if s not in used] or list(range(n))
    out, k = [], 0
    for i in indexes:
        if i is not None and i >= 0:
            out.append(int(i) % n)
        else:
            out.append(free[k % len(free)])
            k += 1
    return out


def state_name(comp, region):
    """Legend name of a component's chemical state: the group's own tag unless
    that is empty or only CasaXPS's label for the region, then the component's
    own name. The same rule as ``quant.state_of`` (a test compares them)."""
    grp = (comp.group or "").strip()
    if comp.index >= 0 and grp and grp.lower() != (region or "").strip().lower():
        return grp
    return (comp.name or "").strip()


def state_keys(indexes):
    """Key of each component's chemical state within one region: components
    sharing an INDEX >= 0 share a key (one legend entry, one colour); an
    ungrouped component is its own state, told apart by its position."""
    return [("i", int(i)) if i is not None and i >= 0 else ("c", p)
            for p, i in enumerate(indexes)]


def _add_values(a, b):
    """Element-wise sum of two curves; NaN (outside the fit region) is
    missing data, so it only stays NaN where both are."""
    return [y if x != x else x if y != y else x + y for x, y in zip(a, b)]


def drawn_components(cv, ncolours, merge=False):
    """What to draw for the components of one fit region (``Curves``): one
    entry per component, or -- with ``merge`` -- one per chemical state, the
    members of an INDEX >= 0 group summed into a single curve (just the
    outline of the group's shape). Display only: the areas, the quantification
    and the exports keep every component. Each entry is ``{"key", "name",
    "slot", "first_comp", "members", "values"}`` in first-appearance order,
    ``values`` the peak-only counts (the background is added by the caller,
    as for any component). An ungrouped component (INDEX < 0) is never merged;
    nor is a group of one (its values are copied unchanged)."""
    region = (cv.region or "").strip()
    idxs = [c.index for c, _v in cv.components]
    slots = colour_slots(idxs, ncolours)
    keys = state_keys(idxs)
    out, at = [], {}
    for (comp, vals), slot, key in zip(cv.components, slots, keys):
        if merge and key[0] == "i" and key in at:
            e = out[at[key]]
            e["members"].append(comp)
            e["values"] = _add_values(e["values"], vals)
            continue
        at[key] = len(out)
        out.append({"key": key, "name": state_name(comp, region),
                    "slot": slot, "first_comp": comp, "members": [comp],
                    "values": list(vals)})
    return out


def region_windows(fit, hv):
    """``[(be, name)]`` for a Fit's own named regions (CasaXPS's Regions
    tool), whether or not each has fitted components -- the file's own
    recorded core-level names and positions, not a guessed line-energy
    table. ``name`` is the raw CasaXPS region name; the caller applies any
    display cleanup (e.g. ``readers.base.canon_region_name``)."""
    if not fit or not fit.regions or not hv:
        return []
    shift = fit.shift_of_regions()
    out = [(hv - ((reg.start_ke + reg.end_ke) / 2.0 + shift), reg.name)
           for reg in fit.regions]
    return sorted(out)


def _floats(text):
    return [float(t) for t in text.split() if _NUM.match(t)]


def _region(line):
    m = re.match(r"^CASA region \(\*(.*?)\*\) \(\*(.*?)\*\)\s*(.*)$", line)
    if not m:
        return None
    body = m.group(3)
    nums = _floats(_TAG.sub(" ", body))
    if len(nums) < 2:
        return None
    tail = _floats(body.rsplit("*)", 1)[-1])        # after the last tag: mass
    return FitRegion(
        name=m.group(1), background=m.group(2),
        start_ke=min(nums[0], nums[1]), end_ke=max(nums[0], nums[1]),
        rsf=nums[2] if len(nums) > 2 else 1.0,
        avg=int(nums[3]) if len(nums) > 3 and 0 < nums[3] < 50 else 1,
        mass=tail[0] if tail else 0.0, params=tuple(nums[4:10]), line=line,
        casa=True)


def _comp(line, region_name):
    m = re.match(r"^CASA comp \(\*(.*?)\*\) \(\*(.*?)\*\)\s*(.*)$", line)
    if not m:
        return None
    rest = m.group(3)

    def num(key, default=None):
        r = re.search(r"\b" + key + r"\s+(-?[\d.]+(?:[eE][-+]?\d+)?)", rest)
        return float(r.group(1)) if r else default
    area, fwhm, pos = num("Area"), num("MFWHM"), num("Position")
    if area is None or pos is None:
        return None
    idx = re.search(r"\bINDEX\s+(-?\d+)\s*(?:\(\*(.*?)\*\))?", rest)
    return FitComponent(
        name=m.group(1), shape=m.group(2), area=area,
        fwhm=fwhm if fwhm else 1.0, pos_ke=pos, rsf=num("RSF", 1.0),
        mass=num("MASS", 0.0), index=int(idx.group(1)) if idx else -1,
        group=(idx.group(2) or "") if idx else "", region=region_name,
        line=line)


@dataclass
class Calib:
    """The charge correction CasaXPS recorded in a block comment.

    ``shift`` (eV) is added to the binding energies (assigned - measured,
    summed over the block's ``Calib`` lines). A line that carries the
    ``Regions`` / ``Comps`` flags moved the fit regions / components together
    with the spectrum, so those are stored in the raw frame and that line
    does not count towards ``region_shift`` / ``comp_shift``."""
    measured: float
    assigned: float
    shift: float
    region_shift: float
    comp_shift: float
    lines: list = field(default_factory=list)


def calibration(comment_lines):
    """The :class:`Calib` in a block comment (fit or no fit), or None. Lines
    look like ``Calib M = 281.7289 A = 282 BE ADD`` (some files end in just
    ``BE`` or ``ADD``)."""
    first = None
    lines, total, reg, comp = [], 0.0, 0.0, 0.0
    for raw in comment_lines or ():
        line = str(raw).strip()
        cm = _CALIB.match(line)
        if not cm:
            continue
        m, a = float(cm.group(1)), float(cm.group(2))
        flags = {w.upper() for w in cm.group(3).split()}
        d = a - m
        total += d
        reg += 0.0 if "REGIONS" in flags else d
        comp += 0.0 if "COMPS" in flags else d
        first = m if first is None else first
        lines.append(line)
    if not lines:
        return None
    return Calib(measured=first, assigned=first + total, shift=total,
                 region_shift=reg, comp_shift=comp, lines=lines)


def calib_line(measured, assigned) -> str:
    """A ``Calib`` line for a shift the file did not carry itself; the
    ``Regions Comps`` flags say any fit in the block is already in the raw
    frame."""
    return (f"Calib M = {float(measured):.10g} A = {float(assigned):.10g} "
            "Regions Comps BE ADD")


# a limit on a data point can come back a rounding error inside it once moved
# there and back, and CasaXPS's rule for a region's points (_casa_positions)
# would then drop that point; written this much wider it cannot
_WIDEN = 1e-5

_STEPS = ("step up", "edge up", "fixed step up",
          "step down", "edge down", "fixed step down")

_FIT_LINE = re.compile(
    r"^(\s*CASA (region|comp) \(\*.*?\*\) \(\*(.*?)\*\))(.*)$")


def _moved(line, region, comp):
    """A ``CASA region`` / ``CASA comp`` line with its kinetic energies moved
    by ``region`` / ``comp`` eV (any other line as it is): a region's two
    limits and a step background's position, a component's position and its
    limits. A linked position's offset is a difference and does not move."""
    m = _FIT_LINE.match(line)
    if not m:
        return line
    rest = m.group(4)
    tokens = list(re.finditer(r"\S+", rest))

    def num(i):
        try:
            return float(tokens[i].group())
        except (IndexError, ValueError):
            return None

    shift = {}
    if m.group(2) == "region":
        lo, hi = num(0), num(1)
        if lo is None or hi is None:
            return line
        apart = _WIDEN if lo <= hi else -_WIDEN
        shift = {0: region - apart, 1: region + apart}
        if m.group(3).strip().lower() in _STEPS:
            shift[7] = region       # the fourth number after the averaging
    else:
        words = [t.group() for t in tokens]
        if "Position" not in words:
            return line
        p = words.index("Position")
        v, lo, hi, link = (num(p + i) for i in (1, 2, 3, 4))
        shift = {p + 1: comp}
        if (link is not None and link < 0) or (
                None not in (v, lo, hi) and lo < hi and lo <= v <= hi):
            shift[p + 2] = shift[p + 3] = comp
    out, done = [m.group(1)], 0
    for i, t in enumerate(tokens):
        if i in shift and num(i) is not None:
            out += [rest[done:t.start()], f"{num(i) + shift[i]:.12g}"]
            done = t.end()
    return "".join(out) + rest[done:]


def add_calib(comment, line) -> list:
    """``comment`` (a fit's section, or nothing) with the ``Calib`` line
    ``line`` where CasaXPS reads it: inside the section, after its count of
    such lines."""
    if not comment:
        return ["Casa Info Follows", "1", line, "0", "0", "0"]
    if (len(comment) > 1
            and comment[0].strip().lower().startswith("casa info follows")
            and comment[1].strip().isdigit()):
        return [comment[0], "1", line, *comment[2:]]
    return [line, *comment]


def plain_calib(comment, measured=None, assigned=None) -> list:
    """``comment`` with its charge correction as the one plain ``Calib`` line
    (no ``Regions`` / ``Comps``), the fit's energies in the corrected frame as
    such a line says: CasaXPS reads either form, KherveFitting applies only
    the plain one. ``measured`` / ``assigned`` set the correction to write (the
    app's own calibration); without them the comment keeps its own, and one
    that already is so, or has no ``Calib``, comes back unchanged."""
    cal = calibration(comment)
    if assigned is None:
        if cal is None:
            return list(comment)
        measured, assigned = cal.measured, cal.assigned
    shift = assigned - measured
    found = [i for i, raw in enumerate(comment)
             if _CALIB.match(str(raw).strip())]
    line = f"Calib M = {measured:.10g} A = {assigned:.10g} BE ADD"
    # how far the stored numbers are from the frame the new line says
    region = (cal.region_shift if cal else 0.0) - shift
    comp = (cal.comp_shift if cal else 0.0) - shift
    out = [str(x) for x in comment]
    if abs(region) > 1e-9 or abs(comp) > 1e-9:
        out = [_moved(x, region, comp) for x in out]
    elif len(found) == 1:
        flags = _CALIB.match(out[found[0]].strip()).group(3).upper().split()
        if (not {"REGIONS", "COMPS"} & set(flags)
                and abs(cal.measured - measured) < 1e-6):
            return out
    if not found:
        return add_calib(out, line)
    at = found[0]
    out[at] = line
    for i in reversed(found[1:]):
        del out[i]
    # CasaXPS counts the lines: a section with the wrong count is not read
    if (at >= 2 and out[at - 2].strip().lower().startswith("casa info follows")
            and out[at - 1].strip().isdigit()):
        out[at - 1] = "1"
    return out


def _fix_region_attribution(fit):
    """Correct a component's ``region`` when a file lists all its ``CASA
    region`` lines before any of their ``CASA comp`` lines (rather than
    interleaving region/its own comps), which leaves every component
    attributed to whichever region line came last (see ``parse``'s
    ``current`` tracking) -- confirmed on a real file whose combined
    "S2p B1s Scan" lists both the ``S 2p`` and ``P 2s`` region lines back to
    back, then all 9 components: every one of them parsed as ``P 2s``,
    leaving ``S 2p`` with none. Reassigns a component to whichever *other*
    region's ``[start_ke, end_ke]`` window actually contains its own
    ``pos_ke``, but only when exactly one other region qualifies -- a
    component already inside its assigned region's window is untouched, and
    one that fits nowhere or into more than one window (overlapping
    regions) is left exactly as parsed rather than guessed."""
    by_name = {r.name: r for r in fit.regions}
    for comp in fit.components:
        cur = by_name.get(comp.region)
        if cur is not None and cur.start_ke <= comp.pos_ke <= cur.end_ke:
            continue
        hits = [r for r in fit.regions
                if r.start_ke <= comp.pos_ke <= r.end_ke]
        if len(hits) == 1:
            comp.region = hits[0].name


def parse(comment_lines):
    """The fit held in a block comment, or None when it has none."""
    fit = Fit()
    cal = calibration(comment_lines)
    if cal is not None:
        fit.calib_shift = cal.shift
        fit.region_shift, fit.comp_shift = cal.region_shift, cal.comp_shift
    current = ""
    for raw in comment_lines or ():
        line = raw.strip()
        if _CALIB.match(line):
            fit.lines.append(line)
            continue
        if line.startswith("CASA region"):
            reg = _region(line)
            if reg:
                fit.regions.append(reg)
                fit.lines.append(line)
                current = reg.name
            continue
        if line.startswith("CASA comp"):
            comp = _comp(line, current)
            if comp:
                fit.components.append(comp)
                fit.lines.append(line)
            continue
        if fit.lines and fit.lines[-1].startswith("CASA region") \
                and re.fullmatch(r"\d+", line):
            fit.lines.append(line)                  # the comp count line
    if len(fit.regions) > 1:
        _fix_region_attribution(fit)
    if fit.is_empty():
        return None
    fit.block = _casa_block(comment_lines, fit.lines)
    return fit


def _casa_block(comment_lines, casa_lines):
    """The stretch of the comment from CasaXPS's "Casa Info Follows" header
    (or, without it, the first Calib/CASA line) to its last CASA line, exactly
    as read: CasaXPS's own count lines sit in it, and writing it back
    unchanged is what lets CasaXPS reopen its own fit."""
    lines = [str(l).rstrip("\r\n") for l in comment_lines]
    stripped = [l.strip() for l in lines]
    first_casa = next((i for i, l in enumerate(stripped)
                       if l in casa_lines), None)
    last_casa = max((i for i, l in enumerate(stripped) if l in casa_lines),
                    default=None)
    if first_casa is None:
        return list(casa_lines)
    start = first_casa
    for i in range(first_casa, -1, -1):
        if stripped[i].lower().startswith("casa info follows"):
            start = i
            break
    return lines[start:last_casa + 1]


def to_lines(fit) -> list:
    """The comment lines that carry ``fit`` (as read, ready to be written)."""
    if not fit:
        return []
    return list(fit.block or fit.lines)


# -- reconstruction ----------------------------------------------------------------
@dataclass
class Curves:
    """A region's reconstructed fit on the spectrum's own points (same order
    as the region's energies; NaN outside the fit region), in the units of
    the spectrum's counts."""
    region: str
    background_type: str
    background: list | None
    components: list                # [(FitComponent, values)]
    envelope: list | None           # None when the background is not known
    approximate: bool               # LA / LF, or a tail-modified GL / SGL,
                                    # are reconstructions
    scale_known: bool               # False: dwell / scans unknown (CPS shown)
    residual_rms: float | None = None   # rms(data - envelope) / data range
    chi2_red: float | None = None   # Poisson-weighted reduced chi-square
                                    # (None when dwell/scans are unknown, so
                                    # there are no true counts to weight by)
    residual_sd: float | None = None    # CasaXPS's "Residual StDev",
                                    # sqrt(mean(((d - e) / sqrt(d))^2)) over
                                    # the region's points, d the counts (None
                                    # as for chi2_red)
    background_known: bool = True   # False: this background type is not
                                    # reproduced (components only)
    fit_region: object = None       # the FitRegion these curves belong to
    notes: list = field(default_factory=list)   # components left out of the
                                    # envelope for an invalid lineshape


@dataclass
class CsvCurves:
    """Literal curves read from a CasaXPS ASCII export ("Export All to
    ASCII"), matched onto one FitRegion by ``casacsv.match_to_regions`` /
    ``casacsv.apply_matches``. ``ke`` is ascending kinetic energy; every curve
    is counts/s (CPS), matching this module's own internal working scale --
    ``curves()`` interpolates them onto its own ``kx`` and then applies the
    usual dwell x scans conversion back to the spectrum's raw-counts display
    using the ALREADY-OPEN region's own dwell/scans, never anything from the
    CSV (which, in its "rows" export layout, may not carry dwell/hv at all).
    ``components`` is ``((FitComponent, values_cps), ...)``, aligned 1:1 with
    ``fit.region_components(reg)`` at match time; CasaXPS's own per-component
    export column has the background added in, already subtracted out here so
    these are peak-only curves like ``lineshapes.component_curve``'s output."""
    ke: tuple
    background: tuple | None
    components: tuple
    envelope: tuple | None
    source: str = ""


DUPLICATE_OVERLAP = 0.25     # share of the narrower window that makes two
                             # same-name regions duplicates, not neighbours
SEGMENT_GAP = 0.25           # eV: same-name regions this close are one
                             # segmented background


def _overlap(a, b):
    """eV the two regions' windows share (0 when apart)."""
    return max(0.0, min(a.end_ke, b.end_ke) - max(a.start_ke, b.start_ke))


def distinct_regions(regions):
    """The regions to draw: of several overlapping regions that share a name
    (CasaXPS keeps the earlier ones when a wider one is added, and the
    components name only the region's label) only the widest is kept. Windows
    that merely touch or share a sliver are neighbouring segments of one
    background (CasaXPS's several regions on one spectrum), not duplicates:
    both are kept (``segment_groups`` joins them)."""
    keep = []
    for reg in sorted(regions, key=lambda g: g.start_ke - g.end_ke):
        width = reg.end_ke - reg.start_ke
        dup = False
        for k in keep:
            if k.name != reg.name:
                continue
            narrow = min(width, k.end_ke - k.start_ke)
            if narrow > 0 and _overlap(reg, k) > DUPLICATE_OVERLAP * narrow:
                dup = True
                break
            if narrow <= 0 and reg.start_ke < k.end_ke                     and k.start_ke < reg.end_ke:
                dup = True
                break
        if not dup:
            keep.append(reg)
    return [g for g in regions if any(g is k for k in keep)]


def segment_groups(regions):
    """``distinct_regions`` chained into groups: same-name regions whose
    windows touch (a gap of at most ``SEGMENT_GAP`` eV, or a sliver of
    overlap) form one group, ordered by kinetic energy. A lone region is a
    group of one. Regions drawn from a stored curve are never joined."""
    kept = distinct_regions(regions)
    groups, used = [], set()
    for reg in kept:
        if id(reg) in used:
            continue
        group = [reg]
        used.add(id(reg))
        if reg.known_background is None:
            grew = True
            while grew:
                grew = False
                lo = min(g.start_ke for g in group)
                hi = max(g.end_ke for g in group)
                for other in kept:
                    if (id(other) in used or other.name != reg.name
                            or other.known_background is not None):
                        continue
                    if other.start_ke <= hi + SEGMENT_GAP                             and other.end_ke >= lo - SEGMENT_GAP:
                        group.append(other)
                        used.add(id(other))
                        grew = True
        groups.append(sorted(group, key=lambda g: g.start_ke))
    return groups


def _merged_region(group):
    """One FitRegion standing for a segmented group: the first segment's
    settings over the union window. Its RSF is kept only when every segment
    states the same one (else 0.0, so quantification uses the components')."""
    import dataclasses
    first = group[0]
    rsfs = {round(float(g.rsf or 0.0), 9) for g in group}
    return dataclasses.replace(
        first, start_ke=min(g.start_ke for g in group),
        end_ke=max(g.end_ke for g in group),
        rsf=first.rsf if len(rsfs) == 1 else 0.0,
        csv_curves=None, known_background=None)


def curves(fit, energies, counts, hv, dwell=None, scans=1, prefer_csv=False):
    """``[Curves]`` for every region of ``fit`` on a spectrum given by
    binding ``energies`` (native order), ``counts``, photon energy ``hv``,
    dwell and number of scans. [] when nothing can be reconstructed.

    Everything is worked out in the spectrum's raw kinetic-energy frame: the
    stored region limits and component positions are moved into it with the
    shifts the ``Calib`` line implies (see the module notes).

    ``prefer_csv``: when true, a region whose ``csv_curves`` is set (see
    :class:`CsvCurves`) and covers every one of its own fitted components
    draws those literal CasaXPS-exported curves instead of reconstructing
    them -- any region without a complete match falls straight through to
    the usual reconstruction below, unaffected."""
    if fit is None or not hv or not energies or not counts:
        return []
    import numpy as np
    be = np.asarray(energies, dtype=float)
    ke = hv - be                                        # raw kinetic energy
    scale = (dwell * (scans or 1)) if dwell else None
    cps = np.asarray(counts, dtype=float) / (scale or 1.0)
    order = np.argsort(ke)                              # ascending KE
    rshift = fit.shift_of_regions()
    if fit.regions:
        regions = []
        for group in segment_groups(fit.regions):
            if len(group) == 1:
                g = group[0]
                regions.append((g, g.start_ke + rshift, g.end_ke + rshift,
                                None))
            else:
                m = _merged_region(group)
                regions.append((m, m.start_ke + rshift, m.end_ke + rshift,
                                [(g, g.start_ke + rshift, g.end_ke + rshift)
                                 for g in group]))
    else:
        regions = [(FitRegion(name="", background="none"),
                    float(ke.min()), float(ke.max()), None)]
    cshift = fit.shift_of_comps()
    out = []
    ks, cs = ke[order], cps[order]
    for reg, lo, hi, segments in regions:
        pos = np.nonzero((ks >= lo) & (ks <= hi))[0]
        if reg.casa and len(pos):
            pos = _casa_positions(ks, lo, hi, pos)
        sel = order[pos]
        if len(sel) < 3:
            continue
        kx, y = ke[sel], cps[sel]
        p0 = int(pos[0])
        region_comps = fit.region_components(reg)
        notes = []
        csv_map = None
        if prefer_csv and reg.csv_curves is not None:
            csv_map = {id(c): v for c, v in reg.csv_curves.components}
            if not all(id(c) in csv_map for c in region_comps):
                csv_map = None       # incomplete: fall through, reconstruct
        if csv_map is not None:
            cc = reg.csv_curves
            cc_ke = np.asarray(cc.ke, dtype=float)
            bg = (np.interp(kx, cc_ke, np.asarray(cc.background, dtype=float))
                  if cc.background is not None else None)
            comps, total = [], (np.zeros(len(sel)) if bg is None else bg.copy())
            for c in region_comps:
                v = np.interp(kx, cc_ke, np.asarray(csv_map[id(c)], dtype=float))
                comps.append((c, v))
                total = total + v
            if cc.envelope is not None:
                total = np.interp(kx, cc_ke, np.asarray(cc.envelope, dtype=float))
            approx = False            # literal CasaXPS output, not a
                                       # reconstruction
        else:
            if reg.known_background is not None:
                kb = np.asarray(reg.known_background, dtype=float)
                bg = kb[sel] / (scale or 1.0)
            elif segments:
                bg = _stitched_background(segments, kx, y, cs, p0, rshift)
            else:
                bg = lineshapes.background(
                    reg.background, y, reg.avg, x=kx,
                    params=_background_params(reg, rshift),
                    ctx=_casa_ctx(reg, cs, p0, p0 + len(sel) - 1))
            comps, total = [], (np.zeros(len(sel)) if bg is None else bg.copy())
            approx = False
            if reg.note:
                notes.append(reg.note)
            if (bg is not None and reg.casa and len(reg.params) > 2
                    and reg.background.strip().lower() == "poly regression"
                    and reg.params[2] > 25):
                notes.append(
                    f"Poly Regression of order {int(reg.params[2])}: a "
                    "polynomial this high is numerically unstable (CasaXPS's "
                    "own curve wanders away from the data); reproduced only "
                    "approximately")
            for c in region_comps:
                bad = lineshapes.check_shape(c.shape)
                if bad:
                    # an invalid shape string is not drawn as whatever the
                    # arithmetic gives: the component keeps its place (zeros)
                    # and the region says why it is missing
                    notes.append(f"{c.name or 'component'} ({c.shape}): "
                                 + "; ".join(bad) + "; left out of the fit")
                    comps.append((c, np.zeros(len(sel))))
                    approx = True
                    continue
                v = lineshapes.component_curve(kx, c.shape, c.pos_ke + cshift,
                                               c.fwhm, c.area)
                comps.append((c, v))
                total = total + v
                approx = approx or not lineshapes.is_exact(c.shape)
                for msg in lineshapes.shape_notes(c.shape):
                    note = f"{c.name or 'component'}: {msg}"
                    if note not in notes:
                        notes.append(note)
        k = scale or 1.0

        def full(vals):
            arr = np.full(len(be), np.nan)
            arr[sel] = vals * k
            return arr.tolist()
        rms = None
        if comps and bg is not None and float(y.max() - y.min()) > 0:
            rms = float(np.sqrt(np.mean((y - total) ** 2))
                        / (y.max() - y.min()))
        chi2 = rsd = None
        if comps and bg is not None and scale is not None and len(sel) > 1:
            # Poisson-weighted reduced chi-square needs true counts, not the
            # counts/s "y"/"total" above -- undo the scaling with the same k.
            raw_y, raw_total = y * k, total * k
            var = np.maximum(raw_y, 1.0)
            chi2 = float(np.sum((raw_y - raw_total) ** 2 / var)
                        / (len(sel) - 1))
            # CasaXPS's own "Residual StDev" (the paper's Eq. 3): the same
            # Poisson-weighted residual, as a root mean square over all n
            # points (chi2_red divides by n - 1 and keeps the square)
            rsd = float(np.sqrt(np.sum((raw_y - raw_total) ** 2 / var)
                                / len(sel)))
        out.append(Curves(
            region=reg.name, background_type=reg.background,
            background=None if bg is None else full(bg),
            components=[(c, full(v)) for c, v in comps],
            envelope=full(total) if comps and bg is not None else None,
            approximate=approx, scale_known=scale is not None,
            residual_rms=rms, chi2_red=chi2, residual_sd=rsd,
            background_known=bg is not None,
            fit_region=reg, notes=notes))
    return out


def _casa_positions(ks, lo, hi, fallback):
    """The positions of the points CasaXPS puts in a region of limits
    ``lo`` / ``hi`` (``FUN_140441620``): ``ceil`` and ``floor`` of the index
    ratio ``(E - x0) (n - 1) / (x_n - x0)`` on the regular axis it holds, which
    drops a last point lying exactly on the limit when the ratio comes out a
    hair under a whole number (a region ending at 1037.1 on a 0.1 grid ends at
    1037.0). ``fallback`` (an inclusive window) for an axis that is not
    regular."""
    import math
    import numpy as np
    n = len(ks)
    if n < 3:
        return fallback
    step = round(float((ks[-1] - ks[0]) / (n - 1)), 9)
    if step <= 0 or not np.allclose(np.diff(ks), step, atol=1e-6):
        return fallback
    x0 = round(float(ks[0]), 9)
    span = (x0 + step * (n - 1)) - x0
    if span <= 0:
        return fallback
    i0 = math.ceil((lo - x0) * (n - 1) / span)
    i1 = math.floor((hi - x0) * (n - 1) / span)
    i0, i1 = max(i0, 0), min(i1, n - 1)
    return np.arange(i0, i1 + 1) if i1 >= i0 else fallback


def _background_params(reg, rshift):
    """``reg.params`` for the raw kinetic-energy axis: a step background's
    position is stored in the same frame as the region's limits."""
    if (rshift and reg.casa and len(reg.params) > 3
            and reg.background.strip().lower() in _STEPS):
        return (*reg.params[:3], reg.params[3] + rshift, *reg.params[4:])
    return reg.params


def _casa_ctx(reg, cs, i0, i1):
    """``lineshapes.background(ctx=)`` for the region occupying positions
    ``i0..i1`` of the ascending-KE intensities ``cs``: the ``avg - 1`` points
    on each side of it that CasaXPS's end-level window reaches, or
    ``(None, None)`` (both ends single points) when either side would leave
    the spectrum. None for a region that did not come from a CasaXPS line."""
    if not reg.casa:
        return None
    h = max(int(reg.avg) - 1, 0)
    if h and i0 - h >= 0 and i1 + h < len(cs):
        return cs[i0 - h:i0], cs[i1 + 1:i1 + 1 + h]
    return (None, None)


def _stitched_background(segments, kx, y, cs=None, p0=0, rshift=0.0):
    """The background of a segmented region: each segment's own background on
    its own points (a point shared by two segments keeps the first's), joined
    over ``kx``. NaN where no segment reaches or its type is not reproduced;
    None when no segment's background can be drawn. ``cs`` / ``p0`` (the
    intensities of the whole spectrum, ascending KE, and the position of
    ``kx[0]`` in it) give each segment its neighbouring data."""
    import numpy as np
    out = np.full(len(kx), np.nan)
    drawn = False
    for seg, lo, hi in segments:
        m = (kx >= lo) & (kx <= hi) & np.isnan(out)
        if m.sum() < 2:
            continue
        idx = np.nonzero(m)[0]
        ctx = (_casa_ctx(seg, cs, p0 + int(idx[0]), p0 + int(idx[-1]))
               if cs is not None else None)
        part = lineshapes.background(seg.background, y[m], seg.avg, x=kx[m],
                                     params=_background_params(seg, rshift),
                                     ctx=ctx)
        if part is None:
            continue
        out[m] = part
        drawn = True
    return out if drawn else None


def component_be(comp, hv, fit=None):
    """Binding energy of a component in the calibrated frame: what CasaXPS
    shows (the spectrum's own axis lies ``fit.calib_shift`` below it)."""
    if fit is None:
        return hv - comp.pos_ke
    return hv - comp.pos_ke - fit.shift_of_comps() + fit.calib_shift


def window_be(reg, hv, fit):
    """``(low, high)`` binding energy of a fit region's limits in the
    calibrated frame (the one CasaXPS shows and exports), whichever way the
    ``Calib`` line moved them: ``hν + calib_shift − (limit + shift_of_regions)``."""
    off = hv + fit.calib_shift - fit.shift_of_regions()
    return off - reg.end_ke, off - reg.start_ke
