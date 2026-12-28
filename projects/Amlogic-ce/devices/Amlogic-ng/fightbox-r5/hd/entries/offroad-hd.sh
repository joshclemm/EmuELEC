#!/bin/bash
# Super Off Road HD — launched by EmuELEC through emuelecRunApp.sh.
cd /storage/roms/ports/offroad-hd || exit 1
export SDL_VIDEODRIVER=mali SDL_RENDER_DRIVER=opengles2 SDL_AUDIODRIVER=alsa
exec ./offroad-hd offroad /storage/roms/arcade > /tmp/offroad-hd.log 2>&1
