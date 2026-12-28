"""A VAMAS export holds its charge correction as one plain ``Calib`` line,
inside the CasaXPS section, with any fit in the corrected frame: CasaXPS
reads that, and KherveFitting passes over a line marked ``Regions Comps``."""

import copy
import os
import tempfile
import unittest

import annotations
import calibration
import casafit
import exporters
import readers
from readers.base import Region

HV = 1486.6
SHIFT = -1.2                                  # M = 286.2, A = 285
FLAGGED = "Calib M = 286.2 A = 285 Regions Comps BE ADD"
PLAIN = "Calib M = 286.2 A = 285 BE ADD"


def fit_lines(*calib, background="Linear", params="0 0 0 0 0 0",
              moved=0.0):
    """A section as CasaXPS lays it out; ``moved`` is added to its energies."""
    head = ["Casa Info Follows", str(len(calib)), *calib, "0", "1"]
    return head + [
        f"CASA region (*C 1s*) (*{background}*) {HV - 290 + moved:.10g} "
        f"{HV - 282 + moved:.10g} 0.278 3 {params} (*C 1s*) 12.011 0 0.278",
        "1",
        "CASA comp (*C-C*) (*GL(30)*) Area 5000 0 10000000 -1 1 MFWHM 1.2 0.3 "
        f"3 -1 1 Position {HV - 286.2 + moved:.10g} {HV - 289 + moved:.10g} "
        f"{HV - 283 + moved:.10g} -1 1 RSF 0.278 MASS 12.011 INDEX -1 (*C 1s*)",
    ]


def region(lines, shift=SHIFT, inherited=False):
    energy = [296.0 - 0.05 * i for i in range(361)]
    r = Region(
        index=0, offset=0, name="C 1s", sample="S", technique="XPS",
        energy=energy,
        counts=[100.0 + 900.0 * 2.718 ** -((e - 286.2) / 0.7) ** 2
                for e in energy],
        energy_label="Binding Energy", energy_units="eV",
        count_label="Intensity", count_units="counts", photon_energy=HV,
        pass_energy=20.0, dwell=0.1, step=0.05, decodable=True)
    r.fit = casafit.parse(lines) if lines else None
    if shift:
        r.calibration_shift = shift
        r.extra["casa_calib"] = {"measured": 286.2, "assigned": 286.2 + shift,
                                 "shift": shift, "inherited": inherited}
    return r


def curves(r):
    return casafit.curves(r.fit, r.energy, r.counts, r.photon_energy,
                          r.dwell, 1)


def drawn(values):
    return [None if v != v else v for v in values]


class PlainCalibLine(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "a.vms")

    def export(self, r):
        exporters.export_vamas([r], self.path)
        with open(self.path, encoding="latin-1") as fh:
            return fh.read().splitlines()

    def back(self):
        return readers.load_file(self.path).regions[0]

    def assert_same_fit(self, got, want):
        for g, w in zip(curves(got), curves(want)):
            for name in ("background", "envelope"):
                a, b = drawn(getattr(g, name)), drawn(getattr(w, name))
                self.assertEqual([v is None for v in a],
                                 [v is None for v in b], name)
                for x, y in zip(a, b):
                    if x is not None:
                        self.assertAlmostEqual(x, y, delta=1e-2, msg=name)

    def calib(self, lines):
        return [s for s in lines if s.startswith("Calib")]

    def test_a_marked_line_is_written_plain_and_the_fit_stays(self):
        r = region(fit_lines(FLAGGED))
        lines = self.export(r)
        self.assertEqual(self.calib(lines), [PLAIN])
        got = self.back()
        self.assertAlmostEqual(got.calibration_shift, SHIFT, 6)
        self.assert_same_fit(got, r)
        # exporting what was read changes nothing further
        section = lambda s: [x for x in s if x.startswith("CASA ")]
        self.assertEqual(section(self.export(got)), section(lines))

    def test_a_step_background_is_read_and_written_where_it_is(self):
        def step(*calib, moved=0.0):
            return fit_lines(*calib, background="Step Up",
                             params=f"0 0 300 {HV - 286 + moved:.10g} 1 50",
                             moved=moved)
        raw = region(step(FLAGGED))
        # the same fit as CasaXPS stores it under a plain line
        self.assert_same_fit(region(step(PLAIN, moved=-SHIFT)), raw)
        self.export(raw)
        self.assert_same_fit(self.back(), raw)

    def test_an_inherited_correction_goes_inside_the_casa_section(self):
        r = region(fit_lines(), inherited=True)
        lines = self.export(r)
        i = lines.index("Casa Info Follows")
        self.assertEqual(lines[i + 1:i + 4], ["1", PLAIN, "0"])
        self.assertEqual(self.calib(lines), [PLAIN])
        self.assert_same_fit(self.back(), r)

    def test_a_spectrum_without_a_fit_gets_a_section_for_the_line(self):
        lines = self.export(region(None))
        i = lines.index("Casa Info Follows")
        self.assertEqual(lines[i:i + 6],
                         ["Casa Info Follows", "1", PLAIN, "0", "0", "0"])
        self.assertAlmostEqual(self.back().calibration_shift, SHIFT, 6)

    def test_two_lines_become_one_and_are_counted_as_one(self):
        r = region(fit_lines("Calib M = 286.2 A = 285.2 BE ADD",
                             "Calib M = 285.2 A = 285 Regions Comps BE ADD",
                             moved=1.0))
        lines = self.export(r)
        i = lines.index("Casa Info Follows")
        self.assertEqual(lines[i + 1:i + 4], ["1", PLAIN, "0"])
        self.assert_same_fit(self.back(), r)

    def test_a_plain_line_is_left_as_written(self):
        source = fit_lines(PLAIN, moved=-SHIFT)
        lines = self.export(region(source))
        i = lines.index("Casa Info Follows")
        self.assertEqual(lines[i:i + len(source)], source)

    def test_no_point_is_lost_whatever_the_correction(self):
        def points(r):
            return sum(v == v for v in curves(r)[0].envelope)
        wrong = []
        for tenths in range(-30, 31):
            shift = tenths / 10
            if not shift:
                continue
            flagged = f"Calib M = 286 A = {286 + shift:.10g} Regions Comps BE ADD"
            r = region(fit_lines(flagged), shift=shift)
            self.export(r)
            if points(self.back()) != points(r):
                wrong.append((shift, points(r), points(self.back())))
        self.assertEqual(wrong, [])


