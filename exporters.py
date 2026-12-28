"""Writers: CSV, VAMAS (ISO 14976) and per-sample metadata (CSV / PDF).

They work on ``Region`` objects only, so any format the readers can load can
be exported (e.g. Thermo .avg -> VAMAS)."""

from __future__ import annotations

import os
import re
import csv
import math
import struct
import datetime

import casaexport
import casafit
import elements
import metasummary
import timing
import txfn
import vamasmeta
import vamasspell

# ==========================================================================
#  EXPORTERS
# ==========================================================================
def fit_columns(r, pre="", prefer_csv=False):
    """CSV columns ``[(header, values)]`` for a region's CasaXPS fit: the
    background, each component (above the background, as CasaXPS draws it)
    and the envelope, on the spectrum's own points, in its own units. Empty
    when the region has no fit (or numpy is missing). ``prefer_csv`` uses
    imported CasaXPS curves where a region has a complete match."""
    fit = getattr(r, "fit", None)
    if fit is None or not r.photon_energy:
        return []
    try:
        cvs = casafit.curves(fit, r.energy, r.counts, r.photon_energy,
                             *r.dwell_and_scans(), prefer_csv=prefer_csv)
    except ImportError:
        return []
    cols = []
    for cv in cvs:
        tag = f"{pre}{r.name} fit" + (f" [{cv.region}]" if len(cvs) > 1 else "")
        if cv.background is not None:
            cols.append((f"{tag}: background", cv.background))
        for comp, vals in cv.components:
            cols.append((f"{tag}: {comp.name}", vals))
        if cv.envelope is not None:
            cols.append((f"{tag}: envelope", cv.envelope))
    return cols


def provenance_comment(app, version, sources, corrected, when=None):
    """Lines for ``export_csv(comment=)``: what wrote the file, when, from
    which files, and whether the user's names and binding-energy shifts are
    in the numbers. ``when`` is a ``datetime`` (default: now, UTC)."""
    import datetime
    when = when or datetime.datetime.now(datetime.timezone.utc)
    names = ", ".join(sources) if sources else "(unknown)"
    return "\n".join((
        f"{app} {version}, written {when:%Y-%m-%d %H:%M} UTC",
        f"Source file(s): {names}",
        "Names and binding-energy shifts you entered are applied"
        if corrected else
        "Original names and energies (your renames and shifts are not applied)",
    ))


def export_csv(regions, path, include_fits=True, prefer_csv=False,
               comment=None):
    """Export selected regions to a single CSV (wide format). A region with a
    CasaXPS fit gets its background, components and envelope as extra
    columns (``include_fits=False`` leaves them out). The file is UTF-8 with a
    byte-order mark, like the metadata CSV, so Excel reads "α" and "µ" in a
    sample name. ``comment`` (text, one line per line) is written first, each
    line behind "# "; it is off by default because a plain CSV reader does not
    skip such lines."""
    usable = [r for r in regions if r.decodable and r.counts]
    if not usable:
        raise ValueError("None of the selected regions contain decodable data.")
    cols = []
    maxlen = 0
    for r in usable:
        pre = f"{r.sample} " if r.sample else ""
        cols.append((f"{pre}{r.name} {r.energy_label} ({r.energy_units})", r.energy))
        cols.append((f"{pre}{r.name} {r.count_label} ({r.count_units})", r.counts))
        if include_fits:
            cols += fit_columns(r, pre, prefer_csv)
        maxlen = max(maxlen, len(r.counts))
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        for line in (comment or "").splitlines():
            fh.write(f"# {line}\r\n")
        w = csv.writer(fh)
        w.writerow([c[0] for c in cols])
        for i in range(maxlen):
            row = [("" if (i >= len(c[1]) or c[1][i] != c[1][i]) else c[1][i])
                   for c in cols]
            w.writerow(row)
    return len(usable)


