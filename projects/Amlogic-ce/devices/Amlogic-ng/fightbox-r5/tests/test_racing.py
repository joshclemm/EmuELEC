import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from install import changes, write_changes
from mame import calibrated
from profiles import (ARCADE, COLLECTION, CORE_CONFIG, DIAL, ES, FB, FBNEO, FINALBURN,
                      GAMES, MAME, RA, bindings, profiles)
from test_install import baseline, record


class RacingTest(unittest.TestCase):
    def test_layouts(self):
        for game in GAMES:
            cfg, remap = bindings(game)
            self.assertIn(b'input_shader_next = "nul"', cfg)
            self.assertEqual(b'input_player1_right = "j"' in cfg, game not in DIAL)
            self.assertEqual(b'input_player1_btn_a = "11"' in remap,
                             b'input_player1_r = "m"' in cfg)
        cfg, remap = bindings("ssprint")
        self.assertIn(b'input_player1_start = "x"', cfg)
        self.assertIn(b'input_player1_btn_b = "3"', remap)
        self.assertIn(b'input_player1_b = "m"', bindings("trally")[0])

    def test_sprint_gears(self):
        gears = b"".join(record(k, 42) for k in range(16, 20))
        table = record(28) + record(63 | 100 << 8 | 10 << 16) + gears
        data = b"MAMECFG\x09\0\0\0\x06" + table * 2
        updated = calibrated(data, sprint_gears=True)
        self.assertEqual(updated[:12+len(table)], data[:12+len(table)])
        self.assertTrue(updated.endswith(b"".join(record(k) for k in range(16, 20))))

    def test_racing_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Path(tmp)
            (s / ES / "collections").mkdir(parents=True)
            (s / ES / "es_input.cfg").write_text("<inputList/>")
            settings = s / ES / "es_settings.cfg"
            settings.write_text('<config><string name="CollectionSystemsCustom" '
                                'value="Shooter"/></config>')
            listing = s / ES / "collections" / f"custom-{COLLECTION}.cfg"
            listing.write_text("/storage/roms/arcade/custom.zip\n")
            (s / CORE_CONFIG).parent.mkdir(parents=True)
            (s / CORE_CONFIG).write_text('global.ratio=core\narcade["gtmr2.zip"].core=other\n')
            configs = s / ARCADE / "mame2003-plus/cfg"
            configs.mkdir(parents=True)
            for game in GAMES:
                (s / ARCADE / (game + ".zip")).touch()
                if game in DIAL:
                    data = baseline()
                    if game == "sprint1":
                        table = record(28) + record(63) + b"".join(record(k) for k in range(16, 20))
                        data = b"MAMECFG\x09\0\0\0\x06" + table * 2
                    (configs / (game + ".cfg")).write_bytes(data)
            files = profiles(s)
            write_changes(s, changes(s, files))
            self.assertFalse(changes(s, profiles(s)))
            self.assertEqual(len(listing.read_text().splitlines()), 31)
            self.assertIn("/custom.zip", listing.read_text())
            self.assertEqual(ET.parse(settings).find("string").get("value"),
                             "Shooter,Top Down Racing")
            self.assertEqual(len((s / FB / "digital-racing.txt").read_text().splitlines()), 19)
            self.assertEqual((s / CORE_CONFIG).read_text().count(".core=fbneo"), 6)
            self.assertIn("global.ratio=core", (s / CORE_CONFIG).read_text())
            for game in GAMES:
                core = FBNEO if game in FINALBURN else MAME
                self.assertIn(RA / core / (game + ".cfg"), files)
                self.assertIn(RA / core / (game + ".opt"), files)
                self.assertIn(RA / "remappings" / core / (game + ".rmp"), files)
