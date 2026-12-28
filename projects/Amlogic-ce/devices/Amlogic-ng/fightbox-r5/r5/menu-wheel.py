#!/usr/bin/python3
"""Map only the R5 dial to menu navigation. Never grab or rewrite mouse input."""
import os
from contextlib import closing
import select
import time
from pathlib import Path
from evdev import InputDevice, UInput, ecodes as C

INPUT = Path("/dev/input/by-id")
R5 = "usb-Arduino_LLC_Arduino_Leonardo_HIDGDHIDLD-"
STEP = 62             # about 36 entries per slow turn
REPEAT = 0.085
PRESS = 0.047

def context(dial):
    """ES closes the joystick on game launch. Check for a running game first."""
    frontend = False
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/"+pid+"/comm") as f:
                name = f.read().strip()
            if name not in ("retroarch", "retroarch32", "emulationstatio"):
                continue
            proc = Path("/proc")/pid
            if name in ("retroarch", "retroarch32"):
                args = (proc/"cmdline").read_bytes().split(b"\0")
                if b"--menu" in args or b"-L" not in args:
                    return "menu"
                if any(arg.endswith(b"/offroad.zip") for arg in args) and any(
                        arg.endswith(b"/mame2003_plus_libretro.so") for arg in args):
                    # offroad.cfg unbinds these keys for the game. RetroArch's
                    # menu reads arrow keys separately, even when unbound.
                    return "offroad"
                return "other-core"
            if name == "emulationstatio":
                frontend = any(os.readlink(fd) == dial for fd in (proc/"fd").iterdir())
        except OSError:
            continue
    return "menu" if frontend else "none"

def translate(dial, buttons, keys):
    last = last_step = checked = 0.
    total = 0
    held = None
    mode = "none"
    while True:
        delay = max(0, last_step + PRESS - time.monotonic()) if held else None
        ready, _, _ = select.select([dial], [], [], delay)
        now = time.monotonic()
        if held and now >= last_step + PRESS:
            keys.write(C.EV_KEY, held, 0)
            keys.syn()
            held = None
        if not ready:
            continue
        dx = sum(e.value for e in dial.read() if e.type == C.EV_REL and e.code == C.REL_X)
        if not dx:
            continue
        if now - last > 0.30 or dx * total < 0:
            total = 0
        last = now
        total += dx
        if abs(total) < STEP:
            continue
        if now - last_step < REPEAT:
            total = min(STEP, max(-STEP, total))
            continue
        down = total > 0
        total = 0
        if now - checked > 0.30:
            mode = context(os.path.realpath(dial.path))
            checked = now
        # Outside Super Off Road, require Select in a loaded RetroArch core.
        # Ordinary spins in unrelated games must never send directions.
        if mode == "none" or (mode == "other-core" and C.BTN_NORTH not in buttons.active_keys()):
            continue
        held = C.KEY_DOWN if down else C.KEY_UP
        keys.write(C.EV_KEY, held, 1)
        keys.syn()
        last_step = time.monotonic()

def serve():
    while True:
        try:
            mouse = next(INPUT.glob(R5+"*event-mouse"), None)
            pad = next(INPUT.glob(R5+"*event-joystick"), None)
            if mouse and pad:
                with closing(InputDevice(str(mouse))) as dial, closing(InputDevice(str(pad))) as buttons:
                    if (dial.info.vendor, dial.info.product) != (0x2341, 0x8036):
                        raise RuntimeError("Wrong R5 device")
                    with UInput({C.EV_KEY: [C.KEY_UP, C.KEY_DOWN]}, name="FightBox R5 Menu", bustype=C.BUS_VIRTUAL) as keys:
                        print("R5 navigation ready", mouse, flush=True)
                        translate(dial, buttons, keys)
        except OSError as err:
            print("R5 offline:", err, flush=True)
        time.sleep(1)

if __name__ == "__main__":
    serve()
