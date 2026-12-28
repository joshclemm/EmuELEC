"""Patch the active P1 inputs in MAME 2003-Plus v9 settings on EmuELEC."""
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path


def ports(data):
    """Read both the driver's original table and the current table, in order."""
    if len(data) < 12 or data[:8] != b"MAMECFG\x09":
        raise ValueError("Expected MAME 2003-Plus v9 input settings")
    count, = struct.unpack_from(">I", data, 8)
    pos = 12
    tables = []
    for _ in range(2):
        table = []
        for _ in range(count):
            if pos + 10 > len(data):
                raise ValueError("Truncated MAME input record")
            kind, _, _, size = struct.unpack_from(">IHHH", data, pos)
            table.append((kind, pos, size))
            pos += 10 + 4 * size
            if pos > len(data):
                raise ValueError("Truncated MAME input sequence")
        tables.append(table)
    return tables


def calibrated(data, sensitivity=7, *, sprint_gears=False):
    defaults, active = ports(data)
    result = bytearray(data)
    # IPT_DIAL = 28. Bits 16..18 identify the player on the dial record.
    indices = [i for i, (kind, _, _) in enumerate(active) if kind & 0x700ff == 28]
    if len(indices) != 1 or indices[0] + 1 >= len(active):
        raise ValueError("Expected one P1 dial with an analog extension")
    idx = indices[0] + 1
    original = defaults[idx][0]
    current, offset, _ = active[idx]
    if (defaults[idx - 1][0] & 0x700ff != 28 or
            original & 255 != 63 or current & 255 != 63):
        raise ValueError("Unexpected MAME dial format")
    # IPT_EXTENSION stores sensitivity and digital step. Keep the original
    # digital turn rate, always scaling from the driver default on re-deploy.
    rate = ((original >> 8) & 255) * ((original >> 16) & 255)
    result[offset + 2] = sensitivity
    result[offset + 1] = min(255, round(rate / sensitivity))
    if sprint_gears:
        # Sprint 1 originally has explicit keyboard-only sequences for gears
        # 1..4. Use the default RetroPad binding for each of those buttons.
        gears = [(kind, at, size) for kind, at, size in active
                 if 16 <= (kind & 0x700ff) <= 19]
        if len(gears) != 4 or any(size != 1 for _, _, size in gears):
            raise ValueError("Unexpected Sprint 1 gear bindings")
        for _, at, _ in gears:
            struct.pack_into(">I", result, at + 10, 0x10008002)
    return bytes(result)


def initial_settings(rom):
    """Let the installed driver create a baseline without touching game saves."""
    with tempfile.TemporaryDirectory(prefix="r5-mame-") as tmp:
        work = Path(tmp)
        shutil.copyfile(rom, work / rom.name)
        # Isolate the config, saves and home, including on a first-ever launch.
        settings = {
            "video_driver": "null", "audio_driver": "null", "menu_driver": "null",
            "config_save_on_exit": "false", "content_runtime_log": "false",
            "history_list_enable": "false", "auto_overrides_enable": "false",
            "auto_remaps_enable": "false", "video_threaded": "false",
            "system_directory": tmp, "savefile_directory": tmp, "savestate_directory": tmp,
            "rgui_config_directory": tmp, "input_remapping_directory": tmp,
        }
        cfg = work / "retroarch.cfg"
        cfg.write_text("".join(f'{key} = "{value}"\n' for key, value in settings.items()))
        subprocess.run(
            ["retroarch", "--config", str(cfg), "-L", "/tmp/cores/mame2003_plus_libretro.so",
             "--max-frames=15", str(work / rom.name)],
            env=dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp), cwd=work,
            check=True, timeout=25, stdin=subprocess.DEVNULL,
        )
        # RetroArch can sort saves into a core-named subdirectory.
        files = list(work.glob(f"**/mame2003-plus/cfg/{rom.stem}.cfg"))
        if len(files) != 1:
            raise RuntimeError(f"Could not generate MAME defaults for {rom.name}")
        return files[0].read_bytes()
