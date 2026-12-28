"""ISO 14976 puts three lines after the analysis source label of an ISS block
(the ion's atomic number, number of atoms and charge). Without them CasaXPS
refuses the file."""

import os
import tempfile
import unittest

import exporters
import readers
from readers.base import Region


def _region(technique="ISS", **extra):
    n = 21
    iss = technique == "ISS"
    r = Region(index=0, offset=0, name="ISS He" if iss else "C 1s",
               sample="S", technique=technique,
               energy=([800.0 + 2 * i for i in range(n)] if iss
                       else [290.0 - 0.1 * i for i in range(n)]),
               counts=[100.0 + 10 * i for i in range(n)],
               energy_label="Kinetic Energy" if iss else "Binding Energy",
               energy_units="eV", count_label="Intensity",
               count_units="counts", photon_energy=None if iss else 1486.6,
               pass_energy=23.5, dwell=0.5, step=2.0 if iss else 0.1,
               decodable=True)
    r.extra.update(extra)
    return r


class IssIon(unittest.TestCase):

    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.path = os.path.join(self._folder.name, "a.vms")

    def _write(self, region, **kw):
        exporters.export_vamas([region], self.path, **kw)
        with open(self.path, encoding="latin-1") as fh:
            return fh.read().splitlines()

    def _read(self, lines):
        with open(self.path, "w", newline="\r\n", encoding="latin-1") as fh:
            fh.write("\n".join(lines) + "\n")
        return readers.load_file(self.path).regions[0]

    def _after_technique(self, lines):
        i = lines.index("ISS")
        return lines[i:i + 5]

    def test_the_recorded_ion_is_written_and_read_back(self):
        r = _region(iss={"ion": "Ne+"})
        lines = self._write(r)
        self.assertEqual(self._after_technique(lines), ["ISS", "", "10", "1", "1"])
        back = self._read(lines)
        self.assertEqual((back.technique, back.photon_energy), ("ISS", None))
        self.assertEqual(list(back.energy), r.energy)
        self.assertEqual(list(back.counts), r.counts)
        self.assertEqual(self._after_technique(self._write(back)),
                         ["ISS", "", "10", "1", "1"])

    def test_the_ion_the_user_saved_wins(self):
        lines = self._write(_region(iss={"ion": "Ne+"}),
                            metadata=[{"ISS ion": "Ar+"}])
        self.assertEqual(self._after_technique(lines), ["ISS", "", "18", "1", "1"])

    def test_an_unrecorded_ion_is_helium_and_said_to_be_assumed(self):
        lines = self._write(_region())
        self.assertEqual(self._after_technique(lines), ["ISS", "", "2", "1", "1"])
        notes = [s for s in lines if s.startswith("ISS ion assumed")]
        self.assertEqual(len(notes), 1)
        again = self._write(self._read(lines))
        self.assertEqual(
            len([s for s in again if s.startswith("ISS ion assumed")]), 1)

    def test_a_file_written_without_the_three_lines_still_reads(self):
        r = _region()
        lines = self._write(r)
        i = lines.index("ISS")
        del lines[i + 2:i + 5]
        back = self._read(lines)
        self.assertEqual(list(back.energy), r.energy)
        self.assertEqual(list(back.counts), r.counts)

    def test_a_depth_profile_mode_file_keeps_its_photon_energy(self):
        # as another program writes a sputter depth profile: mode SDP, the ion
        # after the source label, sputtering parameters after time correction
        r = _region("XPS")
        lines = self._write(r)
        lines[lines.index("NORM")] = "SDP"
        source = lines.index("XPS") + 1
        lines[source + 1:source + 1] = ["18", "1", "1"]
        signal = lines.index("pulse counting")
        lines[signal + 4:signal + 4] = ["3000", "1", "2", "2", "45", "0", "cyclic"]
        back = self._read(lines)
        self.assertAlmostEqual(back.photon_energy, 1486.6)
        self.assertEqual(list(back.counts), r.counts)


if __name__ == "__main__":
    unittest.main()
