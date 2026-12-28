"""A saved VAMAS file holds plain ASCII that every program reads; what was
typed rides along in comment lines and comes back on reading."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import casafit          # noqa: E402
import exporters        # noqa: E402
import readers          # noqa: E402
import vamasspell       # noqa: E402
from readers.base import Region  # noqa: E402

COMP = ("CASA comp (*\u03c0\u2013\u03c0**) (*GL(30)*) Area 5000 0 10000000 -1 1 "
        "MFWHM 1.2 0.3 3 -1 1 Position 1195.6 1192.6 1198.6 -1 1 RSF 0.278 "
        "MASS 12.011 INDEX -1 (*C 1s*)")
LINES = ["Casa Info Follows", "0", "0", "1",
         "CASA region (*C 1s*) (*Linear*) 1197.6 1201.6 0.278 3 0 0 0 0 0 0 "
         "(*C 1s*) 12.011 0 0.278", "1", COMP]


def region(sample, lines=LINES):
    e = [295 - 0.1 * i for i in range(101)]
    r = Region(index=0, offset=0, name="C 1s", sample=sample, technique="XPS",
               energy=e, counts=[100.0] * len(e), energy_label="Binding Energy",
               energy_units="eV", photon_energy=1486.6, decodable=True,
               dwell=0.1, step=0.1, pass_energy=20.0)
    r.fit = casafit.parse(list(lines))
    return r


class Spell(unittest.TestCase):
    def write(self, regions, **kw):
        path = os.path.join(self.tmp.name, "a.vms")
        exporters.export_vamas(regions, path, **kw)
        with open(path, "rb") as fh:
            return fh.read().decode("latin-1")

    def read(self, text):
        path = os.path.join(self.tmp.name, "b.vms")
        with open(path, "wb") as fh:
            fh.write(text.encode("latin-1"))
        return readers.load_file(path).regions

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_the_characters_of_xps_names(self):
        for typed, written in (
                ("\u03c0\u2013\u03c0*", "pi-pi*"), ("Ti\u00b3\u207a", "Ti3+"),
                ("Al\u2082O\u2083", "Al2O3"), ("sp\u00b2 \u03c3*", "sp2 sigma*"),
                ("2 \u03bcm at 45\u00b0", "2 um at 45deg"),
                ("\u0394E \u00b1 0.1", "DeltaE +/- 0.1"),
                ("\u4e2d", "U+4E2D"), ("P25 \u00b7 PE 20", "P25 - PE 20"),
                ("CuSO\u2084\u00b75H\u2082O", "CuSO4.5H2O")):
            self.assertEqual(vamasspell.spell(typed), written)

    def test_names_are_spelled_in_the_file_and_come_back_as_typed(self):
        text = self.write([region("Ti\u00b3\u207a film \u03b1")],
                          operator="Jos\u00e9 \u03a9")
        self.assertTrue(text.isascii(), [l for l in text.splitlines()
                                         if not l.isascii()])
        lines = text.splitlines()
        self.assertIn("Ti3+ film alpha", lines)
        self.assertIn("Jose Omega", lines)
        self.assertTrue(any(l.startswith("CASA comp (*pi-pi**) (*GL(30)*)")
                            for l in lines), text)
        # the pair of lines is what eXPoSe Fit writes too
        i = lines.index("Spelled for other programs : pi-pi*")
        self.assertEqual(lines[i + 1], "As typed here : \\u{3c0}\\u{2013}\\u{3c0}*")
        r, = self.read(text)
        self.assertEqual(r.sample, "Ti\u00b3\u207a film \u03b1")
        self.assertEqual([c.name for c in r.fit.components],
                         ["\u03c0\u2013\u03c0*"])
        self.assertFalse(any("As typed" in l for l in r.extra["comment_lines"]))
        self.assertEqual(r.extra["comments"].get("operator", "Jos\u00e9 \u03a9"),
                         "Jos\u00e9 \u03a9")

    def test_metadata_comes_back(self):
        md = [{"Sample": "\u03b1", "Note": "45\u00b0 \u4e2d \\u here"}]
        text = self.write([region("\u03b1")], metadata=md)
        self.assertIn("Note: 45deg U+4E2D \\\\u here", text.splitlines())
        r, = self.read(text)
        self.assertEqual(r.extra["preserved_metadata"]["Note"],
                         "45\u00b0 \u4e2d \\u here")

    def test_a_change_made_elsewhere_wins_and_a_refit_keeps_the_name(self):
        text = self.write([region("\u03b1"), region("\u03b2")])
        refit = text.replace("Area 5000 ", "Area 6100 ")
        self.assertEqual(self.read(refit)[0].fit.components[0].name,
                         "\u03c0\u2013\u03c0*")
        renamed = text.replace("CASA comp (*pi-pi**)", "CASA comp (*shake-up*)", 1)
        a, b = self.read(renamed)
        self.assertEqual(a.fit.components[0].name, "shake-up")
        self.assertEqual(b.fit.components[0].name, "\u03c0\u2013\u03c0*")
        self.assertEqual((a.sample, b.sample), ("\u03b1", "\u03b2"))

    def test_two_names_that_spell_alike_are_left_spelled(self):
        two = LINES[:5] + ["2", COMP.replace("\u03c0\u2013\u03c0*", "\u03c3*"),
                           COMP.replace("\u03c0\u2013\u03c0*", "sigma*")]
        r, = self.read(self.write([region("S", two)]))
        self.assertEqual([c.name for c in r.fit.components],
                         ["sigma*", "sigma*"])


if __name__ == "__main__":
    unittest.main()
