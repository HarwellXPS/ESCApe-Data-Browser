"""Experiment workbooks: the ``.xpscontainer`` file.

A workbook is a ZIP archive holding the original instrument files (verbatim),
the looks the user created, free-text notes and a metadata snapshot, so an
experiment can be recalled later and reported on. Everything except the data
files is JSON: opening a workbook never executes anything from it.

::

    manifest.json   format, format_version, created / modified, files[]
    workbook.json   title, customer, reference, operator, date, summary
    state.json      the current look (view, colours, ticks, ...)
    figures.json    named looks with captions
    metadata.json   read-only snapshot of the acquisition metadata
    annotations.json  renames, notes, edited metadata, BE shifts, markers
    holder.json     holder-photo calibration (stage mm -> photo pixels)
    report.json     optional: what the report contains and in what order
                    (see reportspec); a build that does not know it ignores it
    casa_quant.json  optional: CasaXPS's own exported quantification of the
                    loaded folder (see casaquant), raw text and all; a build
                    that does not know it ignores it
    cache/spectra.json.gz   optional: the parsed spectra, fits and curves as of
                            the save (the HTML browser's data), with the hash
                            of every source file it was made from
    data/<id>/<original file name>      the instrument files, byte-for-byte
    data/<id>/<name>/<folders>/<file>   an experiment folder (a session of many
                                        files, e.g. Avantage): same, keeping the
                                        layout the reader needs
    csv_imports/<id>/<original file name>   optional: CasaXPS ASCII-export CSV
                            files (casacsv.py) matched onto a region's fit, so
                            the match can be redone after reopening; a build
                            that does not know it ignores it
    assets/logo.<ext>                   optional letterhead image
    preview.png                         thumbnail of the plot

No Tk and no matplotlib here, so it is unit-testable on its own.
"""

from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field

import appinfo

FORMAT = "xpscontainer"
FORMAT_VERSION = 2             # 2 adds sessions (a FileEntry with members); a
                               # workbook without one is still written as 1
EXT = ".xpscontainer"
CACHE_MEMBER = "cache/spectra.json.gz"
CACHE_VERSION = 1                 # of the cache's own layout
CACHE_MAX_BYTES = 64 * 1024 * 1024        # compressed; a bigger cache is left out
CACHE_MAX_JSON = 1024 * 1024 * 1024       # what a cache may expand to when read

DETAIL_FIELDS = ("title", "customer", "reference", "operator", "date",
                 "summary", "methods")      # methods: the user's own text, or ""
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_LOGO_EXTS = {".png", ".jpg", ".jpeg"}


class WorkbookError(Exception):
    """A workbook could not be read or written (message is user-facing)."""


@dataclass
class FileEntry:
    """One embedded instrument file."""
    id: str
    name: str                    # original file name
    path: str = ""               # local file: the source when saving, the
                                 # extracted copy after loading
    original_path: str = ""      # where it lived when it was added
    size: int = 0
    sha256: str = ""
    # a session (an experiment folder): every file in it as
    # (absolute path, path below the session folder); ``path`` is then the
    # folder the reader opens (the extracted copy after loading)
    members: list = field(default_factory=list)


@dataclass
class Workbook:
    details: dict = field(default_factory=lambda: {k: ""
                                                   for k in DETAIL_FIELDS})
    state: dict = field(default_factory=dict)
    figures: list = field(default_factory=list)     # [{id,name,caption,state}]
    files: list = field(default_factory=list)       # [FileEntry]
    csv_imports: list = field(default_factory=list)  # [FileEntry] CasaXPS ASCII
                                 # exports (casacsv.py) matched onto a fit,
                                 # stored verbatim so the match can be redone
                                 # after reopening
    logo: str = ""               # local path of the letterhead image
    metadata: dict = field(default_factory=dict)
    annotations: dict = field(default_factory=dict)  # annotations.to_json()
    holder: dict = field(default_factory=dict)      # {"calibration": {...}}
    report: dict = field(default_factory=dict)      # reportspec spec ({} = none)
    casa_quant: dict = field(default_factory=dict)  # casaquant.to_json() ({} = none)
    cache: dict | None = None    # results to store (write only): see encode_cache
    created: str = ""
    modified: str = ""
    extra: dict = field(default_factory=dict)       # unknown manifest keys
    warnings: list = field(default_factory=list)    # problems found on load

    def title(self) -> str:
        return (self.details.get("title") or "").strip()