def regular_grid(xs):
    """``(start, step)`` of the straight line through an axis that is nearly
    regular (least squares on the point number), and the largest distance of
    a point from it. A beamline readback scatters around its set points."""
    n = len(xs)
    if n < 2:
        return (xs[0] if xs else 0.0), 1.0, 0.0
    mi, mx = (n - 1) / 2.0, sum(xs) / n
    sii = sum((i - mi) ** 2 for i in range(n))
    b = sum((i - mi) * (x - mx) for i, x in enumerate(xs)) / sii
    a = mx - b * mi
    return a, b, max(abs(a + b * i - x) for i, x in enumerate(xs))


def _block_time(r, md, fallback):
    """When the spectrum was acquired, for the block's date fields: the run
    start the reader recorded, else its date, else the metadata's, else
    ``fallback`` (the export time)."""
    for text in (r.extra.get("t_start"), r.date,
                 (md or {}).get("Date acquired")):
        when = timing.parse_ts(text)
        if when:
            return when
    return fallback


def _beam_widths(md):
    """Source beam width x and y in µm from the 'X-ray spot (µm)' metadata
    row ('200' or '200 × 100'); None when it is not stated."""
    nums = re.findall(r"\d+(?:\.\d+)?", str((md or {}).get("X-ray spot (µm)", "")))
    if not nums:
        return None
    return float(nums[0]), float(nums[1] if len(nums) > 1 else nums[0])


def _work_function(md):
    """Analyser work function in eV from the metadata row, else None."""
    try:
        v = float(str((md or {}).get("Work function (eV)", "")).strip())
    except ValueError:
        return None
    return v if v > 0 else None


def _is_rate(unit):
    """Is ``unit`` a count rate ("counts/s", "c/s", "CPS")?"""
    u = "".join((unit or "").split()).lower()
    return u in ("c/s", "cps", "c/sec", "count/s", "counts/s", "counts/sec",
                 "counts/second", "countspersecond")


