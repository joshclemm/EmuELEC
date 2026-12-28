"""Manage only the two HD launchers, their metadata and the optional built package."""
import hashlib
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

from profiles import ARCADE, HERE, read_xml, xml_bytes

SOURCE = HERE / "hd"
HD = Path("roms/ports/offroad-hd")
PORTS = Path("roms/ports_scripts")
EDITIONS = ("offroad", "offroadt")
NOTICES = ("THIRD_PARTY_NOTICES.md", "TinyCC-LGPL.txt", "TinyCC-README.md",
           "minizip-notice.txt")


def merge_ports(path):
    root = read_xml(path, "gameList") if path.exists() else ET.Element("gameList")
    changed = False
    for item in ET.parse(SOURCE / "entries/gamelist.xml").findall("game"):
        name = Path(item.findtext("path"))
        existing = [g for g in root.findall("game")
                    if Path(g.findtext("path", "")) in (name, "/storage" / PORTS / name)]
        if len(existing) > 1:
            raise ValueError(f"Duplicate Ports entry for {name}")
        if not existing:
            root.append(item)
            changed = True
            continue
        for field in item:
            if field.tag == "path":
                continue
            game = existing[0]
            if game.findtext(field.tag) != field.text:
                if game.find(field.tag) is None:
                    ET.SubElement(game, field.tag)
                game.find(field.tag).text = field.text
                changed = True
    return xml_bytes(root) if changed else path.read_bytes()


def checked_files(package):
    """Use the curated art list, never traverse saves or unrelated package files."""
    for name in NOTICES:
        if not (package / name).is_file():
            raise FileNotFoundError(package / name)
        yield name
    for manifest in ("art.sha256", "binary.sha256"):
        lines = (package / manifest).read_text().splitlines()
        if manifest == "art.sha256":
            if lines != (SOURCE / manifest).read_text().splitlines():
                raise ValueError("Expected the Offroad HD 1.1 art pack")
        elif sorted(line[66:] for line in lines) != ["libtcc.so", "offroad-hd"]:
            raise ValueError("Unexpected binary manifest")
        for line in lines:
            digest, name = line.split("  ", 1)
            with (package / name).open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != digest:
                    raise ValueError(f"Failed checksum for {name}")
            yield name
        yield manifest


def preview(package, game, arcade):
    # --check uses memory-backed video and never loads or writes NVRAM.
    with tempfile.TemporaryDirectory(prefix="r5-preview-") as tmp:
        shot = Path(tmp) / (game + ".png")
        subprocess.run([str(package / "offroad-hd"), game, str(arcade), "--check", str(shot)],
                       check=True, timeout=90, cwd=package, stdin=subprocess.DEVNULL)
        return shot.read_bytes()


def add_ports(storage, files, package=None):
    """Reuse the installed player, or install a locally built one with --hd."""
    installed = storage / HD
    if package is None and not (installed / "offroad-hd").is_file():
        print("No HD player installed. Use --hd with a built package to add both ports.")
        return []
    for game in EDITIONS:
        rom = storage / ARCADE / (game + ".zip")
        if not rom.is_file():
            raise FileNotFoundError(rom)
    if package is not None:
        for name in checked_files(package):
            files[HD / name] = package / name
    else:
        package = installed
        for name in ("offroad-hd", "libtcc.so", "art"):
            if not (installed / name).exists():
                raise FileNotFoundError(installed / name)

    entries = []
    for game in EDITIONS:
        launcher = PORTS / (game + "-hd.sh")
        image = PORTS / "images" / (game + "-hd.png")
        files[launcher] = SOURCE / "entries" / launcher.name
        entries.append(f"/storage/{launcher}")
        if not (storage / image).is_file():
            files[image] = preview(package, game, storage / ARCADE)
    listing = PORTS / "gamelist.xml"
    files[listing] = merge_ports(storage / listing)
    return entries
