"""Integration test with virtual R5 devices in a disposable ARM64 container."""
import hashlib
import os
import struct
import subprocess
import time
from pathlib import Path

ROOT = Path("/storage/roms")
PROGRAM = ROOT / "ports/offroad-hd"
DEVICES = Path("/dev/input/by-id")
R5 = "usb-Arduino_LLC_Arduino_Leonardo_HIDGDHIDLD-"
EDITIONS = ("offroad", "offroadt")


def fixture():
    if (not Path("/.dockerenv").exists() or Path("/dev/input").exists()
            or Path("/storage").exists() or not Path("package/art").is_dir()
            or not all(Path(name + ".zip").is_file() for name in EDITIONS)):
        raise SystemExit("Use a clean Docker test container with both ZIPs mounted.")
    PROGRAM.mkdir(parents=True)
    for name in ("offroad-hd", "libtcc.so"):
        (PROGRAM / name).write_bytes(Path("package", name).read_bytes())
        (PROGRAM / name).chmod(0o755)
    (PROGRAM / "art").symlink_to(Path("package/art").resolve())
    (ROOT / "arcade").mkdir()
    DEVICES.mkdir(parents=True)
    fds = []
    for name in (R5 + "if02-event-mouse", R5 + "if03-event-joystick", "usb-055a_0998-event-kbd"):
        os.mkfifo(DEVICES / name)
        fds.append(os.open(DEVICES / name, os.O_RDWR | os.O_NONBLOCK))
    return fds


def event(fd, code, value, kind=1):
    os.write(fd, struct.pack("llHHi", 0, 0, kind, code, value))


def tap(fd, code):
    event(fd, code, 1)
    time.sleep(.08)
    event(fd, code, 0)


def scores(game):
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in (PROGRAM / "saves" / game).glob("*.bin")}


def play(game, wheel, pad, pedals):
    (ROOT / "arcade" / (game + ".zip")).symlink_to(Path(game + ".zip").resolve())
    script = Path("entries", game + "-hd.sh").read_text()
    script = script.replace("=mali ", "=offscreen ").replace("=alsa", "=dummy")
    log = Path("/tmp", game + "-hd.log")
    proc = subprocess.Popen(["bash", "-c", script, "launcher", "-Pports", "--core=ports"])
    try:
        for _ in range(150):
            if proc.poll() is not None or (log.exists() and "Playing" in log.read_text()):
                break
            time.sleep(.1)
        assert proc.poll() is None and "Playing" in log.read_text(), log.read_text()
        tap(pad, 307)  # coin
        time.sleep(1.55)
        tap(pad, 306)  # start
        time.sleep(.3)
        event(pedals, 50, 1)
        tap(pedals, 45)
        event(wheel, 0, 90, 2)
        event(pedals, 50, 0)
        for code in (304, 305, 312, 312, 313, 313):
            tap(pad, code)
        event(pad, 307, 1)
        event(pad, 306, 1)
        assert proc.wait(timeout=8) == 0, log.read_text()
        for fd in (wheel, pad, pedals):
            try:
                assert not os.read(fd, 65536), "Input queue was not drained"
            except BlockingIOError:
                pass
        assert scores(game), "No saved records after clean exit"
        print(game, "clean exit and separate scores")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


if __name__ == "__main__":
    devices = fixture()
    play("offroad", *devices)
    before = scores("offroad")
    play("offroadt", *devices)
    assert before == scores("offroad")
