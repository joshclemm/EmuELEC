import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from install import changes, write_changes
from mame import calibrated
from profiles import ARCADE, ES, R5, profiles


def record(kind, seq=0x10008002):
    return struct.pack(">IHHHI", kind, 0xff, 0, 1, seq)


def baseline():
    table = record(28) + record(63 | 100 << 8 | 10 << 16)
    table += record(28 | 1 << 16) + record(63 | 25 << 8 | 10 << 16)
    return b"MAMECFG\x09" + struct.pack(">I", 4) + table * 2 + b"counters"


class CabinetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.storage = Path(tmp.name)
        (self.storage / ES).mkdir(parents=True)
        (self.storage / ES / "es_settings.cfg").write_text("<config/>")
        self.inputs = self.storage / ES / "es_input.cfg"
        self.inputs.write_text('<inputList><inputConfig deviceGUID="other"/></inputList>')

    def test_dial(self):
        original = baseline()
        updated = calibrated(original)
        self.assertEqual(calibrated(updated), updated)
        self.assertEqual(updated[:83], original[:83])
        self.assertEqual(updated[83:85], bytes([143, 7]))
        self.assertEqual(updated[85:], original[85:])
        for bad in [b"wrong", original[:54], original.replace(record(28), record(30))]:
            with self.assertRaises(ValueError):
                calibrated(bad)

    def test_clean_install_and_repeat(self):
        (self.storage / ARCADE).mkdir(parents=True)
        (self.storage / ARCADE / "offroad.zip").touch()
        with patch("profiles.initial_settings", return_value=baseline()) as seed:
            files = profiles(self.storage)
            self.assertEqual(self.inputs.read_text().count("deviceGUID"), 1)
            write_changes(self.storage, changes(self.storage, files))
            self.assertFalse(changes(self.storage, profiles(self.storage)))
            seed.assert_called_once()
        expected = ET.parse(R5 / "r5.xml").getroot().get("deviceGUID")
        self.assertEqual([e.get("deviceGUID") for e in ET.parse(self.inputs).getroot()],
                         ["other", expected])

    def test_rollback(self):
        before = self.inputs.read_bytes()
        files = {ES / "es_input.cfg": b"temporary", Path("new"): b"temporary",
                 Path("fail"): self.storage / "no-source"}
        with self.assertRaises(FileNotFoundError):
            write_changes(self.storage, files)
        self.assertEqual(self.inputs.read_bytes(), before)
        self.assertFalse((self.storage / "new").exists())