def export_vamas(regions, path, institution="Not specified",
                 instrument="", operator="", experiment_id="",
                 sample_id="Sample", include_transmission=True,
                 metadata=None, experiment_metadata=None,
                 casa_transmission=False, escape_depth=None, notes=None):
    """Export selected regions as a VAMAS (ISO 14976) file.

    Sequential block layout: experiment mode NORM, scan mode REGULAR,
    technique XPS, kinetic-energy abscissa. When the spectrometer transmission
    function is available it is written as a second corresponding variable
    ("Transmission"), interleaved with intensity, matching CasaXPS exports.
    Only regions with decodable data are written.

    ``metadata`` (one dict per input region, e.g. ``parser.region_metadata``)
    is written into the block comments and ``experiment_metadata`` (default:
    what every region agrees on) into the file header, inside a delimited
    block (see ``vamasmeta``), so reading the file back restores it.

    ``casa_transmission``: for Avantage data whose transmission function was
    removed at acquisition (K-Alpha / NEXSA / HYPULSE) write the counts and
    the Transmission column as CasaXPS's Avantage import does (see
    ``txfn``); other regions are written as usual. ``escape_depth``
    (``{"exponent": -0.6, "type": 5}``) adds CasaXPS's two quantification
    parameters, ``MFP Exponent`` and ``ESCAPE DEPTH TYPE``, to every
    non-ISS block. The type is CasaXPS's own code (0 None, 1 KE exponent,
    2 EAL, 3 IMFP, 4 CH film, 5 TPP-2M, 6 Layer; ``imfp.ESCAPE_NAMES``); the
    "exponent" field is the exponent (written negative) for type 1, the
    overlayer thickness for types 4 and 6, and unused otherwise.
    """
    pairs = [(r, metadata[i] if metadata and i < len(metadata) else None)
             for i, r in enumerate(regions) if r.decodable and r.counts]
    usable = [r for r, _m in pairs]
    if not usable:
        raise ValueError("None of the selected regions contain decodable data.")
    metas = [m for _r, m in pairs]
    exp_md = (experiment_metadata if experiment_metadata is not None
              else vamasmeta.common_experiment([m for m in metas if m]))
    header_comment = vamasmeta.encode(exp_md, vamasmeta.EXPERIMENT_KEYS)

    L = []
    a = L.append
    # each block's lines and comment count, for the plain-character pass
    stretches = []
    # what to say about the fits: see casaexport.export_notes
    foreign, lost, gaps, shapes = 0, [], {}, []

    # ---- experiment header ----
    a("VAMAS Surface Chemical Analysis Standard Data Transfer Format 1988 May 4")
    a(institution)
    a(instrument)
    a(operator)
    a(experiment_id)
    a(str(len(header_comment)))   # number of lines in comment
    for c in header_comment:
        a(c)
    a("NORM")         # experiment mode
    a("REGULAR")      # scan mode
    a(str(len(usable)))  # number of spectral regions (NORM)
    a("0")            # number of experimental variables
    a("0")            # parameter inclusion/exclusion list entries
    a("0")            # manually entered items in block
    a("0")            # future-upgrade experiment entries
    a("0")            # future-upgrade block entries
    a(str(len(usable)))  # number of blocks

    now = datetime.datetime.now()
    SENT = "1E+37"    # VAMAS "not specified" sentinel
    header_end = len(L)
    for r, md in pairs:
        start = len(L)
        hv = r.photon_energy if r.photon_energy else 1486.69
        # Kinetic-energy abscissa (matches CasaXPS and the transmission axis).
        nex = r.is_nexafs          # NEXAFS: photon energy, no analyser
        iss = r.is_iss or nex      # no X-ray source on the analyser side
        if nex:
            ke = list(r.energy)    # photon energy, kept in the KE field
        elif "kinetic" in (r.energy_label or "").lower():
            ke = list(r.energy)    # already kinetic: not a binding energy
        else:
            ke = r.kinetic_energy or [hv - be for be in r.energy]
        ke0 = ke[0]
        dke = (ke[1] - ke[0]) if len(ke) > 1 else 1.0
        deviation = 0.0
        if nex:                    # REGULAR needs a start and a step
            ke0, dke, deviation = regular_grid(ke)
        counts = r.counts
        trans = r.transmission() if include_transmission else None
        casa = (txfn.casa_form(r) if casa_transmission and not iss else None)
        if casa:                   # Avantage counts as CasaXPS's import has them
            counts, trans = casa
        n_cv = 2 if trans else 1
        anode = (r.anode.split()[0] if r.anode else "Al")  # element only
        power = ""
        if r.conditions.get("X-ray Power"):
            power = r.conditions["X-ray Power"].replace("W", "").strip()
        per_sweep, n_scans = r.dwell_and_scans()   # VAMAS: time per scan
        # An ordinary ("d") ordinate is counts: CasaXPS and KherveFitting
        # divide it by dwell and scans. A rate (PHI) is turned into counts, or
        # says "c/s" when there is no dwell to do it with.
        rate = _is_rate(r.count_units)
        if rate and per_sweep and not nex:
            counts = [c * per_sweep * n_scans for c in counts]
            rate = False
        dwell = f"{per_sweep:.6g}" if per_sweep else SENT

        a(r.name)                 # block identifier
        a(r.sample or sample_id)  # sample identifier
        when = _block_time(r, md, now)
        a(str(when.year)); a(str(when.month)); a(str(when.day))
        a(str(when.hour)); a(str(when.minute)); a(str(when.second))
        a("0")                    # hours in advance of GMT
        # block comment: include etch info for depth profiles
        fit = getattr(r, "fit", None)
        if casaexport.is_foreign(fit):     # a .kfit / .vgp fit
            comment, why = casaexport.lines_for(fit)
            if why:
                lost.append((r.name, why))
            else:
                foreign += 1
                for was, now, gap in casaexport.background_gaps(r, fit,
                                                                comment):
                    gaps[(was, now)] = max(gap, gaps.get((was, now), 0.0))
        else:
            comment = list(casafit.to_lines(fit))
        # the charge correction in force, the file's or the app's own, travels
        # as one plain Calib line (the CasaXPS convention), not in the axis
        total = 0.0
        if not nex and "kinetic" not in (r.energy_label or "").lower():
            total = r.shift_applied or r.calibration_shift
        if total:
            cc = r.extra.get("casa_calib")
            ref = getattr(r, "calib_reference", None)
            measured = (ref - total if ref is not None
                        else cc["measured"] if cc else 0.0)
            comment = casafit.plain_calib(comment, measured, measured + total)
        else:
            comment = casafit.plain_calib(comment)
        # CasaXPS gets the closest shape it has for each it lacks
        comment, said = casaexport.for_casaxps(comment)
        shapes += said
        if nex:
            comment += [
                "Technique : NEXAFS (written with technique AES dir so the "
                "abscissa is plotted unchanged)",
                "Abscissa : photon energy in eV, stored in the "
                "kinetic-energy field",
                "Abscissa regularised from the recorded readback, largest "
                f"difference {deviation:.3g} eV"]
        if casa:
            comment.append(
                "Counts rescaled by T(KE) / T(%g eV) and the transmission "
                "function T(KE) written as a second variable, as CasaXPS's "
                "import of Avantage data has them; the source file's stored "
                "intensities are the counts divided by T(KE) / T(%g eV)"
                % (txfn.REF_KE, txfn.REF_KE))
        if r.etch_level is not None:
            comment.append(f"Etch level : {r.etch_level}")
        if r.etch_time is not None:
            comment.append(f"Etch time (s) : {r.etch_time:g}")
        # ISO 14976: an ISS block states its ion (CasaXPS refuses the file
        # without): what the user saved, else what the source file records
        ion = None
        if r.is_iss and not nex:
            ion = elements.ION_Z.get(
                (md or {}).get("ISS ion")
                or (r.extra.get("iss") or {}).get("ion")
                or r.extra.get("sputter_ion"))
            if ion is None:
                comment.append(
                    f"{elements.ASSUMED_ION} : He+ was not read from the "
                    "source file; it fills the sputtering-ion fields the "
                    "format requires")
        if md:
            comment += vamasmeta.encode(
                {k: v for k, v in md.items()
                 if k not in vamasmeta.EXPERIMENT_KEYS})
        count_at = len(L)
        a(str(len(comment)))      # lines in block comment
        for c in comment:
            a(c)
        a("AES dir" if nex else "ISS" if iss else "XPS")  # technique
        a("" if iss else anode)   # analysis source label
        if r.is_iss and not nex:   # ion: atomic number, atoms, charge
            a(str(ion or elements.ION_Z["He+"])); a("1"); a("1")
        # A display copy carries the correction in hv and the binding
        # energies; the Calib line brings it back on reading, so the file
        # keeps the photon energy as it was (programs differ in what they
        # make of this field).
        a(SENT if iss else f"{hv - r.shift_applied:.10g}")
                                  # source characteristic energy
        a(SENT if iss else (power or SENT))  # source strength (W)
        beam = None if iss else _beam_widths(md)
        a(f"{beam[0]:g}" if beam else SENT)   # beam width x (µm)
        a(f"{beam[1]:g}" if beam else SENT)   # beam width y (µm)
        a(SENT)                   # source polar angle of incidence
        a(SENT)                   # source azimuth
        a("FAT")                  # analyser mode
        a(f"{r.pass_energy:g}" if r.pass_energy else SENT)  # pass energy
        a(SENT)                   # magnification of transfer lens
        wf = _work_function(md)
        a(f"{wf:g}" if wf else SENT)          # analyser work function (eV)
        a(SENT)                   # target bias
        a(SENT)                   # analysis width x
        a(SENT)                   # analysis width y
        a(SENT)                   # take-off polar angle
        a(SENT)                   # take-off azimuth
        a(r.name)                 # species label
        a("")                     # transition / charge state label
        a("-1")                   # charge of detected particle
        # (scan mode REGULAR)
        a("Kinetic energy")       # abscissa label
        a("eV")                   # abscissa units
        a(f"{ke0:.10g}")          # abscissa start
        a(f"{dke:.10g}")          # abscissa increment
        a(str(n_cv))              # number of corresponding variables
        if nex:                   # corresponding var 1: label, units
            a(r.count_label or "Signal"); a(r.count_units or "d")
        else:
            a("Intensity"); a("c/s" if rate else "d")
        if trans:
            a("Transmission"); a("d")   # corresponding var 2
        a("pulse counting")       # signal mode
        a(dwell)                  # signal collection time (s)
        a(str(n_scans))           # number of scans
        a("0")                    # signal time correction
        tilt = r.extra.get("tilt")
        a(SENT if tilt is None else f"{tilt:g}")   # polar angle of tilt
        a(SENT)                   # sample normal tilt azimuth
        a(SENT)                   # sample rotation angle
        if escape_depth and not iss:       # CasaXPS quantification settings
            a("2")                # additional numerical parameters
            a("MFP Exponent"); a("d")
            a(f"{escape_depth['exponent'] + 0.0:g}")   # -0.0 -> "0"
            a("ESCAPE DEPTH TYPE"); a("d"); a(str(int(escape_depth["type"])))
        else:
            a("0")                # additional numerical parameters

        def fc(v):                # count: integer when whole, else 8 sig figs
            # (a current of 1e-10 A is not "whole"; a NEXAFS value keeps 10)
            if abs(v) >= 0.5 and abs(v - round(v)) < 1e-6:
                return str(int(round(v)))
            return f"{v:.10g}" if nex else f"{v:.8g}"

        def ft(v):                # transmission: high precision
            return f"{v:.12g}"

        a(str(len(counts) * n_cv))             # number of ordinate values
        a(fc(min(counts)))                     # var 1 min
        a(fc(max(counts)))                     # var 1 max
        if trans:
            a(ft(min(trans)))                  # var 2 min
            a(ft(max(trans)))                  # var 2 max
        # ordinate values, interleaved per point
        if trans:
            for c, t in zip(counts, trans):
                a(fc(c))
                a(ft(t))
        else:
            for c in counts:
                a(fc(c))
        stretches.append((start, len(L), count_at))

    a("end of experiment")
    # plain characters for other programs, what was typed kept in the
    # comments; last block first, so the positions before it still hold
    for start, end, count_at in reversed(stretches):
        vamasspell.spell_stretch(L, start, end, count_at)
    vamasspell.spell_stretch(L, 1, header_end, 5)    # the header
    with open(path, "w", newline="\r\n", encoding="latin-1",
              errors="replace") as fh:
        fh.write("\n".join(L) + "\n")
    if notes is not None:
        notes += casaexport.export_notes(foreign, lost, gaps, shapes)
    return len(usable)