def _now() -> str:
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_name(name: str) -> str:
    """A file name that cannot escape its folder."""
    base = (name or "").replace("\\", "/").split("/")[-1] or "file"
    return re.sub(r"[\x00-\x1f<>:\"|?*]", "_", base).lstrip(".") or "file"


def safe_rel(rel: str) -> str:
    """A relative path (``a/b/c``) whose every part is a safe name: no ``..``,
    no drive letters, no leading slash."""
    parts = [safe_name(x) for x in (rel or "").replace("\\", "/").split("/")
             if x not in ("", ".", "..")]
    return "/".join(parts) or "file"


def sha256_members(members) -> str:
    """One hash for a session: the hashes of its files, by relative path."""
    h = hashlib.sha256()
    # the path as stored in the workbook, whichever separator it came with
    for rel, path in sorted((safe_rel(rel), path) for path, rel in members):
        h.update(f"{rel}:{sha256_file(path)}\n".encode("utf-8"))
    return h.hexdigest()


def new_id(existing, prefix) -> str:
    """'f1', 'f2', ... not already in ``existing``."""
    used = set(existing)
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


# -- region references -------------------------------------------------------------
def region_ref(file_id, pos, region) -> dict:
    """A stable reference to a spectrum: ``id(region)`` changes every run, so
    store the file, the position in its region list and what it should be."""
    return {"file": file_id, "pos": pos, "name": region.name,
            "sample": region.sample, "etch_level": region.etch_level}


def resolve_refs(refs, regions_by_file):
    """``(regions, n_missing)`` for saved references.

    ``regions_by_file`` maps file id -> that file's region list. A reference
    is matched by position when the region there is the one expected;
    otherwise by (name, sample, etch level) among regions not yet taken, in
    case a reader's ordering changed. A reference saved before a reader gave a
    sample a better name is matched by its old name
    (``extra["sample_was"]``), at its position first."""
    out, used, missing = [], set(), 0
    for ref in refs:
        regs = regions_by_file.get(ref.get("file"), [])
        pos = ref.get("pos")
        want = (ref.get("name"), ref.get("sample"), ref.get("etch_level"))

        def key(r):
            return (r.name, r.sample, r.etch_level)

        def was(r):
            return (r.name, r.extra.get("sample_was"), r.etch_level)

        hit = None
        at = regs[pos] if isinstance(pos, int) and 0 <= pos < len(regs) else None
        if at is not None and want in (key(at), was(at)) and id(at) not in used:
            hit = at
        else:
            for r in regs:
                if key(r) == want and id(r) not in used:
                    hit = r
                    break
            if hit is None:
                hit = next((r for r in regs
                            if was(r) == want and id(r) not in used), None)
        if hit is None:
            missing += 1
        else:
            used.add(id(hit))
            out.append(hit)
    return out, missing


