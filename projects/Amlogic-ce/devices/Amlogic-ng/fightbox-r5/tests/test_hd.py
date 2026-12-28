import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from hd_ports import EDITIONS, HD, PORTS, merge_ports
from install import plan, write_changes
from profiles import ARCADE, COLLECTION, ES
from test_install import baseline


class PortTest(unittest.TestCase):
    def test_merge_preserves_usage_and_other_ports(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gamelist.xml"
            path.write_text("""<gameList>
                <game><path>./other.sh</path><favorite>false</favorite></game>
                <game><path>./offroad-hd.sh</path><playcount>12</playcount></game>
            </gameList>""")
            path.write_bytes(merge_ports(path))
            games = ET.parse(path).findall("game")
            self.assertEqual(len(games), 3)
            self.assertEqual(games[0].findtext("favorite"), "false")
            self.assertEqual(games[1].findtext("playcount"), "12")
            for game in games[1:]:
                self.assertEqual(game.findtext("favorite"), "true")
            self.assertEqual(merge_ports(path), path.read_bytes())

    def test_install_and_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            package = storage / "staging"
            (package / "art").mkdir(parents=True)
            for name in ["offroad-hd", "libtcc.so", "art/example"]:
                (package / name).write_bytes(b"fixture")
            (storage / ES).mkdir(parents=True)
            (storage / ES / "es_input.cfg").write_text("<inputList/>")
            (storage / ES / "es_settings.cfg").write_text("<config/>")
            (storage / ARCADE).mkdir(parents=True)
            for game in EDITIONS:
                (storage / ARCADE / (game + ".zip")).touch()
            score = storage / HD / "saves/offroad/battery.bin"
            score.parent.mkdir(parents=True)
            score.write_bytes(b"old score")
            with patch("profiles.initial_settings", return_value=baseline()), \
                    patch("hd_ports.checked_files", return_value=["offroad-hd", "libtcc.so",
                                                                 "art/example"]), \
                    patch("hd_ports.preview", return_value=b"preview") as render:
                files = plan(storage, package)
                self.assertEqual(render.call_count, 2)
                write_changes(storage, files)
            self.assertEqual(score.read_bytes(), b"old score")
            self.assertTrue((storage / HD / "offroad-hd").stat().st_mode & 0o111)
            self.assertTrue((storage / PORTS / "offroad-hd.sh").stat().st_mode & 0o111)
            listing = storage / ES / "collections" / f"custom-{COLLECTION}.cfg"
            self.assertEqual(len(listing.read_text().splitlines()), 4)
            self.assertFalse(plan(storage))
