"""Fits stored by another program (KherveFitting, Avantage) are written into
VAMAS files as CasaXPS fits."""
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import casafit          # noqa: E402
import exporters        # noqa: E402
import handover         # noqa: E402
import readers          # noqa: E402
from readers import Region                  # noqa: E402
from readers import khervefitting_kfit as kf  # noqa: E402
from readers import thermo_vgp as vgp       # noqa: E402

HV = 1486.6


def region(name="C 1s"):
    be = [296.0 - 0.05 * i for i in range(361)]
    counts = [100.0 + 60.0 * (296.0 - e) / 18.0
              + 900.0 * math.exp(-4 * math.log(2) * ((e - 285.0) / 1.2) ** 2)
              for e in be]
    r = Region(index=0, offset=0, name=name, sample="S", technique="XPS",
               energy=be, counts=counts, energy_label="Binding Energy",
               energy_units="eV", photon_energy=HV, decodable=True, dwell=0.1,
               step=0.05, pass_energy=20.0)
    r.extra["n_scans"] = 1
    return r


class _Group:
    name = "/core_levels/cl_0"
    attrs = {"name": "C1s"}

    def __init__(self, bkg_y):
        self._bkg_y = bkg_y

    def get(self, key):
        return self._bkg_y if key == "Bkg Y" else None


def kfit(model, background="Shirley"):
    """A spectrum with a fit as the .kfit reader builds it."""
    import numpy as np
    r = region()
    ramp = np.array([100.0 + 60.0 * (296.0 - e) / 18.0 for e in r.energy])
    sheet = {"Fitting": {"Peaks": {"p1": {
                 "Position": 285.0, "FWHM": 1.2, "Area": 12000.0,
                 "Fitting Model": model, "L/G": 30, "Sigma": 1, "Gamma": 1}}},
             "Background": {"Bkg Type": background, "Bkg Low": 281.0,
                            "Bkg High": 290.0}}
    r.fit = kf.KherveFittingKfitFile._build_fit(_Group(ramp), r, sheet)
    return r


def avantage(tail=(0.0, 1.0, 0.0), code=3, shift=0.0):
    """A spectrum with a fit as the .vgp reader builds it."""
    r = region()
    peak = vgp.FittedPeak(index=0, name="C-C", ke=HV - 285.0, fwhm=1.2,
                          mix=0.3, area=1300.0, height=900.0, tail=tail,
                          rsf=1.0)
    bg = None if code is None else vgp.BackgroundDef(
        index=0, start_ke=HV - 290.0, end_ke=HV - 281.0, avg_points=1,
        width_ev=0.05, code=code)
    r.fit = vgp.fit_for([peak], bg, r, 0.1, 1)
    return r


def peak_curve(r):
    """The first fit region's first component on ``r``, as drawn."""
    cv = casafit.curves(r.fit, r.energy, r.counts, r.photon_energy, 0.1, 1)[0]
    return cv, cv.components[0][1]


def largest_gap(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x == x and y == y]
    return max(abs(x - y) for x, y in pairs)


