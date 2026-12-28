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
SERVICES = ["r5-menu.service", "r5-racing.service"]
RACING = HERE / "racing"
FBNEO = "FinalBurn Neo"
GAMES = """
offroad offroadt ssprint csprint indyheat hotrod roughrac sprint1 amspdwy redlin2p
grudge chqflag dirtfoxj f1dream f1gp f1gp2 crshrace driftout drifto94 gtmr
gtmr2 trally neodrift overtop wrally backfire blmbycar crzrally roadf rallybik
""".split()
DIAL = set("offroad offroadt ssprint csprint indyheat hotrod sprint1 amspdwy redlin2p grudge dirtfoxj".split())
PEDAL = set("offroad offroadt ssprint csprint indyheat hotrod redlin2p chqflag dirtfoxj".split())
FINALBURN = set("roughrac driftout gtmr2 trally neodrift overtop".split())
COLLECTION = "Top Down Racing"
CORE_CONFIG = CONFIG / "emuelec/configs/emuelec.conf"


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
    return path, calibrated(data, 12 if game == "dirtfoxj" else 7,
                            sprint_gears=game == "sprint1")


def profiles(storage, ports=()):
    inputs = ES / "es_input.cfg"
    files = {
        inputs: controller(storage / inputs),
        Path("joypads/Arduino LLC Arduino Leonardo.cfg"): R5 / "arduino.cfg",
        FB / "menu-wheel.py": R5 / "menu-wheel.py",
        UNITS / "r5-menu.service": R5 / "r5-menu.service",
    }
    games = [g for g in GAMES if (storage / ARCADE / (g + ".zip")).is_file()]
    for game in games:
        core = FBNEO if game in FINALBURN else MAME
        cfg, remap = bindings(game)
        files[RA / core / (game + ".cfg")] = cfg
        files[RA / "remappings" / core / (game + ".rmp")] = remap
        files[RA / core / (game + ".opt")] = (
            RACING / "fbneo.opt" if game in FINALBURN else R5 / "offroad.opt")
        if game in DIAL:
            path, data = dial(storage, game)
            files[path] = data
    files[FB / "racing.py"] = RACING / "racing.py"
    files[UNITS / "r5-racing.service"] = RACING / "r5-racing.service"
    digital = sorted(set(games) - DIAL)
    files[FB / "digital-racing.txt"] = "".join(g + "\n" for g in digital).encode()
    if FINALBURN.intersection(games):
        files[CORE_CONFIG] = select_cores(storage / CORE_CONFIG, games)
    if games or ports:
        entries = [f"/storage/{ARCADE}/{g}.zip" for g in games] + list(ports)
        files.update(collection(storage, entries))
    return files


def template(name):
    return dict(line.split(" = ", 1) for line in (R5 / name).read_text().splitlines())


def encode(settings):
    return "".join(f"{k} = {v}\n" for k, v in settings.items()).encode()


def bindings(game):
    """Derive the two RetroArch files from the known-good Off Road layout."""
    cfg = template("offroad.cfg")
    remap = template("offroad.rmp")

    def player(**values):
        for key, value in values.items():
            cfg["input_player1_" + key] = f'"{value}"'

    def buttons(**values):
        for key, value in values.items():
            remap["input_player1_btn_" + key] = f'"{value}"'

    # Analog gas uses RetroPad R (11). Digital gas uses button 1 (RetroPad B).
    if game not in PEDAL:
        del cfg["input_player1_r"]
        del remap["input_player1_btn_a"]
        player(a_btn=1, b_btn=0, b="m", a="x")
    if game not in DIAL:
        player(left="h", right="j")

    if game in ("ssprint", "csprint", "redlin2p"):
        del cfg["input_player1_b"]
        player(start="x")
        buttons(b=3)
    elif game == "chqflag":
        buttons(b=8, start=3)
    elif game == "dirtfoxj":
        del cfg["input_player1_b"]
        player(l="x")
        buttons(b=10, left=4, right=5)
    elif game == "indyheat":
        buttons(start=8)
    elif game == "sprint1":
        player(a="nul", l="x")
        buttons(left=1, right=9)
    elif game == "amspdwy":
        player(a="nul", r="x")
        buttons(a=0, r=0)
    return encode(cfg), encode(remap)


def select_cores(path, games):
    lines = path.read_text().splitlines() if path.exists() else []
    for game in sorted(FINALBURN.intersection(games)):
        for key, value in (("core", "fbneo"), ("emulator", "libretro")):
            prefix = f'arcade["{game}.zip"].{key}='
            matches = [i for i, line in enumerate(lines) if line.startswith(prefix)]
            if len(matches) > 1:
                raise ValueError(f"Duplicate cabinet setting {prefix}")
            if matches:
                lines[matches[0]] = prefix + value
            else:
                lines.append(prefix + value)
    return ("\n".join(lines) + "\n").encode()


def collection(storage, entries):
    """Add installed games without deleting personal additions or changing their order."""
    listing = ES / "collections" / f"custom-{COLLECTION}.cfg"
    path = storage / listing
    lines = path.read_text().splitlines() if path.exists() else []
    lines.extend(entry for entry in entries if entry not in lines)
    files = {listing: ("\n".join(lines) + "\n").encode()}
    settings = ES / "es_settings.cfg"
    root = read_xml(storage / settings, "config")
    key = "CollectionSystemsCustom"
    setting = root.find(f"string[@name='{key}']")
    if setting is None:
        setting = ET.SubElement(root, "string", name=key)
    active = [s for s in setting.get("value", "").split(",") if s]
    if COLLECTION not in active:
        setting.set("value", ",".join(active + [COLLECTION]))
        files[settings] = xml_bytes(root)
    return files