# -- the results cache -------------------------------------------------------------
def encode_cache(payload, files) -> bytes:
    """The gzip of the results ``payload`` (a JSON-able dict) stamped with the
    layout version and the id, name, size and hash of every source file it was
    made from; what ``read_cache`` checks against the manifest."""
    doc = dict(payload)
    doc["cache_version"] = CACHE_VERSION
    doc["source_files"] = [{"id": f.id, "name": f.name, "size": f.size,
                            "sha256": f.sha256} for f in files]
    raw = json.dumps(doc, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")
    return gzip.compress(raw, 6, mtime=0)


def _gunzip_limited(data: bytes, limit: int) -> bytes:
    """Decompress gzip ``data``, refusing to expand beyond ``limit`` bytes (a
    small crafted file must not fill the memory)."""
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(data, limit + 1)
    if len(out) > limit or d.unconsumed_tail:
        raise ValueError("the cache expands to an unreasonable size")
    return out


def read_cache(path):
    """``(payload, "")`` when the workbook carries results that are still in
    step with it, else ``(None, reason)``. Never raises: the cache is advisory
    (the original files stay the source of truth). It is used only if the
    manifest names it, its bytes match the recorded hash, its layout version
    is known, and the source files it was made from are exactly the manifest's
    (same ids and hashes)."""
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            if not isinstance(manifest, dict) or \
                    manifest.get("format") != FORMAT:
                return None, "not a workbook"
            entry = manifest.get("cache")
            if not isinstance(entry, dict):
                return None, "the workbook has no stored results"
            if entry.get("cache_version") != CACHE_VERSION:
                return None, "the stored results are of another version"
            member = entry.get("member")
            if member != CACHE_MEMBER or member not in names:
                return None, "the stored results are missing"
            data = zf.read(member)
    except (zipfile.BadZipFile, OSError, KeyError, ValueError,
            UnicodeDecodeError):
        return None, "the workbook could not be read"
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        return None, "the stored results are damaged"
    try:
        payload = json.loads(_gunzip_limited(data, CACHE_MAX_JSON)
                             .decode("utf-8"))
    except (OSError, ValueError, zlib.error, UnicodeDecodeError):
        return None, "the stored results are damaged"
    if not isinstance(payload, dict) or \
            payload.get("cache_version") != CACHE_VERSION:
        return None, "the stored results are of another version"
    want = {str(f.get("id")): f.get("sha256")
            for f in manifest.get("files", []) if isinstance(f, dict)}
    have = {str(f.get("id")): f.get("sha256")
            for f in payload.get("source_files", []) if isinstance(f, dict)}
    if want != have or not want:
        return None, "the data files changed after the results were stored"
    return payload, ""


def load_cache(path):
    """The stored results of a workbook (see ``read_cache``) or None."""
    return read_cache(path)[0]


# -- writing -----------------------------------------------------------------------
def save(path, wb: Workbook, preview_png: bytes | None = None) -> list:
    """Write ``wb`` to ``path`` (atomically: a temp file, then a rename).

    Each ``FileEntry.path`` must exist; its size and hash are refreshed. If
    ``wb.cache`` holds a results payload it is stored beside the data (unless
    it is over ``CACHE_MAX_BYTES``). Returns a list of notes for the user
    (things that were left out); usually empty."""
    notes = []
    missing = []
    for f in wb.files:
        if f.members:
            missing += [f"{f.name}/{rel}" for p, rel in f.members
                        if not os.path.isfile(p)]
        elif not os.path.isfile(f.path):
            missing.append(f.name)
    missing += [f"CSV import: {f.name}" for f in wb.csv_imports
                if not os.path.isfile(f.path)]
    if missing:
        raise WorkbookError("These data files can no longer be found:\n  "
                            + "\n  ".join(missing[:20]))
    for f in wb.files:
        if not _ID_RE.match(f.id):
            raise WorkbookError(f"Invalid file id {f.id!r}.")
        if f.members:
            f.size = sum(os.path.getsize(p) for p, _rel in f.members)
            f.sha256 = sha256_members(f.members)
        else:
            f.size = os.path.getsize(f.path)
            f.sha256 = sha256_file(f.path)
    for f in wb.csv_imports:
        if not _ID_RE.match(f.id):
            raise WorkbookError(f"Invalid file id {f.id!r}.")
        f.size = os.path.getsize(f.path)
        f.sha256 = sha256_file(f.path)
    wb.modified = _now()
    wb.created = wb.created or wb.modified

    cache_bytes = None
    if wb.cache:
        cache_bytes = encode_cache(wb.cache, wb.files)
        if len(cache_bytes) > CACHE_MAX_BYTES:
            notes.append(f"The parsed results ({len(cache_bytes) / 1048576:.0f}"
                         f" MB) were not stored in the workbook: too large. "
                         f"The data files themselves are all there.")
            cache_bytes = None

    logo_member = ""
    if wb.logo:
        ext = os.path.splitext(wb.logo)[1].lower()
        if ext not in _LOGO_EXTS or not os.path.isfile(wb.logo):
            raise WorkbookError("The logo must be an existing PNG or JPEG "
                                "image.")
        logo_member = "assets/logo" + ext

    def entry_of(f):
        if not f.members:
            return {"id": f.id, "member": f"data/{f.id}/{safe_name(f.name)}",
                    "original_name": f.name, "original_path": f.original_path,
                    "size": f.size, "sha256": f.sha256}
        base = f"data/{f.id}/{safe_name(f.name)}"
        return {"id": f.id, "session": True, "original_name": f.name,
                "original_path": f.original_path, "size": f.size,
                "sha256": f.sha256,
                "members": [{"path": safe_rel(rel),
                             "member": f"{base}/{safe_rel(rel)}"}
                            for _p, rel in f.members]}

    def csv_entry_of(f):
        return {"id": f.id, "member": f"csv_imports/{f.id}/{safe_name(f.name)}",
                "original_name": f.name, "original_path": f.original_path,
                "size": f.size, "sha256": f.sha256}

    manifest = dict(wb.extra)
    manifest.update({
        "format": FORMAT,
        "format_version": 2 if any(f.members for f in wb.files) else 1,
        "created": wb.created, "modified": wb.modified,
        "created_with": appinfo.NAME,
        "files": [entry_of(f) for f in wb.files],
        "csv_imports": [csv_entry_of(f) for f in wb.csv_imports],
        "logo": logo_member,
    })
    manifest.pop("cache", None)
    if cache_bytes is not None:
        manifest["cache"] = {
            "member": CACHE_MEMBER, "cache_version": CACHE_VERSION,
            "size": len(cache_bytes),
            "sha256": hashlib.sha256(cache_bytes).hexdigest(),
            "files": [{"id": f.id, "sha256": f.sha256} for f in wb.files]}
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".xpsc_", suffix=".tmp", dir=folder)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED,
                             compresslevel=6) as zf:
            def put_json(name, obj):
                zf.writestr(name, json.dumps(obj, indent=2,
                                             ensure_ascii=False))
            put_json("manifest.json", manifest)
            put_json("workbook.json", {k: wb.details.get(k, "")
                                       for k in DETAIL_FIELDS})
            put_json("state.json", wb.state)
            put_json("figures.json", wb.figures)
            put_json("metadata.json", wb.metadata)
            put_json("annotations.json", wb.annotations)
            put_json("holder.json", wb.holder)
            if wb.report:                 # optional: older builds ignore it
                put_json("report.json", wb.report)
            if wb.casa_quant:              # optional: older builds ignore it
                put_json("casa_quant.json", wb.casa_quant)
            for f, entry in zip(wb.files, manifest["files"]):
                if f.members:
                    for (src, _rel), m in zip(f.members, entry["members"]):
                        zf.write(src, m["member"])
                else:
                    zf.write(f.path, entry["member"])
            for f, entry in zip(wb.csv_imports, manifest["csv_imports"]):
                zf.write(f.path, entry["member"])
            if logo_member:
                zf.write(wb.logo, logo_member)
            if preview_png:
                zf.writestr("preview.png", preview_png)
            if cache_bytes is not None:
                zf.writestr(zipfile.ZipInfo(CACHE_MEMBER, (2000, 1, 1, 0, 0, 0)),
                            cache_bytes, compress_type=zipfile.ZIP_STORED)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return notes