def export_metadata_csv(parser, path):
    """Write one row of acquisition metadata per region."""
    rows = parser.metadata_rows()
    if not rows:
        raise ValueError("No regions found to export metadata for.")
    fields = []
    for row in rows:                       # union, in first-seen order
        for k in row:
            if k not in fields:
                fields.append(k)
    # UTF-8 with a BOM (Excel opens it as such): the Windows default codec
    # cannot hold the "Kα" of "Al Kα" that every Avantage file carries
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, restval="")
        w.writeheader()
        for row in rows:
            w.writerow(row)
    return len(rows)


def export_metadata_pdf(parser, path):
    """Write a formatted, per-sample metadata report as PDF.

    Uses reportlab if available (nicer tables); otherwise falls back to a
    matplotlib-rendered PDF so the feature works with the base dependencies.
    """
    samples = parser.samples_metadata()
    if not samples:
        raise ValueError("No regions found to export metadata for.")
    try:
        return _metadata_pdf_reportlab(parser, samples, path)
    except ImportError:
        return _metadata_pdf_matplotlib(parser, samples, path)


NAVY = "#2c3e50"
PAGE_MARGIN_MM = 15
TEXT_WIDTH_MM = 210 - 2 * PAGE_MARGIN_MM          # portrait A4


def _metadata_story(parser, samples, title="Acquisition Metadata",
                    level=1, fname=None, look=None):
    """Flowables for one file's metadata report (portrait A4, 180 mm wide).

    Shared by the metadata PDF and the experiment report. What is the same
    for the whole file is stated once, what is constant within a sample sits
    on the sample's line, and the rest is a compact scan table; nothing is
    dropped (see ``metasummary.layout_file``). ``look`` (a ``pdfstyle.Look``)
    sets the fonts and the accent colour; without it: navy Helvetica."""
    from xml.sax.saxutils import escape as xml_escape
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (CondPageBreak, KeepTogether, Paragraph,
                                    Spacer, Table, TableStyle)

    lay = metasummary.layout_file(samples)
    font, bold = (("Helvetica", "Helvetica-Bold") if look is None
                  else (look.font, look.bold))
    navy = colors.HexColor(NAVY if look is None else look.ink)
    band = colors.HexColor("#f2f5f8" if look is None else look.tint(0.94))
    styles = getSampleStyleSheet()
    normal = ParagraphStyle("mnormal", parent=styles["Normal"], fontName=font)
    if look is None:
        head = styles["Heading%d" % level]
    else:
        import pdfstyle
        head = pdfstyle.styles(look)["h%d" % min(level, 2)]
    small = ParagraphStyle("small", parent=normal, fontSize=8, leading=10)
    cell = ParagraphStyle("cell", parent=normal, fontSize=7.5, leading=9)
    key_style = ParagraphStyle("key", parent=cell, fontName=bold,
                               textColor=navy)
    sample_style = ParagraphStyle("sample", parent=normal, fontName=bold,
                                  fontSize=10.5, leading=13, textColor=navy,
                                  spaceBefore=9, spaceAfter=3)
    strip_head = ParagraphStyle("strip", parent=cell, fontSize=7,
                                fontName=bold, spaceBefore=4, spaceAfter=1)
    tiny = ParagraphStyle("tiny", parent=cell, fontSize=6.5, leading=8)

    def P(text, style=cell):
        return Paragraph(xml_escape(str(text)), style)

    def kv_grid(items, per_row=3):
        """Key / value pairs, ``per_row`` pairs across."""
        rows = []
        for i in range(0, len(items), per_row):
            chunk = items[i:i + per_row]
            row = []
            for k, v in chunk:
                row += [P(metasummary.SHORT.get(k, k), key_style), P(v)]
            row += [""] * (2 * per_row - len(row))
            rows.append(row)
        lab, val = 24 * mm, (TEXT_WIDTH_MM * mm / per_row) - 24 * mm
        t = Table(rows, colWidths=[lab, val] * per_row)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        return t

    table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), bold),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8d0d8")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, band]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]

    story = []
    fname = fname or os.path.basename(parser.path or "experiment")
    story.append(Paragraph(xml_escape(title), head))
    story.append(Paragraph(
        f"File: {xml_escape(fname)} &nbsp;|&nbsp; "
        + (f"{xml_escape(parser.format_name)} &nbsp;|&nbsp; "
           if getattr(parser, "format_name", "") else "")
        + f"Samples: {len(samples)} &nbsp;|&nbsp; "
        f"Regions: {lay.n_regions} &nbsp;|&nbsp; "
        f"Generated: {datetime.datetime.now():%Y-%m-%d %H:%M}", small))
    if parser.corruption["corrupted"]:
        story.append(Paragraph(
            "<font color='red'>Warning: this file's binary data is corrupted; "
            "numeric values may be unavailable.</font>", small))
    story.append(Spacer(1, 3 * mm))

    if lay.common:
        story.append(Paragraph("Common to every region", strip_head))
        story.append(kv_grid(lay.common))

    for sl in lay.samples:
        story.append(CondPageBreak(45 * mm))
        story.append(Paragraph(
            f"{xml_escape(sl.name)} "
            f"<font size='8' color='#6b7785'>&nbsp;{sl.n_regions} "
            f"region{'s' if sl.n_regions != 1 else ''}</font>",
            sample_style))
        if sl.line:
            story.append(kv_grid(sl.line))
            story.append(Spacer(1, 1.5 * mm))
        weights = metasummary.column_weights(sl.columns)
        total = sum(weights)
        widths = [TEXT_WIDTH_MM * mm * w / total for w in weights]
        data = [[P(c, ParagraphStyle("h", parent=cell, textColor=colors.white,
                                     fontName=bold))
                 for c in sl.columns]]
        for row in sl.rows:
            data.append([P(row.get(c, "")) for c in sl.columns])
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle(table_style))
        story.append(t)

        for title_, entries in sl.strips:
            story.append(Paragraph(xml_escape(title_), strip_head))
            per_col = -(-len(entries) // 3)                 # ceil
            blocks = [entries[i * per_col:(i + 1) * per_col]
                      for i in range(3)]
            head_row = []
            for _ in range(3):
                head_row += [P("Level", tiny), P("Etch (s)", tiny),
                             P("Acquired", tiny)]
            grid = [head_row]
            for r in range(per_col):
                line = []
                for b in blocks:
                    line += ([P(x, tiny) for x in b[r]] if r < len(b)
                             else [P("", tiny)] * 3)
                grid.append(line)
            w = TEXT_WIDTH_MM * mm / 3
            st = Table(grid, colWidths=[w * 0.16, w * 0.22, w * 0.62] * 3,
                       repeatRows=1)
            st.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (-1, 0), bold),
                ("LINEBELOW", (0, 0), (-1, 0), 0.4, navy),
                ("TOPPADDING", (0, 0), (-1, -1), 0.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("LINEAFTER", (2, 0), (2, -1), 0.25, colors.HexColor("#c8d0d8")),
                ("LINEAFTER", (5, 0), (5, -1), 0.25, colors.HexColor("#c8d0d8")),
            ]))
            story.append(st)
    return story


