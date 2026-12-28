"""Cabinet-side deployment. The default operation only compares files."""
import argparse
import filecmp
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from profiles import FB, SERVICES, profiles
from hd_ports import SOURCE, add_ports

STORAGE = Path("/storage")
FRONTEND = "emustation.service"


def systemctl(*args):
    subprocess.run(["systemctl", *args], check=True)


def status(test, name):
    return subprocess.call(["systemctl", test, "--quiet", name]) == 0


def executable(path):
    return path.suffix == ".sh" or path.name == "offroad-hd"


def different(path, content):
    if path.is_symlink():
        raise ValueError(f"Will not replace symlink {path}")
    if not path.exists():
        return True
    if isinstance(content, Path):
        if content.suffix in (".py", ".service"):
            return path.read_bytes().rstrip(b"\n") != content.read_bytes().rstrip(b"\n")
        if executable(path) and not os.access(path, os.X_OK):
            return True
        return not filecmp.cmp(path, content, shallow=False)
    if path.suffix == ".rmp":
        # RetroArch reorders remap keys on exit.
        return sorted(path.read_bytes().splitlines()) != sorted(content.splitlines())
    return path.read_bytes() != content


def changes(storage, files):
    return {p: src for p, src in files.items() if different(storage / p, src)}


def replace(path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".r5-")
    try:
        with os.fdopen(fd, "wb") as f:
            if isinstance(source, Path):
                with source.open("rb") as src:
                    shutil.copyfileobj(src, f)
            else:
                f.write(source)
            f.flush()
            os.fsync(f.fileno())
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
        # EmuELEC's FAT ROM volume already sets the mode through mount masks.
        desired = 0o755 if executable(path) else mode
        if os.stat(tmp).st_mode & 0o777 != desired:
            os.chmod(tmp, desired)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def write_changes(storage, pending):
    backup = storage / FB / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup.mkdir(parents=True, mode=0o700)
    print(f"Backup: {backup}", flush=True)
    # Finish backing up every existing file before the first replacement.
    added = []
    for rel in pending:
        dest = storage / rel
        if dest.exists():
            (backup / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, backup / rel)
        else:
            added.append(str(rel))
    (backup / "created.txt").write_text("".join(f"{p}\n" for p in added))
    written = []
    try:
        for rel, source in pending.items():
            replace(storage / rel, source)
            written.append(rel)
        if changes(storage, pending):
            raise RuntimeError("Verification failed")
    except BaseException:
        for rel in reversed(written):
            if (backup / rel).exists():
                replace(storage / rel, backup / rel)
            else:
                (storage / rel).unlink()
        raise


def ensure_idle():
    if any(Path(p).exists() for p in ("/tmp/game.running", "/tmp/EE_LASTVIDEO")):
        raise SystemExit("Exit the game and return to EmulationStation first.")
    for proc in Path("/proc").glob("[0-9]*/comm"):
        try:
            if proc.read_text().strip() in ("retroarch", "retroarch32", "offroad-hd"):
                raise SystemExit("Exit the game and return to EmulationStation first.")
        except OSError:
            continue


def plan(storage, package=None):
    files = {}
    ports = add_ports(storage, files, package)
    files.update(profiles(storage, ports))
    return changes(storage, files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--hd", action="store_true")
    args = parser.parse_args()
    package = SOURCE / "package" if args.hd else None
    if not (STORAGE / "roms/arcade").is_dir() or not Path("/dev/uinput").exists():
        raise SystemExit("Expected an EmuELEC cabinet with mounted ROMs and uinput.")
    import evdev  # Verify the helper dependency before writing anything.

    ensure_idle()
    pending = plan(STORAGE, package)
    for name in pending:
        print(f"Update {name}")
    services = [unit for unit in SERVICES if not (
        status("is-enabled", unit) and status("is-active", unit))]
    print(f"{len(pending)} file changes, {len(services)} inactive or disabled services")
    if not args.apply or not (pending or services):
        return
    ensure_idle()
    active = status("is-active", FRONTEND)
    try:
        if active:
            systemctl("stop", FRONTEND)
        # The frontend writes XML when it exits. Merge again with the final version.
        pending = plan(STORAGE, package)
        if pending:
            write_changes(STORAGE, pending)
        systemctl("daemon-reload")
        systemctl("enable", *SERVICES)
        systemctl("restart", *SERVICES)
        for service in SERVICES:
            systemctl("is-active", "--quiet", service)
    finally:
        if active:
            systemctl("start", FRONTEND)


if __name__ == "__main__":
    main()