# -- reading -----------------------------------------------------------------------
def _read_json(zf, name, default):
    try:
        raw = zf.read(name)
    except KeyError:
        return default
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise WorkbookError(f"{name} in the workbook is damaged ({exc}).")


def load(path, extract_dir) -> Workbook:
    """Read a workbook, extracting its data files (and logo) into
    ``extract_dir``. Only members named in the manifest are read and their
    destination names are sanitised, so a crafted archive cannot write
    elsewhere."""
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise WorkbookError(f"{os.path.basename(path)} is not a valid "
                            f"workbook ({exc}).")
    with zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise WorkbookError(f"{os.path.basename(path)} is not an "
                                f"{EXT} workbook (no manifest).")
        manifest = _read_json(zf, "manifest.json", {})
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise WorkbookError(f"{os.path.basename(path)} is not an "
                                f"{EXT} workbook.")
        version = manifest.get("format_version")
        if not isinstance(version, int) or version < 1:
            raise WorkbookError("The workbook has no valid format version.")
        if version > FORMAT_VERSION:
            raise WorkbookError(
                f"This workbook was saved by a newer version of the app "
                f"(format {version}; this one reads up to {FORMAT_VERSION}). "
                f"Please update {appinfo.NAME}.")

        known = {"format", "format_version", "created", "modified",
                 "created_with", "files", "csv_imports", "logo", "cache"}
        wb = Workbook(created=str(manifest.get("created", "")),
                      modified=str(manifest.get("modified", "")),
                      extra={k: v for k, v in manifest.items()
                             if k not in known})
        details = _read_json(zf, "workbook.json", {})
        wb.details = {k: str(details.get(k, "")) if isinstance(details, dict)
                      else "" for k in DETAIL_FIELDS}
        state = _read_json(zf, "state.json", {})
        wb.state = state if isinstance(state, dict) else {}
        figs = _read_json(zf, "figures.json", [])
        wb.figures = [f for f in figs if isinstance(f, dict)
                      and isinstance(f.get("state"), dict)] \
            if isinstance(figs, list) else []
        meta = _read_json(zf, "metadata.json", {})
        wb.metadata = meta if isinstance(meta, dict) else {}
        ann = _read_json(zf, "annotations.json", {})
        wb.annotations = ann if isinstance(ann, dict) else {}
        hold = _read_json(zf, "holder.json", {})
        wb.holder = hold if isinstance(hold, dict) else {}
        rep = _read_json(zf, "report.json", {})
        wb.report = rep if isinstance(rep, dict) else {}
        cq = _read_json(zf, "casa_quant.json", {})
        wb.casa_quant = cq if isinstance(cq, dict) else {}

        os.makedirs(extract_dir, exist_ok=True)
        for entry in manifest.get("files", []):
            fid = str(entry.get("id", ""))
            member = str(entry.get("member", ""))
            if not _ID_RE.match(fid):
                raise WorkbookError(f"Invalid file id {fid!r} in manifest.")
            if entry.get("session"):
                wb.files.append(_extract_session(zf, names, entry, fid,
                                                 extract_dir, wb))
                continue
            if member not in names:
                raise WorkbookError(
                    f"The workbook is missing the data file "
                    f"'{entry.get('original_name', member)}'.")
            name = safe_name(entry.get("original_name") or member)
            dest_dir = os.path.join(extract_dir, fid)
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, name)
            try:
                with zf.open(member) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
            except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                raise WorkbookError(f"Could not read '{name}' from the "
                                    f"workbook ({exc}).")
            fe = FileEntry(id=fid, name=name, path=dest,
                           original_path=str(entry.get("original_path", "")),
                           size=int(entry.get("size") or 0),
                           sha256=str(entry.get("sha256", "")))
            if fe.sha256 and sha256_file(dest) != fe.sha256:
                wb.warnings.append(f"{name}: contents do not match the "
                                   f"hash recorded when it was saved.")
            wb.files.append(fe)

        for entry in manifest.get("csv_imports", []):
            if not isinstance(entry, dict):
                continue
            fid = str(entry.get("id", ""))
            member = str(entry.get("member", ""))
            oname = entry.get("original_name", member)
            if not _ID_RE.match(fid) or member not in names:
                wb.warnings.append(
                    f"The imported CasaXPS CSV export '{oname}' is missing "
                    "from the workbook and could not be reapplied.")
                continue
            name = safe_name(oname or member)
            dest_dir = os.path.join(extract_dir, "csv_imports", fid)
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, name)
            try:
                with zf.open(member) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
            except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                wb.warnings.append(
                    f"Could not read the imported CasaXPS CSV export "
                    f"'{name}' from the workbook ({exc}).")
                continue
            wb.csv_imports.append(FileEntry(
                id=fid, name=name, path=dest,
                original_path=str(entry.get("original_path", "")),
                size=int(entry.get("size") or 0),
                sha256=str(entry.get("sha256", ""))))

        logo = str(manifest.get("logo", ""))
        if (logo and logo in names
                and os.path.splitext(logo)[1].lower() in _LOGO_EXTS):
            dest = os.path.join(extract_dir, "assets",
                                "logo" + os.path.splitext(logo)[1].lower())
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(logo) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
            wb.logo = dest
    return wb


