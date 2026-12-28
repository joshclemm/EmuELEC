# FightBox R5 on EmuELEC 4.8

This is an opt-in deployment for an Amlogic-ng cabinet. It uses the Arduino Leonardo
R5 in port 1, its REL_X spinner as mouse 0, and the 055a:0998 keyboard pedals.
The left pedal sends X and the right sends M. The helpers need Python 3.11,
python-evdev, uinput and systemd, as provided on the tested Beelink installation.

## Deploy over SSH

Use an SSH alias or root@host with a verified host key. First mount the ROM
volume, start EmulationStation once and return to its menu. From this directory run

```sh
./deploy root@cabinet           # preview only
./deploy root@cabinet --apply   # install and reload the frontend if needed
```

SSH handles authentication. To reuse a connected master, set `R5_SSH_SOCKET`
to its socket path. The script stages selected files under /tmp and cleans them
up on exit. It leaves absent games out. If a dial game has no input file yet,
RetroArch opens a temporary copy with null video and audio to obtain the matching
driver defaults. This also happens during preview. Game ZIPs and saves stay on
the cabinet.

Applying replaces the R5 profile and managed per-game files. It preserves other
controllers and edits only the active P1 dial in the game's MAME settings.
Backups live under `/storage/.config/fightbox-r5/backups/<timestamp>`. To undo,
stop EmulationStation, disable the added service with
`systemctl disable --now r5-menu.service`, restore saved files relative to
`/storage` and review `created.txt` before removing new files. Keep later user
changes. Run `systemctl daemon-reload` and start EmulationStation again.
The joypad overlay reads from `/storage/joypads` on boot.

## Controls

Spin to scroll, X/Y to move left/right, A to choose and B to go back.
Start and Select are the two side buttons. In Super Off Road, Select adds a credit,
Start confirms, A or the right pedal accelerates and B or the left pedal fires
nitro. Start + Select exits. Hold Start for RetroArch. In other RetroArch games
hold Select while turning to scroll the menu.

Run `python3 -m unittest discover -s tests` here to exercise the installer in
temporary directories.
