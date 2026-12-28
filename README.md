# eXPoSe SpectraDeck

A browser, viewer and exporter for XPS spectra from many instruments. Open one
or several files at once, tick the spectra you want, and they are plotted
immediately — spectra of the same element are **stacked with a y offset** on a
shared panel. Metadata, camera images and a stage map sit alongside; spectra
can be exported to **CSV** or **VAMAS (ISO 14976)**, and PDF output can be
previewed before it is saved.

## Supported files

| Format | Extension | Notes |
|--------|-----------|-------|
| **VAMAS (ISO 14976)** | `.vms` `.vamas` | From any vendor (Kratos/CasaXPS, PHI, SPECS, Thermo, …). Field-by-field parser; handles `NORM`/`MAP`/`SDPSV` modes, regular and irregular scans, several corresponding variables (intensity + transmission) and vendor comment blocks. |
| **Thermo Avantage text dump** | `.avg` (`.avx` text dumps) | Multi-position scans give one region per position; a SnapMap loads as its summed spectrum with the pixels behind it; camera images become pictures, not spectra; header-only dumps (`#empty#`) show as "no data". |
| **Thermo Avantage binary** | `.vgd` (`.avx` binary) | Reverse-engineered OLE2 container (no extra library). Matches the `.avg` of the same data exactly. |
| **Thermo Avantage project with fits** | `.vgp` | Opens the spectra the project uses (its `.DATA` folder of `.VGD` files) with the project's **fitted peaks and background** drawn and quantified like a CasaXPS fit. Decoded from real projects and checked against the data of each (peaks, including their asymmetric tails, sit on the data to about 1 % of the range at the right absolute scale); the peak function is Avantage's own (from its manual), flagged approximate because which of its forms a project used is inferred, and a "Smart" background is drawn as Shirley and said so on the plot. No relative sensitivity factors are read from a project. |
| **Thermo Avantage experiment** | a folder, or `.VGX` | Opens the whole experiment as one session (samples, analysis points, scans in run order, camera images, SnapMaps): see [Avantage experiments](#avantage-experiments-camera-images-and-snapmaps). |
| **PHI / ULVAC-PHI MultiPak** | `.spe` | Intensities are counts per second, as stored. |
| **Scienta Omicron SES** | `.txt` | Detector/angle columns are summed to one spectrum. |
| **Kratos Vision** | `.kal` | Includes the transmission function. Files that don't record the X-ray source stay on a kinetic-energy axis (a warning says so). |
| **Kratos Vision2 dataset** | `.dset` | The binary Vision2 writes, read directly (no DumpDataset step); gives the regions of its `.kal`. A setting whose Kratos constant has not been met yet is left out with a warning, never guessed; a `.dset` that holds only the index says so. |
| **Kratos ESCApe** | `.experiment` | Undocumented binary container; best-effort reverse engineering. |
| **NeXus** | `.nxs` | Needs the optional `h5py`. A beamline NEXAFS scan (Diamond B07 / GDA): one spectrum per detector channel, photon energy against current, named by detector (which channel is electron or fluorescence yield is not in the file, so none is claimed). Not normalised unless you tick *Ring-current scaling* (each point is scaled to the mean ring current of its scan) or save an edge normalisation (*Tools ▸ NEXAFS edge step…*: pre- and post-edge lines with the step set to 1, or a pre-edge line subtracted and the maximum set to 1, as in a spreadsheet template); analyser (NXxps) spectra in a `.nxs` are read too (checked on files this application wrote, not on an instrument's own; fits are not read back). |
| **XPSView session** | `.xpsv` | Spectra, CasaXPS fits, positions and pictures of a session saved by XPSView / HarwellXPS (read only). The counts are the instrument's; the charge correction XPSView stores inside the energy axis is taken back out and kept as a correction, so the axis matches the original file. A photon energy edited by hand is replaced by the source's own value and said so; the report text, figures and analyses in the session are not read. |
| **Numbers in columns** | `.csv` `.asc` `.txt` `.dat` `.tsv` `.xy` `.xlsx` | Any spectrum saved as plain columns (what *Surface Science Spectra* asks for, and most programs export), the SPECS `.xy` export (its header gives the excitation and pass energy) and Excel workbooks (needs the optional `openpyxl`). Tab, comma, semicolon or space separated, with or without a header; the CSV this program writes comes back spectrum by spectrum; an *Import* dialog checks the columns before loading: see [Columns of numbers](#columns-of-numbers-csv--asc--txt). |

Files are recognised by **content**, not only by extension, so renamed files
still open. Every loaded format can be exported to CSV or VAMAS, which makes the
app a converter (e.g. Thermo `.avg` → VAMAS). Binding energy is *hν − kinetic
energy* (not charge-corrected) whenever the photon energy is known.

## Files

| File | Purpose |
|------|---------|
| `spectradeck.py` | the application window and dialogs |
| `readers/` | one reader per format plus the registry that picks one (`readers/__init__.py`); `thermo_experiment.py` / `thermo_vgx.py` open an Avantage experiment folder |
| `columntext.py`, `readers/column_text.py`, `columnimport_ui.py` | plain columns of numbers (CSV / ASC / TXT): finding the table, the column guesses, the reader and the import dialog |
| `snapmap.py`, `snapmap_ui.py`, `snapmapfig.py` | SnapMap pixels (a spectrum at every pixel), the map viewer and its dialog, and the view as data (areas, mosaic, element views) with the one drawing used for pictures and report figures |
| `snapshot.py` | camera-image geometry: stage position ↔ picture pixel |
| `exporters.py` | CSV, VAMAS and metadata (CSV/PDF) writers |
| `nexus_export.py`, `nexus_settings.py`, `instrument_ui.py` | NeXus NXxps (`.nxs`) writer (h5py) and the per-file instrument settings it uses |
| `workbook.py`, `workbook_ui.py` | the `.xpscontainer` experiment workbook and its dialogs |
| `report.py`, `pdfstyle.py` | the experiment report PDF (contents, bookmarks, section footer) and its typeface and colours |
| `pptx_export.py` | the PowerPoint export (python-pptx): contents, dividers, quantification, figures |
| `reportspec.py`, `reportgen_ui.py` | what a report contains and in what order (one choice for the PDF, the slides and the hand-over), and the Report generator dialog |
| `covers.py`, `assets/covers/` | the cover pictures of the report and the slides |
| `quant.py`, `resultspages.py` | atomic percent from CasaXPS fits, and its tables and depth-profile charts for the report and the slides |
| `timing.py` | how long an analysis took (counting time, span, overhead) |
| `imagepages.py` | camera-picture sheets and SnapMap pages, drawn once for the PDF report and the slides |
| `mosaic.py` | stitching overlapping camera pictures into one mosaic (stage positions, matched where they overlap, blended) |
| `methods.py` | the methods text, written from what the files record |
| `handover.py` | the hand-over ZIP (report, spectra, figures, metadata, README, checksums) |
| `htmlbrowser.py`, `viewer/` | the offline HTML data browser (payload builder and the page: template, CSS, JavaScript) |
| `annotations.py`, `calibration.py`, `xpslines.py`, `assets/xps_lines.json` | your edits (names, notes, metadata, BE shifts, peak markers), calibration maths and the element-line table |
| `importplan.py` | choosing between `.avg` / `.vgd` (or `.kal` / `.dset`) copies of the same data |
| `viewdata.py`, `metasummary.py` | plot-view and metadata-tidying helpers |
| `themes.py` | design tokens and colour themes |
| `plotstyle.py`, `plotstyle_ui.py` | the plot style (fonts, lines, ticks, grid, legend, titles, ranges, image size), its presets and its dialog |
| `lineshapes.py`, `casafit.py` | CasaXPS fits from VAMAS: line shapes, backgrounds, parsing and reconstruction |
| `sputter.py`, `sputter_ui.py` | sputter settings, fluence and depth axes |
| `vamasmeta.py` | metadata carried in VAMAS comments |
| `vamasspell.py`, `casaexport.py` | plain characters in VAMAS files; KherveFitting and Avantage fits written as CasaXPS fits |
| `elements.py`, `reels.py`, `iss_ui.py` | ISS element identification, REELS band gap and their dialog |
| `holder.py` | holder-photo geometry: stage position → photo pixel, calibration nudges, marker picking |
| `fonts.py`, `assets/fonts/` | bundled fonts: IBM Plex Sans (the default), Plex Serif / Mono, Inter, Source Sans 3, STIX Two Text (SIL Open Font License) |
| `splash.py`, `about_ui.py`, `appinfo.py`, `assets/splash.png` | the start-up splash, the About box, the app name / version / link, and the picture you supply |
| `crashlog.py` | the error log (`~/.spectradeck.log`) and the *Something went wrong* box |
| `ribbon.py`, `icons.py` | the tabbed toolbar and the icons drawn in code for it |
| `pdf_preview.py` | in-app PDF preview (PyMuPDF) |
| `launch.py` | one-step launcher (creates a venv, installs deps, starts the app) |
| `requirements.txt` | Python packages (matplotlib, Pillow, reportlab, PyMuPDF, python-pptx) |
| `run.bat` / `run.sh` | double-click launchers for Windows / macOS + Linux |
| `tests/` | unit tests (`python -m unittest discover tests`; the browser's JavaScript is also tested when Node.js is installed) |

Keep all of these in the same folder.

## Quick start

**Windows**

1. Install Python 3.8+ from https://www.python.org/downloads/ and tick
   *“Add python.exe to PATH”* during setup.
2. Double-click **`run.bat`**.

**macOS / Linux**

```bash
chmod +x run.sh        # first time only
./run.sh
```

On the first launch it builds an isolated environment in `./.venv` and installs
the packages in `requirements.txt` (an internet connection is needed once).
Later launches start immediately. Nothing is installed into your system Python.
The launcher re-installs automatically if `requirements.txt` changes.

## Manual launch (optional)

```bash
python launch.py            # Windows
python3 launch.py           # macOS / Linux
```

| Flag | Effect |
|------|--------|
| `--setup-only` | build the environment but don’t start the app |
| `--reinstall`  | rebuild the environment from scratch |
| `--check`      | report environment status and exit |

## Portable Windows build (no Python needed)

`python build_exe.py` makes `dist/SpectraDeck/` (and `SpectraDeck-<version>-win64.zip`): `SpectraDeck.exe` plus an `_internal` folder holding the Python runtime and every library as `.dll` / `.pyd` files. Unzip it anywhere and double-click the exe; nothing is installed. The build uses its own `./.buildvenv` (from `requirements-build.txt`), never `./.venv`.

- Settings are kept in your user folder as usual. Put an empty file called `portable.txt` next to the exe to keep them in a `data` folder beside it instead (a USB stick carries its own settings).
- The exe is not code-signed, so Windows may say *Windows protected your PC*: choose *More info*, then *Run anyway*.
- Releases: pushing a tag such as `v1.0.1` runs `.github/workflows/release.yml` (tests, `build_exe.py`) and attaches the zip to that GitHub release; *Run workflow* on the Actions page builds one without releasing.
- Prefer source? `run_portable.bat` uses a full python.org install copied into a `python` folder beside it (it includes tkinter), otherwise it behaves like `run.bat`.

## Using the app

One workspace window: the **file tree** on the left, a large **plot** in the
middle, and an **info column** on the right (Details above an
Images / Stage map notebook). Drag any splitter; sizes are remembered.

Under the menu bar is a **tabbed toolbar**: *Home* (open, workbook, save,
export, image), *Analyse* (calibrate, identify peaks, ISS / REELS, sputter,
SnapMap, rename, notes), *Report* (details, figures, report PDF, slides,
hand-over ZIP, HTML browser, PDF previews) and *View* (theme, plot style, the
Files / Details panes, focus, expand / collapse, untick). Every button is a
shortcut for a menu command, so the menu bar still holds everything; buttons
that need spectra are dimmed until a file is open. Double-click a tab (or use
the arrow at the right) to fold the toolbar down to the tab row and give the
plot the height back; the tab and fold state are remembered.

**Splash and About.** A splash screen with your picture shows while the
program starts; click it or press Esc to close it. Put the picture at
`assets/splash.png` (PNG, JPG or GIF; any size, it is scaled to at most 60 %
of the screen; the same file is shrunk for the window icon). An optional
`assets/about.png` replaces it in the **Help → About** box, which also shows the
version, a link to the project page, the libraries in use and a *Copy version
info* button for bug reports. Without a picture both show just the name.
Start with `--no-splash`, or untick *Help → Show splash screen at start*, to
skip it.

**Sharp text on scaled screens (Windows).** On a 125–200 % display Windows
stretches a program that has not said it can draw at the real pixel density,
which blurs text. *Help → Sharp text on scaled screens* (or `--dpi-aware`; the
setting is `dpi_aware`) turns that on at the next start. It is off by default
because a few parts of the layout are sized in pixels for 100 %; if something
looks wrong, untick it or start once with `--no-dpi-aware`.

**When something goes wrong.** An error the program did not expect is written
to `~/.spectradeck.log` (it keeps the last few hundred KB) and shown in a
*Something went wrong* box with a *Copy details* button (version, library
versions and the traceback) to paste into a bug report; you can carry on
working. A file the program does not recognise says what it looks like and
lists the formats it reads; opening a folder says how many other files it
skipped.

1. **Open** (or File menu) → *Spectra files…* to load several files of any
   supported format, or *Folder…* to load every recognised file in a folder.
   Each file is a top-level node in the tree. (A folder from a Thermo Avantage
   experiment, or its `.VGX`, opens as **one experiment**: see below.) If a selection or folder holds
   the same dataset as both `.avg` and `.vgd` (Avantage), or as both `.dset` and
   `.kal` (Kratos Vision2 and its DumpDataset text), you are asked which to
   import (`.avg` / `.dset` are pre-selected; *Remember my choice* stops the
   question for that pair of formats, and File → *Forget my choice for duplicate
   files* brings it back). A folder's own index-only
   `.dset` (the experiment-level file with no spectra) is skipped.
2. Every node that holds spectra has a **tick box** (click it, or press
   **Space**). Ticking a sample, region folder or whole file ticks everything
   under it; a partly-ticked parent shows a bar. **Filter** narrows the tree
   (ticks are kept). Right-click a row to tick/untick a subtree, export from
   there down, or remove a file.
3. **Ticked spectra are plotted at once, and the tree is the legend.** Spectra
   sharing an element name (every *C 1s*, across samples and across files) are
   drawn on **one panel, stacked with a y offset**; other elements get their own
   panels. A ticked box in the tree is a **swatch in the trace's colour**: one
   colour per file when several files are loaded (otherwise per sample), and a
   fading ramp of one hue for long stacks such as depth profiles. Stacked panels
   have no y-ticks: a scale bar gives the intensity scale, and each trace is
   labelled at its right-hand end. The selected spectrum is drawn heavier.
   A sample holding a single spectrum appears as one row. View controls:
   * **Group by** — *Element name*, *Energy range* (spectra whose x-ranges
     overlap by at least half share a panel), or *Element, per sample* /
     *Element, per file* (one panel per depth or time series).
   * **Normalise** — *None*, *Max = 1*, *Area = 1*, or *At cursor* (click a panel
     to set an energy; every spectrum in it is scaled to match there), or
     *Range* (the intensity at a low- and a high-binding-energy point: the
     lower of the two becomes 0 and the higher 1; the data's own ends until
     you click a panel to move the nearer end point, right-click to reset).
   * **Offset** — the gap between stacked traces (0 overlays them);
     **Reverse stack** flips the order.
   * **View** — *Stack* (the default), *Waterfall 3D* (energy, trace and
     intensity in a rotatable 3-D plot) or *Heatmap* (intensity as colour
     against energy and trace, with a colour bar). Both also honour
     **Normalise**, the panel paging and the trace window, and print to PDF.
   * **Z axis** (waterfall / heatmap) — what the trace axis shows: *Auto*
     (etch time if the file recorded it, else etch level, else acquisition
     time, else trace order), or pick one. Traces are ordered by it, surface /
     earliest first; if it is unavailable for a group the status bar says what
     was used instead.
   * **Colour** — *Theme default* keeps the current theme's colours. Pick a
     scale (Viridis, Plasma, Magma, Inferno, Cividis, Turbo, Coolwarm, Greys,
     Blues, YlOrRd) to colour the heatmap's intensity and to spread the traces
     of a stack or waterfall along the scale (by their place in the series, so
     a depth profile runs from surface to bulk); **Reverse** flips it. The tree
     swatches follow, so the tree stays the legend. Ends of a scale that would
     vanish into the plot background are trimmed. With a scale chosen, traces
     are no longer coloured per file / sample. **Black (single colour)** is the
     last choice: every trace in one colour (black; on a dark theme the theme's
     text colour, so it stays visible), a heatmap then uses Greys, and
     **Reverse** does nothing. For black *points* only, pair it with the
     *Data points* preset of Plot style. Overlaid traces without an offset look
     the same in this mode.
   * **Axes** — colour of the axis lines, ticks and labels: *Theme default*,
     *Black*, *White* or *Custom…*. A choice that would be hard to see on the
     current background (black on Dark, white on Light) is ignored and the
     status bar says so. PDFs ignore *White*.
   * **Energy** — *Binding* or *Kinetic* (KE = hν − BE; needs the photon
     energy, otherwise the spectrum stays on binding energy and the status bar
     says so). **KE top axis** mirrors the binding-energy axis along the top as
     kinetic energy.
4. **How many, and scrolling.**
   * **Panels per page** — Auto, 1, 2, 4, 6, 9, 12 or 16. Scroll the panels with
     the mouse wheel, the scrollbar beside the plot, PageUp/PageDown, Home/End or
     the Prev/Next buttons.
   * **Traces per panel** — All, or a number (3–100, or type your own). For a long
     stack (say a 200-level depth profile) each panel then shows a window of
     that many traces; slide it with **Shift + wheel** or the *Traces* slider
     under the plot.
5. **Selecting** a row (rather than ticking it) fills the **Details** panel
   (sample, acquisition and region, copyable) and the **Images** / **Stage map**
   tabs, which only appear when the loaded files have images or stage positions. *Overlay
   positions* on a photo needs a **Calibrate…** step. The calibration panel
   works live: tick *Flip X / Flip Y*, nudge the markers with the arrows,
   rotate or spread them, or type exact values (image centre in mm, mm per
   pixel, rotation) and watch the markers move onto the samples. The
   calibration is saved **in the workbook** (the last one used also seeds new
   workbooks). Markers carry a halo so their names stay readable over any
   photo; **click a marker** (on the photo or on the Stage map) to select that
   sample in the tree. Select several
   rows (or a whole sample or file) and Details is tidied: what is the same for
   all of them (photon energy, lens mode, …) is stated once, and settings that
   differ are grouped by value — e.g. *Pass energy: 40 · Mo 3d, S 2p, C 1s /
   160 · Survey*. The metadata PDF does the same per sample.
6. **Colour themes** — *Light* (the default), *Dark* (the plot sits recessed
   below the chrome, like an instrument screen), *Midnight*, *Solarized Light*,
   *High contrast*, and *System* (the native OS look). Change them from the
   **Theme** box or View → Colour theme; the choice is remembered. Every theme
   has its own colour-blind-safe data palette and meets WCAG AA text contrast
   (checked by the tests). The native Windows menu bar and message boxes can't
   be recoloured. PDFs always print on white.
7. **Layout** — **Files** and **Details** in the toolbar show or hide the side
   panels, and **Focus** (F11) hides both so the plot fills the window. Hover a
   control for a short explanation.
8. **PDF** — *Preview spectra* and *Preview metadata* show the PDF inside the
   app (page navigation, zoom, **Save as…**, *Open in viewer*). The spectra
   preview lets you change panels per page, portrait/landscape and whether to
   use only the traces currently in view; **Save as…** writes exactly what you
   see. Without PyMuPDF the PDF opens in your default viewer instead.
9. **Export** — *Ticked spectra to CSV / VAMAS / NeXus* writes exactly what is ticked.
   The CSV is UTF-8 with a byte-order mark (so Excel shows α and µ in names);
   *File → Add a provenance header to CSV exports* puts a few `#` lines first
   (the program and version, the date, the source files, whether your renames and
   shifts are applied), off by default because a plain CSV reader does not skip them.
   Shortcuts: **Ctrl+O** open files, **Ctrl+Shift+O** open a folder, **Ctrl+E** export
   dialog, **Ctrl+S** save the workbook, **Ctrl+Q** quit; menu entries that need
   spectra are dimmed until some are open.
   The NeXus file (`.nxs`, NXxps, needs the optional `h5py`) has one entry per
   spectrum with the instrument settings, the charge correction and any CasaXPS
   fit; fields the instrument file never recorded are left out, not guessed.
   *Tools ▸ Instrument settings (NeXus)…* lets you state them once per file (source
   type, analyser schemes, detector, work function, operator, time zone …) so the
   `.nxs` also passes strict NXxps validation; what you enter wins over the file.
   *Regions and levels…* opens the export dialog (pre-set to your ticks) for
   picking regions or depth-profile levels. VAMAS output is CasaXPS-compatible:
   a kinetic-energy abscissa with **Intensity** and the spectrometer
   **Transmission** function as corresponding variables (toggle it off in the
   dialog). *Metadata to CSV / PDF* saves per-sample acquisition metadata; with
   several files open, select a row of the file you want first.

## Editing, calibration and element labels (Tools menu)

Nothing here changes the instrument files: your edits are stored beside the
data (in the workbook) and applied when you plot, export and report.

* **Rename** (F2, or right-click a sample / region): give samples and regions
  display names; the original name is always kept and shown in Details.
  **Notes…** adds free text to a sample or region.
* **Edit metadata**: double-click a value in *Details* (or right-click → Edit
  value / Add field / Reset). Edited values carry a ✎ mark and flow into the
  PDF, PowerPoint and CSV.
* **Calibrate binding energy…**: pick a reference spectrum, find the peak
  (or click it on the plot), choose the reference (C 1s 284.8, Au 4f7/2
  83.95, Ag, Cu, Fermi edge or your own value) and apply the shift to a
  region, a sample or a whole file. Plots, CSV and VAMAS exports use the
  shifted energies (VAMAS carries the shift through the source energy, so
  kinetic energies are unchanged), and the report gets a calibration
  statement.
* **Identify peaks…** (works with the toolbar's zoom or pan tool switched on:
  a click is a click, a drag still zooms; right-click opens the panel menu
  too): click a survey peak to list candidate element lines,
  add the one you want as a marker, or **Auto-label** every peak. Markers
  follow BE shifts and the KE axis. A spin-orbit doublet is named once by
  default (**Ti 2p**, **Au 4f**); tick *Show spin-orbit components* to get
  2p3/2 / 2p1/2 instead (the choice is remembered; the HTML page has the same
  box). Only lines the photon energy can reach are offered (a Mg Kα source
  does not list a 1 300 eV level; deeper levels appear for Ag Lα and harder
  sources). Line positions are approximate (typical values, chemical shifts of
  a few eV are normal); edit `assets/xps_lines.json` to change or extend them:
  the table is Thermo Avantage's own library, plus lines it lacks (lanthanide
  and actinide levels, deep levels) taken from the X-ray Data Booklet table
  that ships with KherveFitting and tagged `src: orange`.
* **Cursor read-out** (status bar): BE, KE and intensity under the pointer.
* **Comforts**: File → *Open recent*, *Save plot image…* (PNG / SVG / PDF, any
  size and dpi), drag files or folders onto the window (needs the optional
  `tkinterdnd2`, which the launcher installs when it can), a progress box with
  **Cancel** when loading many files, and ▶ / ← → to play through the traces
  (set *Traces* to 1 to step through depth levels one at a time).

## Experiment workbooks (`.xpscontainer`)

The **Workbook** menu saves everything about an experiment in one file that
you can reopen at any time (or double-click / pass on the command line):

* the **original data files**, byte-for-byte (so the workbook is
  self-contained and the originals can be moved or deleted), with SHA-256
  hashes as provenance; files are re-read on opening, so reader improvements
  apply to old workbooks. An Avantage experiment is kept as its whole folder
  layout (it can be large: the camera images and SnapMaps are the bulk, and
  you are warned above 500 MB); workbooks without one are still readable by
  older copies of the app;
* the **look**: what is ticked, view, grouping, normalisation, energy scale,
  colour scale, axis colour, panels/traces and "At cursor" energies;
* **Details and notes** — title, customer, reference, operator, date, a free
  text summary and a letterhead logo;
* **Figures** — any number of named looks with captions. The quickest way to
  make one: **right-click the plot → *Save this view as a figure…*** (also
  Workbook → *Save current view as a figure…*, or *Add current view…* in the
  Figures dialog). A figure keeps the **zoom** of every panel you had zoomed,
  so the report page, slides, Word and the hand-over PNGs show that range;
  recall, update, rename, reorder or delete them in the dialog;
* a snapshot of the acquisition metadata and a preview image.

Save with **Ctrl+S**; the title bar shows `*` for unsaved changes and closing
asks whether to save. The file is a ZIP archive with JSON and the original
files inside, so it can be inspected with any zip tool and never runs code.

**Metadata layout.** The metadata PDF and the report's metadata section use
portrait A4 pages and lose nothing: settings that are the same for every
region (photon energy, lens mode, …) are stated once at the top, settings that
are constant within a sample (stage position, date, …) sit on that sample's
line, and the rest is a compact scan table (pass energy, step, dwell, scan
range, points, acquisition time). Samples flow one after another instead of
one per page. A depth profile is one row per region — e.g. *levels 0–60 (61),
etch 0–1800 s, 30 s steps* — but only where that reproduces every level
exactly; otherwise (irregular etch times, per-level timestamps) a compact
"per-level details" table lists every level. The metadata CSV still has one
row per region and level.

**Report generator** (Workbook menu → *Report generator…*, or Report ▸ Generator
on the ribbon) is where you say what a report contains. Tick the sections and
put them in the order you want; the same choice is used for the **PDF report**
(*Save PDF…*), the **PowerPoint deck** (*Export PowerPoint…*), the previews and
the report inside the hand-over package, is remembered, and is saved with the
workbook. Sections, in the default results-first order:

* **Cover page** — logo, title, customer, reference, operator and date, under a
  **cover picture** you choose on the *Cover* tab: five designs drawn from one
  accent colour (spectrum ribbon, band, minimal, your own data, peak map), a
  picture of your own (or one you drop in `assets/covers/`), or none, in one of
  six accent colours or your own, and the **font** of the PDF's text (IBM Plex
  Sans by default; also Source Sans 3, Inter, IBM Plex Serif or STIX Two Text —
  slides and Word keep Calibri). Presets never change the cover.
* **Contents** — the sections and their pages (slides), with the real numbers;
  the PDF also gets bookmarks. The PDF and the slides get a divider page /
  slide before long sections (*Options* tab), the PDF marks its audit sections
  (metadata, files) with a small "Appendix" label, and every slide is numbered
  "n of N".
* **At a glance** — right after the Contents, one block of single-line facts:
  files, samples and spectra, format, instrument, operator, dates, counting
  time, the elements quantified, and what else is in the report. A line is
  only written when the files record it. It can be ticked off like any other
  section (PDF, slides and Word follow together); a report saved before it
  existed keeps it off.
* **REELS energy scale** — Avantage REELS files (`.VGD` / `.avg`) are recognised as REELS and opened with each spectrum's elastic peak already moved to the primary beam energy the file records (1000 eV); *ISS / REELS ▸ REELS energy scale* shows, removes or repeats it (and can enter a primary energy a file does not record), and the *REELS axis* box draws the energy lost from the peak: 0 eV at the peak, increasing to the right (the default for REELS spectra).
* **REELS analysis** — after the Quantification, when you have measured REELS
  π / (σ+π) ratios (Tools ▸ ISS / REELS…): one table of the ratio, the peak
  positions, the two areas and the sp² fraction against your own HOPG (and
  diamond) reference, with the windows used and the problems marked †. The
  same table is the CSV of *File ▸ Export REELS ratios → CSV…* and of the
  hand-over package; samples that repeat one another (the groups of the
  Quantification tab, also reachable from the ratio tab) get the mean, sd and
  n of the ratio, the sp² fraction and the peak positions; a report saved
  before it existed keeps it off.
* **Summary**, then **Quantification** — atomic percent from CasaXPS areas and
  sensitivity factors: a table per sample (with chemical states) or, for a depth
  profile, a chart and a table by level. A region fitted in more than one
  spectrum is counted once (the dedicated scan, not the survey), an element
  counted from two lines is flagged, and no transmission correction is applied;
  the pages say so. Each sample can be ticked separately.
* **Figures** — one page set per saved figure (drawn on white with its caption);
  with none saved the current view is used.
* **Camera pictures, SnapMaps and image maps** — see below; each picture and map site can be
  ticked separately, and overlapping pictures can also be **stitched into a
  mosaic** (*Options* tab).
* **Timing** (after Methods) — first start, last finish, time in use,
  counting time and what was not counting (moves, settling, sputtering, dead
  time), the counting time of each sample, and a note when the files do not
  record something (a Kratos file records when a run started, not when it
  ended, so it gets the shorter version). Off in reports saved before it
  existed.
* **Methods**, **Energy calibration**, **Acquisition metadata** (the tidied
  metadata of every file) and **Data files** (with checksums; the *Options* tab
  can leave them out) — the audit trail, last.

Built-in presets (*Everything*, *Customer report*, *Quick look*, *Audit trail*)
and your own saved ones fill the ticks in one go. Sections with many items
(figures, pictures, files, samples) open with a double-click, and **All / None**
ticks the items of the selected section. The PDF needs `reportlab` and `pymupdf`,
the deck `python-pptx` (installed by the launcher); slides use plain PowerPoint
text and tables, so you can restyle them freely.

A figure slide is a high-resolution picture with an editable caption and speaker notes describing the look and the spectra shown.

**Camera pictures, SnapMaps and image maps in the report and slides.** When the loaded
files have them (an Avantage experiment, or Kratos imaging maps), the report gets pages after the
metadata and the deck gets slides before the figures:

* **Mosaics**: pictures that overlap (say, several points along a row) are
  also joined into one large picture. They are laid out by their stage
  positions, then matched to each other where the overlap has enough detail to
  match (a few pixels of correction), and blended without a seam; the analysis
  points and map outlines are drawn on it. Where a picture was taken twice
  (before and after a pass) the later one is used. A note on the page says how
  many overlaps were matched.
* **Camera pictures**: six to a report page (three to a slide), each with the
  analysis points that fall in it (its own highlighted), the outline of any
  SnapMap taken there and a scale bar. Both pictures of a point (before and
  after a pass) are shown, so beam damage is visible.
* **One page (slide) per SnapMap site**: the camera picture taken there beside a
  grid of element maps, each the counts in the window round that element's
  strongest peak (the window is in the title), with its own colour bar scaled
  from the 1st to the 99th percentile. The colour scale is the one chosen in the
  SnapMap viewer. The speaker notes list the windows.
* **Image maps** (Kratos stigmatic images): the images of each stage position,
  in acquisition order, twelve to a page (slide), with the position in each
  title when a page holds more than one. Each image has its own colour scale
  and colour bar, and a scale bar marked *approx.* because the file does not
  record the field of view. A position can be ticked separately.

Names, notes and energy shifts you set are applied. Camera slides are JPEG (the
deck stays a few MB); the report keeps the pictures at 640 px wide. The
hand-over ZIP's report includes these pages too. They need matplotlib and
Pillow; pictures are not repeated per figure, and each picture or map site can be ticked separately in the Report generator.

**Methods text.** *Workbook → Details…* has a **Methods** box holding a
paragraph written from what your files actually record: instrument and
source, pass energies (surveys and high-resolution scans kept apart), step
sizes and dwell times, lens mode, charge neutraliser, sputtering, depth
profiles, the dates, and your binding-energy calibration statement. A setting
a file does not record is left out, never guessed. Edit the text to use your
own wording (*Regenerate* brings the automatic text back; text you leave
untouched keeps following the data). It appears on the report cover, on a
*Methods* slide, in `methods.txt` and in the data browser.

**Hand-over package** (Workbook menu → *Hand-over package (ZIP)…*) puts an
experiment in one ZIP for a customer or collaborator: the report PDF, the
methods, **one VAMAS and one CSV file per sample** (plus a NeXus file when h5py is installed) (display names and energy
shifts applied), the metadata as CSV, every saved figure as a PNG, optionally
the interactive data browser and the workbook itself, a `README.txt` listing
it all, and `SHA256SUMS.txt` (`sha256sum -c SHA256SUMS.txt` checks the
contents). Tick what to include in the dialog.

**Interactive data browser** (Workbook menu → *Interactive data browser
(HTML)…*) writes **one self-contained `.html` file** that anyone can open in a
modern browser, offline, with nothing to install. It holds every spectrum and
lets the reader filter the sample list, tick spectra to plot them (stacked or
overlaid, normalised, binding or kinetic energy, drag to zoom, hover for
values), step through depth levels one at a time, read the acquisition
metadata, notes and methods, look at your saved figures with their captions,
see the holder photo with the analysis positions (click a marker to select
that sample) and download the ticked spectra as CSV. It has light, dark and
print styles. The data are compressed inside the file; it uses no libraries and
makes no network requests.

For an Avantage experiment it also holds the **camera images** and **SnapMaps**:

* **Camera images** tab: each picture (shrunk to 800 px, JPEG) with the analysis
  points that fall in it, the outline of any SnapMap taken there and a scale bar.
  Click a marker to select that sample; selecting a sample in the list brings up
  its picture.
* **SnapMaps** tab (or the small *map* button beside a SnapMap in the list): the
  same viewer as in the app. Drag across the spectrum to choose the energy window
  and the map redraws; drag a box (or click a pixel) for that area's spectrum
  against the whole map's; switch element (the area is kept); choose the colour
  scale; remove a sloping background; lay the map over the camera image; download
  the map values or the spectra as CSV. The pixels are stored as counts in steps
  of 1/8 (well below the counting noise), compressed. A whole point's eight maps
  add roughly 7 MB; if the maps would pass 40 MB the energy channels are summed
  in twos, then fours, and as a last resort the last maps are left out, and the
  dialog that reports the saved file says so.

For Kratos data it also holds the **imaging maps** (single-energy images) in an
**Image maps** tab, the same viewer as in the app: step through the maps (◀ ▶,
the slider or the list), narrow them to the same stage position (a focus series,
opened on by default when the stage height varies), the same energy or all of
them, choose the colours, a shared colour range and a smoothing, drag a box (or
click a pixel) for that area's mean counts, and see that mean, or the image
sharpness, against stage height, time or frame number. *Map CSV* and *Table CSV*
download the counts as recorded. The pixel size is approximate (see above) and the
page says so. A file of images only opens on this tab. The pixels are stored as
whole counts (exact), compressed: about 50 to 70 KB a map.

## Plot style

**View → Plot style…** (or the *Style…* button under the plot controls) opens
one dialog for how plots *look*: font (the bundled IBM Plex Sans / Serif /
Mono, Inter, Source Sans 3 and STIX Two Text, or any installed font) and sizes, line width / style, markers,
fill under traces, frame (open or box), tick direction / length / minor ticks,
grid, panel titles and axis labels (or your own text), y units, energy and
intensity ranges, trace labels (at the end of each trace, a legend box or
none) and the size and resolution of saved images. Changes apply at once and
reach the screen, **PDFs**, **slides** and **Save plot image…** (PNG / SVG /
PDF). An energy range applies only to panels it reaches, so one C 1s window
can sit on a page that also shows O 1s.

Pick a **preset** (*Journal (compact)*, *Presentation (large)*, *Data points*,
*Filled peaks*, …) or save your own with *Save as preset…*. The current style is
remembered between sessions, saved in the workbook and stored with **each saved
figure**, so a figure keeps its look in the report even after you change the
live plot.

## Stacked / waterfall / heatmap plots

There is no separate plotting window: tick several spectra — e.g. depth-profile
levels, or the same region across samples and files — and they stack on one
panel. Combine with *Normalise → At cursor* to compare peak-shape changes.
Switch **View** to *Waterfall 3D* or *Heatmap* to see a whole depth or time
series at once; use *Group by → Element, per sample* to keep each sample's
series on its own panel.

## Sputter settings, depth and fluence

**Tools → Sputter settings…** holds the ion gun settings of each depth profile:
ion and charge state, energy, current (pA–mA), raster size and etch rate. They
are prefilled from the file where it states them (a Kratos depth profile
records the beam, e.g. *5 keV Ar+*; PHI and Avantage files are read where they
carry ion-gun properties) and you fill in the rest — **nothing is guessed**,
and a bare number whose unit is unknown is left for you. With them the *Z axis*
of a waterfall or heat map can be **Depth (nm)** (etch rate × etch time) or
**Fluence** (ions/cm² = current × time ÷ (charge × e × raster area)). Asking for
one that cannot be worked out says what to enter, e.g. *"enter the etch rate in
Tools ▸ Sputter settings"*. The settings are kept in the workbook per sample,
appear in the metadata (per level: depth and fluence) and in the methods text.

## VAMAS that keeps its metadata

VAMAS has no fields for most acquisition details, so an exported `.vms` now
carries them in its comments: a delimited block
(`=== eXPoSe SpectraDeck metadata ===` … `=== end of … ===`) in the file header for the
instrument-wide entries and in each block comment for that spectrum — lens
mode, aperture, neutraliser, ion gun, dates, stage position, depth level and
etch time, sputter settings, your notes and energy shift. Other software just
shows it as text. **Reading such a file back restores it** (instrument, dates,
positions, depth profile, sputter settings), while values VAMAS stores exactly
(photon energy, pass energy, dwell, step) are never taken from the text. Files
without the block read exactly as before. The abscissa start, step and photon
energy are now written to 10 significant digits (they were 6), so a re-read
spectrum matches the original to the last digit.

## CasaXPS fits

A VAMAS file saved from CasaXPS after peak fitting carries the fit in its block
comments (regions, backgrounds, components, INDEX chemical-state groups, the
`Calib` binding-energy offset). Opening such a file shows the fit under any
panel that holds **one spectrum**: tick *Components*, *Envelope* and/or
*Background* in the **Fit** row under the plot controls. A depth profile keeps
one fit per level (each block its own), so stepping through levels shows each
level's fit where it has one. Components are coloured by their CasaXPS INDEX:
INDEX 0 is the same colour in every region and report, and components that share
an INDEX are one chemical state and one colour (an ungrouped component gets a
colour of its own). Tick **Merge INDEX groups** (or right-click a panel ▸ Fit
layers ▸ Merge INDEX groups) to draw each INDEX group as a single component, the
outline of the sum of its peaks, so a state made of several peaks reads as one
shape; the table, the quantification and the exports still list every peak.
Choose **View ▸ Fit stack** to stack several fitted spectra (a depth profile, or
the same region refitted): each trace is drawn with its own fit, offset like a
normal stack, up to eight at a time (the Traces slider moves the window), with
one legend of the chemical states. In the offline data browser the same is
the **Fits on stacks** box in the fit bar (a stack of up to eight spectra).

* **Charge correction carried over.** CasaXPS records its binding-energy
  correction in each block as `Calib M = 281.7289 A = 282 BE ADD` (measured
  peak, assigned value): the spectra are shown shifted by A − M, as in CasaXPS,
  and the shift appears in the Details ("BE calibration (CasaXPS)") and in the
  report's calibration statement. A block with no `Calib` line takes the
  correction of the other blocks of its **sample** when they all agree (a wide
  scan next to calibrated core levels); depth-profile levels calibrated
  individually keep their own. Your own **Calibrate…** replaces it.
* **Correct frame and scale.** CasaXPS stores positions as kinetic energies and
  intensities in counts per second. Where a `Calib` line carries the
  `Regions Comps` flags the positions moved with the spectrum (raw frame);
  without them they are in the calibrated frame. The curves are reconstructed
  in the spectrum's own axis and counts, and follow the app's energy
  calibration. When a block holds several overlapping regions with one name,
  the widest is drawn.
* **Exact and reconstructed shapes.** `GL` and `SGL` shapes and Shirley / linear
  backgrounds are computed exactly; the two-parameter universal Tougaard
  background (`U 2 Tougaard`) is reproduced from its stored B and C to 2–5 %
  of the peak height on the MXene HAXPES/XPS regions we checked. Other
  Tougaard variants are not reproduced: the components are then drawn without an
  envelope and the status bar says so. CasaXPS does not publish its `LA` and `LF`
  kernels, so those are **reconstructions** from the stored parameters (the
  status bar says so): checked against real CasaXPS fits (titanium, copper,
  vanadium, a titanium depth profile, MXene) they reproduce the data to
  3–7 % rms of the peak height (the fit's own scatter included). A strongly
  asymmetric `LA`/`LF` component (one exponent several times the other, as
  CasaXPS uses for a sharp metallic-tail cutoff) reconstructs with the wrong
  peak *height* if each side of the Lorentzian is given the file's stated
  FWHM directly — raising a Lorentzian to a power narrows its own half-max
  width, so the two sides are made to share one Lorentzian width instead,
  chosen so their own half-max distances add up to the stated FWHM
  (`lineshapes.py`'s `_shared_width`, the same approach as the open-source
  KherveFitting fitting tool). This took the worst *local* deviation seen
  (not just the whole-curve rms) from ~18 % of the peak height above the raw
  data on the real titanium example down to ~9 %, and similarly on the real
  vanadium example; a remaining, smaller gap on the most extreme exponents is
  a still-open limitation of the calibrated Gaussian-broadening scale
  (`GAUSS_K`), tracked by `TestLAAsymmetryAccuracy` in `tests/test_casafit.py`.
  The areas, positions and widths shown are CasaXPS's own numbers.
* **CasaXPS's own curves from its ASCII export.** The curves above are
  reconstructed from the numbers in the `.vms`. To show exactly what CasaXPS
  drew, use its *Export All to ASCII* (either layout) and open the resulting
  `.csv` together with the `.vms` (select both, drop both, or open their
  folder), or after it, or use **Tools → Import CasaXPS CSV export…**. Each
  exported spectrum is matched to the fitted region it came from and its
  components are lined up by position; a box says what matched. CasaXPS writes
  the **charge-corrected** energy axis, so a file with a `Calib` correction is
  matched across that shift and the curves are placed on the raw axis; the box
  names the correction it found. The *CasaXPS CSV curves* checkbox beside the
  fit toggles then switches between the exported curves and the
  reconstruction, and the file is kept in the workbook.
* **Export.** VAMAS export writes the fit back unchanged (CasaXPS reopens its
  own fit); CSV export adds the background, each component and the envelope as
  columns. The metadata lists the number of components and the calibration.
* The fit is read, not edited: fit in CasaXPS, review it here.

## ISS and REELS

**Tools → ISS / REELS…** works on the spectrum you have ticked (tick only that
one), whatever its energy axis.

* **ISS peaks.** Give the ion (H⁺, He⁺, Ne⁺, Ar⁺), the beam energy and the
  scattering angle (the beam energy is taken from the file where it states
  it; the angle is your instrument's). Click a peak on the plot and the
  elements that scatter the ion to that energy are listed, nearest first, from
  the single-collision model E₁/E₀ = [(cos θ + √(A² − sin²θ)) / (1 + A)]²
  with A = M_target / M_ion (a projectile cannot backscatter from a lighter
  atom). *Add marker* labels the peak; or type the elements you expect
  (*Cu Au Ni*) and *Mark* puts each at its predicted energy. Masses are those
  of the most abundant isotope. ISS markers are at **kinetic energies**, so an
  energy calibration never moves them, and they show on either energy axis
  and in the HTML data browser.
* **REELS band gap.** Find the elastic peak (*Find the maximum*, type it, or
  click it), then click two points on the **rising edge** of the loss
  spectrum. The straight line through them meets the baseline (the flat level
  between the elastic peak and the onset) at the band gap, which is drawn on
  the plot (points, tangent, baseline, *Eg = …*), stored in the workbook and
  written into the spectrum's metadata. Points that do not give a positive
  gap are explained rather than stored as a result.

## Avantage experiments, camera images and SnapMaps

Avantage writes one `.VGD` per scan into `<experiment>/<source configuration>/
<sample>/…` next to `<experiment>.VGX`. **Open → Folder…** on that folder (or
on the `.VGX`, or on a single sample folder inside it) loads everything as one
experiment, with a progress box you can cancel:

* the tree runs **experiment → sample → analysis point → scan**, in the order
  the `.VGX` says they were run; scans of the same core level line up across
  points, and two scans of one line in a sample (say at 20 and 50 eV pass
  energy) are told apart by the scan name;
* the `.VGX` supplies the experiment, project and platter names and the run
  order; the sample names come from the folder names. When a scan exists as
  both `.VGD` and `.avg`, the binary one is used;
* a run sequence's "Wait Object" folder is not taken for a sample: the folders
  inside it are (the step is a metadata row, "Run step"). Those samples are
  listed by scan and name, not in run order. Notes, renames and ticked spectra
  saved while they were all called "Wait Object" still apply;
* files that cannot be read are listed once at the end and the rest still
  loads; an acquisition that was aborted before any data existed and the
  auto-height (Z) tables are set aside, not treated as errors;
* a scan of two lines (*Si2p Al2p Scan*) is named for both (*Si 2p Al 2p*), and
  *Cu2p3* reads as *Cu 2p3/2*.

**Camera images.** The sample-view pictures Avantage takes at each point
(before and after each pass) are attached to their points; select a point and
its picture appears in the **Images** tab. Each picture carries its own stage
calibration, so no holder photo or manual calibration is needed: the analysis
points that fall inside it are drawn, with the outline of any SnapMap taken
there and a scale bar. Click a point to select it in the tree. (On the
K-Alpha+ the image's *x* runs against the stage X and *y* with the stage Y; this
was measured by registering neighbouring pictures against each other.)

**SnapMaps** (a spectrum at every pixel) are one region each in the tree,
marked *(SnapMap)*, showing the summed spectrum like any scan. **Double-click**
one (or right-click → *Open SnapMap…*, or Tools → *SnapMap viewer…*) to see
where the signal comes from:

* **Drag across the spectrum** to choose the energy window; the map shows the
  counts in it (*Remove background* takes a straight line off first, so a
  sloping baseline does not show as contrast). The window starts on the
  strongest peak.
* **Areas.** Drag a box on the map (or click one pixel) to add an *area*; the
  *New area* box chooses a rectangle or an ellipse. Up to six, each in its own
  colour on the map and in the spectrum panel, listed at the right with its
  pixels, size (µm²), mean counts per pixel and mean relative to the whole map
  (for the energy window on show). *Rename…* / *Delete* manage them, *Clear
  areas* removes all, *Save the numbers (CSV)…* writes them. The toolbar above
  the map zooms and pans (the selectors stand aside while it is on); the window
  can be resized.
* **View.** *Single map* (the above), *Element grid* (every element of the
  file as its own small map), *RGB composite* (three elements as red, green
  and blue, each on its own range) and *Ratio map* (first element over the
  second, blank where the second is mostly noise). Composite and ratio show a
  row per element with its energy window. Only elements on the same pixels
  combine; nothing is corrected for sensitivity, so a composite shows where an
  element is, not how much.
* **Mosaic…** lays other SnapMaps of the same core level beside this one by
  their stage positions, with one energy window and one colour range for all
  (the mean where maps overlap, blank where none reaches). The placement uses
  the stage positions only: no rotation or image registration. Reports add
  the same thing by themselves: with the report's mosaic option on, SnapMap
  sites that lie side by side get a "SnapMap mosaic" page.
* **Fit components** splits one core level into its chemical states, for example
  Si 2p into elemental Si and Si oxide. The *Fit* tab starts the components from
  the tables (Si 2p: Si at 99.4 eV and SiO₂ at 103.4 eV, Al 2p: Al at 72.5 eV and
  Al₂O₃ at 75.0 eV, as spin-orbit doublets; another level: its main line, moved to the measured peak; *Add* offers the
  level's states from the chemical-state table or your own). Each position may
  move ±0.5 eV (±0.8 eV for the Al states; changeable per component), and a width or position that reaches
  its limit is reported. *Fit spectrum* refines the positions and widths on the
  mean spectrum of the whole map, or of one of your areas (*Fit on*); the maps
  then come from those frozen shapes, solved for every pixel at once: one map
  per component (counts summed over the component, not a rate and not corrected
  for sensitivity), the fraction map of the components you choose (the oxide
  by default; blank where there is too little signal to say), the reduced χ² map
  (where the model fails) and the fit drawn over the spectrum with each
  component's share. A table gives each component's position, width and area
  with uncertainties, and your areas report the mean fraction inside them.
  The fit window is the background limits: the spectrum shows all the data with
  the window shaded. Drag the window or its edges, or type the limits, and the
  peaks refit to the data inside it (untick *Refit when the window moves* to
  move it without refitting); *End avg* sets how many channels at each end set
  the Shirley step and *Reset* returns to the automatic window.
  A state that is strong in only a few pixels (a thin stripe of elemental Si) is
  found because the shapes are also refined on the pixels where it is strongest.
  If one map holds different forms of a state in different places, the
  whole-map fit cannot describe it (the table then says so: reduced χ² far
  above 1): draw an area on one form and use *Fit on* it.
  Pictures and report figures keep the fit. Only the elemental and the fully
  oxidised state are considered (Si and SiO₂ for Si 2p); suboxides are
  deliberately ignored, because image data are too noisy to separate
  intermediate states.
* **On camera image** lays the map over the picture taken at the same spot
  (the slider sets how much of the picture shows through).
* **Save…** writes a picture (PNG, PDF or SVG, drawn for paper, with the map
  and spectrum or the map alone), the map values (CSV) or the spectra (CSV).
  **Save as a figure for the report** stores the view (window, colours, areas,
  mosaic or element view) as a figure of the workbook, so it appears in the
  PDF report, the slides, Word, the data browser page and the hand-over ZIP;
  *Workbook ▸ Figures ▸ Recall* reopens the viewer on it and *Update figure*
  (in *Save…*) replaces it. A figure whose map is no longer loaded is left out.

**Kratos imaging maps** (stigmatic images from a `.kal` or `.dset`, one
single-energy image per object) are rows marked *(Map)*, with the binding
energy and the image size; they have no spectrum, so they carry no tick box.
**Double-click** one, press **Enter** on a selected one, or double-click a sample
row that holds only maps (or right-click → *Open image map…*, or Tools →
*SnapMap / image map viewer…*); the status bar says so while one is selected.
The viewer is owned by the main window, so it stays in front of it:

* the image has a µm scale and a scale bar; **◀ ▶**, the slider or the list step
  through the maps of the file, and *Show* narrows them to the **same stage
  position** (a focus series, opened on by default when the stage height
  varies), the **same energy** (a repeated or time series) or all of them;
* the plot on the right gives the mean counts per pixel of the area you drag
  on the image (the whole image until you do) against the stage height, the
  time or the frame number, or the image **sharpness**, which peaks at best
  focus;
* *Colours*, *Same colour range for all* and *Smooth (px)* change only the
  picture; the means, the sharpness and the saved values come from the counts as
  recorded;
* **Save…** writes the picture (PNG), this map's pixel values (CSV) or a table
  of the maps shown (CSV).

**The pixel size is approximate.** The file does not record the field of view.
It was measured by registering neighbouring images the stage had moved by a
known distance (about 1.73 µm per pixel, a field of about 0.44 mm, on the
Kratos Axis these files came from, in medium magnification; two pairs agreed to 0.1 %), and the
viewer says "approx." wherever a µm value appears. A small rotation (about 4°)
between the image and the stage axes is not applied. Imaging maps are in the
data browser (an **Image maps** tab) but not yet in the PDF or the slides.

## Columns of numbers (CSV / ASC / TXT)

A spectrum saved as plain columns opens like any other file: *Open*, drag and
drop, or a folder. Journals such as *Surface Science Spectra* ask for exactly
this, and most programs can export it. Because such a file says almost nothing
about itself, an **import dialog** shows what was found before anything is
loaded, one row per file, with a preview of the spectrum:

* **Energy column and intensity column**: the energy is the column that runs
  steadily one way, wherever it stands (some files put the counts first). Files
  with several intensity columns can load each as its own spectrum.
* **Axis**: binding or kinetic energy (read from a header such as `BE_Cl2p`,
  `KE_C 1s` or `Binding Energy (eV)`; binding energy otherwise). Kinetic
  energies are turned into binding energies when the photon energy is given,
  else the kinetic axis is kept and a warning says so.
* **Unit**: counts/s (`CPS`, `c/s`), counts or a.u.; an unlabelled file is a.u.
* **Name**: from the header (`BE_Cl2p` gives `Cl 2p`, `Gen` gives `Survey`). When
  there is none the dialog may suggest a core level from the energy window, marked
  `?` (only when exactly one common element's strongest line lies in a window of
  40 eV or less); otherwise the file name is used. Check any suggestion.
* **Sample, photon energy and pass energy**: the sample name is one for all
  files. The photon energy (Al Kα, Mg Kα or your own value) and the pass energy
  belong to each file: set them for the selected file, or under *All files* for
  every file at once. None of these is in a plain file, so none is assumed; the
  answers are offered again next time. A file whose header states them (SPECS
  `.xy`) starts with its own values.
* **SPECS `.xy`**: the `% Key: value` header gives the excitation and pass energy,
  the dwell time, the number of scans, the analyser, its lens and scan mode
  and the work function; they are used as stated (the energy axis is the
  file's kinetic energy, checked against the header's own start value). A bare
  `.xy` without that header is an X-ray diffraction pattern and is not offered.
  The counts have no unit in the file, so they are a.u.; a file with more than
  one block of data reads the longest and says so.
* **Excel**: each sheet is read the same way (the table must be numbers in
  columns, blank cells inside it are not allowed); a workbook with several
  sheets reads the one with the longest table and the dialog lets you choose
  another under *Sheet*.
* **The CSV this program writes** (*Export ▸ CSV*) has an energy and an
  intensity column per spectrum side by side. It is read back as those spectra,
  with the sample, name, axis and unit of each from its header (the photon energy
  is still yours to enter for a kinetic axis); the fit columns beside them are
  not spectra and are ignored.

A header row, text above it and stray lines below the table are set aside (the
dialog says how many lines are ignored); only the longest block of numbers is
read. Binding-energy data are stored high to low like every other format. How
each file was read is saved in the workbook, so reopening it does not ask again.
*Cancel* leaves those files out.

## Depth profiles

Sputter depth profiles are detected automatically (from the Kratos file's
instrument record, or from a repeated region in a VAMAS file with an etch-time
variable). Ticking a region folder puts every level on one panel. The export
dialog then offers **region-type checkboxes** and **level selection** (*All*,
*First N*, *Every Nth*, or a *range*).

Level 0 is the surface at t = 0, then the cumulative sputter time; etch level
and etch time appear in the metadata CSV/PDF and the Details panel, and are
written into each VAMAS block as comment lines.

## Not there yet

Ideas that are planned or open, so you know what to expect (the developer notes
in `CLAUDE.md` have the detail):

* **Kratos imaging maps** in the PDF and the slides (today the desktop viewer and
  the data browser show them);
* **clickable entries** in the PDF's contents (the slides have them);
* opening a saved workbook **without re-reading** the original files, and
  importing / exporting the XPSView `.xpsv` package;
* a command-line **batch mode** (left out on purpose for now).

## Notes

* **tkinter** is part of Python but needs an OS package on some Linux systems:
  `sudo apt-get install python3-tk` (Debian/Ubuntu),
  `sudo dnf install python3-tkinter` (Fedora). The launcher will tell you if
  it’s missing.
* The interface font is **IBM Plex Sans** (SIL Open Font License, see
  `assets/fonts/OFL.txt`), registered for this app only. If it can't be loaded
  the app quietly falls back to the system font. Five more free fonts (IBM Plex
  Serif and Mono, Inter, Source Sans 3, STIX Two Text; each with its licence in
  its own folder of `assets/fonts/`) can be chosen for plots, and all but Plex
  Mono (no Greek letters) for the PDF text.
* Settings (theme, panel sizes, view options, plot style and your presets) are
  saved in `~/.spectradeck_config.json`. The holder-photo calibration
  lives in each workbook; the last one used is kept in
  `~/.spectradeck_calib.json` to start new workbooks with. (Files saved under the
  former name, `~/.escape_explorer_*.json`, are picked up automatically.)
* *Help → Reset settings to defaults…* puts every setting back to its default
  after a warning (theme, layout, view / plot / report choices, saved styles and
  presets, recent files, program paths, remembered choices). It cannot be undone
  and leaves your data files, workbooks and the calibration seed alone; the
  defaults apply at the next start, so the program offers to close.
* Binding energy is *photon energy − kinetic energy* and is **not
  charge-corrected**, so peaks may be shifted by a few eV on charging samples.
* The `.experiment`, `.vgd`, `.kal` and `.dset` readers are reverse-engineered. The
  `.vgd` and `.kal` readers were checked against the `.avg` / VAMAS exports of
  the same data, the `.dset` reader against the `.kal` DumpDataset made of it
  (36 pairs, 252 regions: identical) (identical energies and counts); cross-check anything critical
  against the vendor software. The `.VGX` reader takes only names and run
  order from it; camera images were compared pixel for pixel with Avantage's
  own PNG export.
* The acquisition times stored inside Avantage files appear to be UTC (they
  differ from the local time in the file name by the UTC offset), and are shown
  as stored; the camera-image labels use the local time from the file name.
* If a `.experiment` file was transferred as text rather than binary it can be
  silently corrupted; the app detects this and refuses to export noise.
* Testing on your own data: set `XPS_CORPUS` to a folder of spectra files and
  run `python -m unittest tests.test_corpus` to check that every recognised file
  loads.