def _extract_session(zf, names, entry, fid, extract_dir, wb) -> FileEntry:
    """Unpack an experiment folder into ``<extract_dir>/<id>/<name>/`` keeping
    its layout. Every destination is checked to stay inside that folder."""
    name = safe_name(entry.get("original_name") or "experiment")
    root = os.path.realpath(os.path.join(extract_dir, fid, name))
    os.makedirs(root, exist_ok=True)
    members = []
    for m in entry.get("members", []):
        if not isinstance(m, dict):
            continue
        member, rel = str(m.get("member", "")), safe_rel(str(m.get("path", "")))
        if member not in names:
            raise WorkbookError(f"The workbook is missing '{rel}' of "
                                f"'{entry.get('original_name', name)}'.")
        dest = os.path.realpath(os.path.join(root, *rel.split("/")))
        if os.path.commonpath([root, dest]) != root:
            raise WorkbookError(f"Unsafe file name in the workbook: {rel}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        try:
            with zf.open(member) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
        except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
            raise WorkbookError(f"Could not read '{rel}' from the workbook "
                                f"({exc}).")
        members.append((dest, rel))
    fe = FileEntry(id=fid, name=name, path=root,
                   original_path=str(entry.get("original_path", "")),
                   size=int(entry.get("size") or 0),
                   sha256=str(entry.get("sha256", "")), members=members)
    if fe.sha256 and sha256_members(members) != fe.sha256:
        wb.warnings.append(f"{name}: contents do not match the hash recorded "
                           f"when it was saved.")
    return fe


def read_preview(path):
    """The preview PNG bytes of a workbook, or None."""
    try:
        with zipfile.ZipFile(path) as zf:
            return zf.read("preview.png")
    except (KeyError, zipfile.BadZipFile, OSError):
        return None
