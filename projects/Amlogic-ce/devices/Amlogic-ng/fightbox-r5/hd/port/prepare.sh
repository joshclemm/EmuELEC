#!/bin/bash
set -eu
mkdir -p obj package
# Keep the pinned driver's chip tables. The cabinet reads ZIP members using
# minizip instead of compiling the desktop loader and its dependencies.
src=upstream/src
{
    echo '#include "core/romset.h"'
    sed -n '/^namespace offroad {/,/^constexpr std::uintmax_t kMaxZipBytes/{ /kMaxZipBytes/!p; }' "$src/core/romset.cpp"
    echo '}'
    sed -n '/^const GameSet\& game_set/p; /^Romset Romset::blank/,/^}/p' "$src/core/romset.cpp"
    echo '}'
} > obj/loader.cpp
python3 - <<'PY'
from pathlib import Path
import json
s=Path('upstream/src/cpu/z80/z80_sem.h').read_text()
Path('obj/z80_sem_text.cpp').write_text('namespace offroad::recomp { const char* z80_sem_source() { return '+json.dumps(s)+'; } }')
PY
tcc=upstream/third_party/tinycc
cat >obj/config.h <<EOF
#define TCC_VERSION "$(head -1 "$tcc/VERSION")"
#define CONFIG_TCC_PREDEFS 1
#define CONFIG_TCC_BACKTRACE 0
#define CONFIG_TCC_BCHECK 0
#define CONFIG_TCC_SEMLOCK 0
EOF
gcc -DC2STR=1 "$tcc/conftest.c" -o obj/tcc_c2str
obj/tcc_c2str "$tcc/include/tccdefs.h" obj/tccdefs_.h
gcc -shared -fPIC -O2 -fno-strict-aliasing -Iobj -I"$tcc" "$tcc/libtcc.c" -o package/libtcc.so -lm -ldl
cp "$tcc/COPYING" package/TinyCC-LGPL.txt
cp "$tcc/README.md" package/TinyCC-README.md
cp upstream/THIRD_PARTY_NOTICES.md package/
cp /usr/share/doc/libminizip-dev/copyright package/minizip-notice.txt