class OwnCalibration(unittest.TestCase):
    """A calibration set in the app travels in the one ``Calib`` line too, with
    the photon energy left as it was: programs differ in what they make of the
    source energy."""

    setUp = PlainCalibLine.setUp
    export = PlainCalibLine.export
    back = PlainCalibLine.back
    calib = PlainCalibLine.calib
    assert_same_fit = PlainCalibLine.assert_same_fit

    def own(self, r, shift, reference=None):
        """What ``Workspace._display`` makes of a region with the user's own
        calibration."""
        q = copy.copy(r)
        q.energy = [e + shift for e in r.energy]
        q.photon_energy = r.photon_energy + shift
        q.shift_applied = shift
        if reference is not None:
            q.calib_reference = reference
        return q

    def check(self, r, q, line, shift):
        lines = self.export(q)
        self.assertEqual(self.calib(lines), [line])
        self.assertEqual(float(lines[lines.index("XPS") + 2]), HV)
        got = self.back()
        self.assertAlmostEqual(got.calibration_shift, shift, 6)
        for a, b in zip(got.energy, r.energy):
            self.assertAlmostEqual(a, b, 6)
        if r.fit:
            self.assert_same_fit(got, r)

    def test_it_replaces_the_files_own(self):
        r = region(fit_lines(FLAGGED))
        self.check(r, self.own(r, -0.8, reference=285.4),
                   "Calib M = 286.2 A = 285.4 BE ADD", -0.8)

    def test_on_a_file_with_no_calibration(self):
        r = region(fit_lines(), shift=0.0)
        self.check(r, self.own(r, -0.8, reference=285.4),
                   "Calib M = 286.2 A = 285.4 BE ADD", -0.8)

    def test_without_a_recorded_reference_the_line_holds_the_shift(self):
        r = region(None, shift=0.0)
        self.check(r, self.own(r, -0.8), "Calib M = 0 A = -0.8 BE ADD", -0.8)

    def test_the_methods_sentence_claims_no_measured_value_it_has_not(self):
        text = calibration.casa_statement([("S", 0.0, -0.8)])
        self.assertIn("-0.80 eV", text)
        self.assertNotIn("measured at", text)

    def test_the_reference_of_a_calibration_is_found_by_its_scope(self):
        a = annotations.Annotations()
        key = annotations.region_key("f", "S", "C 1s")
        a.set_shift(annotations.sample_key("f", "S"), 0.5,
                    {"reference": 100.0, "measured": 99.5})
        self.assertEqual(a.reference_for("f", "S", "C 1s"), 100.0)
        a.set_shift(key, -0.8, {"reference": 285.4, "measured": 286.2})
        self.assertEqual(a.reference_for("f", "S", "C 1s"), 285.4)
        a.set_shift(key, -0.3)              # changed without a reference
        self.assertIsNone(a.reference_for("f", "S", "C 1s"))


class CalibratedInTheApp(unittest.TestCase):

    def test_the_apps_own_calibration_reaches_the_export(self):
        from test_reels_calibration import make_workspace
        r = region(None, shift=0.0)
        ws, _doc = make_workspace(self, regions=[r])
        ws.apply_calibration(r, "region", -0.8,
                             {"measured": 286.2, "reference": 285.4})
        shown = ws._display(r)
        self.assertEqual(shown.calib_reference, 285.4)


if __name__ == "__main__":
    unittest.main()