def _numbered_canvas():
    """A canvas class that writes 'Page x of y' at the foot of every page."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self.setFont("Helvetica", 7.5)
                self.setFillGray(0.4)
                self.drawRightString(A4[0] - PAGE_MARGIN_MM * mm, 8 * mm,
                                     f"Page {self._pageNumber} of {total}")
                super().showPage()
            super().save()

    return NumberedCanvas


def _metadata_pdf_reportlab(parser, samples, path):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate

    doc = SimpleDocTemplate(path, pagesize=A4,
                            leftMargin=PAGE_MARGIN_MM * mm,
                            rightMargin=PAGE_MARGIN_MM * mm,
                            topMargin=PAGE_MARGIN_MM * mm,
                            bottomMargin=16 * mm,
                            title="Acquisition metadata")
    doc.build(_metadata_story(parser, samples),
              canvasmaker=_numbered_canvas())
    return len(samples)


def _metadata_pdf_matplotlib(parser, samples, path):
    """Plain-text fallback (no reportlab): the same content, monospaced."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    lay = metasummary.layout_file(samples)
    fname = os.path.basename(parser.path or "experiment")
    lines = [f"Acquisition metadata - {fname}", ""]
    if lay.common:
        lines.append("Common to every region")
        lines += [f"  {k}: {v}" for k, v in lay.common]
        lines.append("")
    for sl in lay.samples:
        lines.append(f"{sl.name}  ({sl.n_regions} regions)")
        lines += [f"  {k}: {v}" for k, v in sl.line]
        lines.append("  " + " | ".join(sl.columns))
        for row in sl.rows:
            lines.append("  " + " | ".join(row.get(c, "")
                                           for c in sl.columns))
        for title_, entries in sl.strips:
            lines.append(f"  {title_}")
            lines += [f"    level {a}  etch {b} s  {c}"
                      for a, b, c in entries]
        lines.append("")
    per_page = 78
    with PdfPages(path) as pdf:
        for i in range(0, len(lines), per_page):
            fig = plt.figure(figsize=(8.3, 11.7))
            fig.text(0.05, 0.97, "\n".join(lines[i:i + per_page]), va="top",
                     fontsize=7, family="monospace")
            pdf.savefig(fig)
            plt.close(fig)
    return len(samples)
