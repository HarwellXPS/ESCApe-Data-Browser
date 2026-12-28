"""Intensities held per second (PHI) must not be written as counts: CasaXPS and
KherveFitting divide an ordinary VAMAS ordinate by dwell and sweeps."""

import os
import tempfile
import unittest

import exporters
import readers
from readers.base import Region


def _region(units, dwell):
    n = 21
    return Region(index=0, offset=0, name="C 1s", sample="S", technique="XPS",
                  energy=[290.0 - 0.1 * i for i in range(n)],
                  counts=[100.0 + 10 * i for i in range(n)],
                  energy_label="Binding Energy", energy_units="eV",
                  count_label="Intensity", count_units=units,
                  photon_energy=1486.6, pass_energy=23.5, dwell=dwell,
                  step=0.1, decodable=True)


class ExportRates(unittest.TestCase):

    def _round_trip(self, region):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.vms")
            exporters.export_vamas([region], path)
            with open(path, encoding="latin-1") as fh:
                lines = fh.read().splitlines()
            unit = lines[lines.index("Intensity") + 1]
            return unit, readers.load_file(path).regions[0]

    def test_a_rate_with_a_dwell_is_written_as_counts(self):
        r = _region("counts/s", 0.5)
        unit, back = self._round_trip(r)
        self.assertEqual(unit, "d")
        self.assertEqual(list(back.counts), [c * 0.5 for c in r.counts])
        self.assertEqual(back.dwell, 0.5)
        self.assertEqual(r.counts[0], 100.0)   # the reader's data is untouched

    def test_a_rate_without_a_dwell_says_so(self):
        r = _region("counts/s", None)
        unit, back = self._round_trip(r)
        self.assertEqual(unit, "c/s")
        self.assertEqual(list(back.counts), list(r.counts))

    def test_counts_are_written_as_before(self):
        r = _region("counts", 0.5)
        unit, back = self._round_trip(r)
        self.assertEqual(unit, "d")
        self.assertEqual(list(back.counts), list(r.counts))


if __name__ == "__main__":
    unittest.main()
