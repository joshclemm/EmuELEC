"""FightBox profiles, relative to the cabinet's /storage directory."""
from pathlib import Path
import xml.etree.ElementTree as ET

from mame import calibrated, initial_settings

HERE = Path(__file__).resolve().parent
R5 = HERE / "r5"
CONFIG = Path(".config")
ES = CONFIG / "emulationstation"
RA = CONFIG / "retroarch/config"
FB = CONFIG / "fightbox-r5"
UNITS = CONFIG / "system.d"
ARCADE = Path("roms/arcade")
MAME = "MAME 2003-Plus"
SERVICES = ["r5-menu.service"]


def read_xml(path, tag):
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.parse(path, parser).getroot()
    if root.tag != tag:
        raise ValueError(f"Unexpected root tag in {path}")
    return root


def xml_bytes(root):
    ET.indent(root, space="\t")
    return b'<?xml version="1.0"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"


def controller(path):
    root = read_xml(path, "inputList")
    entry = ET.parse(R5 / "r5.xml").getroot()
    matches = [n for n in root.findall("inputConfig")
               if n.get("deviceGUID") == entry.get("deviceGUID")]
    if len(matches) == 1 and matches[0].attrib == entry.attrib:
        if [n.attrib for n in matches[0]] == [n.attrib for n in entry]:
            return path.read_bytes()
    for old in matches:
        root.remove(old)
    root.append(entry)
    return xml_bytes(root)


def dial(storage, game):
    path = ARCADE / "mame2003-plus/cfg" / (game + ".cfg")
    saved = storage / path
    data = saved.read_bytes() if saved.exists() else initial_settings(
        storage / ARCADE / (game + ".zip"))
    return path, calibrated(data)


def profiles(storage):
    inputs = ES / "es_input.cfg"
    files = {
        inputs: controller(storage / inputs),
        Path("joypads/Arduino LLC Arduino Leonardo.cfg"): R5 / "arduino.cfg",
        FB / "menu-wheel.py": R5 / "menu-wheel.py",
        UNITS / "r5-menu.service": R5 / "r5-menu.service",
    }
    if (storage / ARCADE / "offroad.zip").is_file():
        files[RA / MAME / "offroad.cfg"] = R5 / "offroad.cfg"
        files[RA / MAME / "offroad.opt"] = R5 / "offroad.opt"
        files[RA / "remappings" / MAME / "offroad.rmp"] = R5 / "offroad.rmp"
        path, data = dial(storage, "offroad")
        files[path] = data
    return files