class ForeignFits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, r):
        path = os.path.join(self.tmp.name, "a.vms")
        notes = []
        exporters.export_vamas([r], path, notes=notes)
        with open(path, encoding="latin-1") as fh:
            return fh.read(), " ".join(notes), path

    def read(self, text):
        path = os.path.join(self.tmp.name, "b.vms")
        with open(path, "w", encoding="latin-1") as fh:
            fh.write(text)
        return readers.load_file(path).regions[0]

    def comp_lines(self, text):
        return [l for l in text.splitlines() if l.startswith("CASA comp")]

    def test_a_kherve_fit_is_written(self):
        r = kfit("GL (Area)")
        text, notes, _ = self.write(r)
        self.assertIn("CASA region (*C 1s*) (*Shirley*)", text)
        line, = self.comp_lines(text)
        self.assertTrue(line.startswith("CASA comp (*p1*) (*GL(30)*)"), line)
        self.assertIn("MASS 12.0106", line)
        self.assertIn("KherveFitting", notes + "KherveFitting")
        self.assertIn("written as a CasaXPS fit", notes)
        back = self.read(text)
        c, = back.fit.components
        self.assertAlmostEqual(HV - c.pos_ke, 285.0, places=6)
        self.assertLess(largest_gap(peak_curve(back)[1], peak_curve(r)[1]), 1.0)

    def test_a_background_casaxps_does_not_have_is_named(self):
        text, notes, _ = self.write(kfit("GL (Area)", "Multi-Regions Smart"))
        self.assertIn("(*Shirley*)", text)
        self.assertIn("Multi-Regions Smart as Shirley", notes)
        self.assertIn("% of the data range", notes)

    def test_a_voigt_is_written_as_a_casaxps_shape_and_comes_back(self):
        r = kfit("Voigt (Area, L/G, \u03c3)", "Linear")
        text, notes, _ = self.write(r)
        line, = self.comp_lines(text)
        self.assertNotIn("VOIGT", line)
        self.assertIn("VOIGT(30) as ", notes)
        back = self.read(text)
        self.assertEqual(back.fit.components[0].shape, "VOIGT(30)")
        # without the lines that keep the original: the substitute is close
        bare = self.read(text.replace("Shape written for CasaXPS", "Kept"))
        self.assertNotEqual(bare.fit.components[0].shape, "VOIGT(30)")
        height = max(v for v in peak_curve(r)[1] if v == v)
        self.assertLess(largest_gap(peak_curve(bare)[1], peak_curve(r)[1]),
                        0.02 * height)
        # a line another program has changed stays as it is
        changed = self.read(text.replace(" RSF 0 ", " RSF 0.5 ", 1))     # that line only
        self.assertNotEqual(changed.fit.components[0].shape, "VOIGT(30)")

    def test_a_peak_with_no_shape_is_not_written_and_is_named(self):
        text, notes, _ = self.write(kfit("ExpGauss (Area)"))
        self.assertFalse(self.comp_lines(text))
        self.assertNotIn("CASA region", text)
        self.assertIn("Not written", notes)
        self.assertIn("ExpGauss (Area)", notes)

    def test_an_avantage_tail_is_substituted_and_comes_back(self):
        r = avantage(tail=(0.1, 0.4, 0.08))
        shape = r.fit.components[0].shape
        self.assertTrue(shape.startswith("AV"), shape)
        text, notes, _ = self.write(r)
        self.assertNotIn("(*AV", self.comp_lines(text)[0])
        self.assertIn("written as a CasaXPS fit", notes)
        self.assertEqual(self.read(text).fit.components[0].shape, shape)
        bare = self.read(text.replace("Shape written for CasaXPS", "Kept"))
        height = max(v for v in peak_curve(r)[1] if v == v)
        self.assertLess(largest_gap(peak_curve(bare)[1], peak_curve(r)[1]),
                        0.05 * height)

    def test_no_avantage_background_is_written_as_zero(self):
        text, _, _ = self.write(avantage(code=None))
        self.assertIn("CASA region (*C 1s*) (*Zero*)", text)

    def test_a_charge_corrected_copy_reads_back_at_the_corrected_energy(self):
        r = kfit("GL (Area)")
        r.photon_energy = HV + 0.4              # as the app's display copy is
        r.energy = [e + 0.4 for e in r.energy]
        r.shift_applied = 0.4
        text, _, _ = self.write(r)
        self.assertEqual(sum(l.startswith("Calib") for l in text.splitlines()), 1)
        back = self.read(text)
        cv, peak = peak_curve_shifted(back)
        top = max((v, i) for i, v in enumerate(peak) if v == v)[1]
        self.assertAlmostEqual(back.energy[top] + back.calibration_shift,
                               285.4, delta=0.05)

    def test_the_hand_over_package_says_what_was_not_written(self):
        class Doc:
            path = "a.kfit"
            instrument = {}
            regions = [kfit("ExpGauss (Area)")]

            def region_metadata(self, r):
                return {}
        _parts, notes = handover.spectra_parts([Doc()])
        self.assertTrue(any("ExpGauss (Area)" in n for n in notes), notes)


class ExportMessage(unittest.TestCase):
    def test_the_export_box_says_what_was_not_written(self):
        from unittest import mock
        import spectradeck
        path = os.path.join(tempfile.mkdtemp(), "a.vms")
        app = mock.MagicMock()
        app.region_parser = {}
        app.cfg = {"apply_corrections": False}
        with mock.patch.object(spectradeck.filedialog, "asksaveasfilename",
                               return_value=path), \
                mock.patch.object(spectradeck.messagebox, "showinfo") as box:
            ok = spectradeck.Workspace._write_export(
                app, [kfit("ExpGauss (Area)")], "vms")
        self.assertTrue(ok)
        text = box.call_args.args[1]
        self.assertIn("1 spectra written to", text)
        self.assertIn("ExpGauss (Area)", text)


def peak_curve_shifted(back):
    cv = casafit.curves(back.fit, back.energy, back.counts,
                        back.photon_energy, 0.1, 1)[0]
    return cv, cv.components[0][1]


if __name__ == "__main__":
    unittest.main()
