#!/usr/bin/python3
"""Brief left/right presses from a FightBox R5 in selected digital racing games."""
import os
from pathlib import Path
from contextlib import closing
import select
import time
from evdev import InputDevice, UInput, ecodes as E

ID = Path('/dev/input/by-id')
GAMES = {os.fsencode('/storage/roms/arcade/'+g+'.zip')
         for g in Path(__file__).with_name('digital-racing.txt').read_text().split()}
CORES = {b'mame2003_plus_libretro.so', b'fbneo_libretro.so'}
# The matching per-game overrides bind H/J. Neither key is a global hotkey.
LEFT, RIGHT = E.KEY_H, E.KEY_J

def matches(args):
    return bool(GAMES.intersection(args)) and any(a.rsplit(b'/', 1)[-1] in CORES for a in args)

def driving():
    if not Path('/tmp/game.running').exists():
        return False
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc/'comm').read_text().strip() not in ('retroarch','retroarch32'):
                continue
            if matches((proc/'cmdline').read_bytes().split(b'\0')):
                return True
        except OSError:
            continue
    return False

class Steering:
    def __init__(self, send):
        self.send = send
        self.held = None
        self.last = self.until = 0.
        self.motion = 0
    def release(self):
        if self.held is not None:
            self.send(self.held, 0)
        self.held = None
        self.motion = 0
    def move(self, now, dx):
        if now-self.last > .12 or self.motion*dx < 0:
            self.motion = 0
        self.last = now
        self.motion += dx
        key = RIGHT if dx > 0 else LEFT
        if self.held and self.held != key:
            self.release()
            self.motion = dx
        if not self.held and abs(self.motion)<8:
            return
        if not self.held:
            self.held = key
            self.send(self.held, 1)
        self.until = now+.095
        self.motion = 0

def run(mouse, pad, keys):
    def send(k, v):
        keys.write(E.EV_KEY, k, v)
        keys.syn()
    ctrl = Steering(send)
    checked = 0.
    active = False
    try:
        while True:
            delay = max(0,ctrl.until-time.monotonic()) if ctrl.held else None
            ready,_,_ = select.select([mouse],[],[],delay)
            now = time.monotonic()
            if ctrl.held and now >= ctrl.until:
                ctrl.release()
            if not ready:
                continue
            dx=sum(e.value for e in mouse.read() if e.type==E.EV_REL and e.code==E.REL_X)
            if not dx:
                continue
            if now-checked>.22:
                active=driving()
                checked=now
            if active and E.BTN_NORTH not in pad.active_keys():
                ctrl.move(now,dx)
            else:
                ctrl.release()
    finally:
        ctrl.release()

def main():
    while True:
        try:
            mouse = next(ID.glob('usb-Arduino_LLC_Arduino_Leonardo_HIDGDHIDLD-*event-mouse'),None)
            pad = next(ID.glob('usb-Arduino_LLC_Arduino_Leonardo_HIDGDHIDLD-*event-joystick'),None)
            if mouse and pad:
                with closing(InputDevice(str(mouse))) as wheel, closing(InputDevice(str(pad))) as buttons:
                    if all((d.info.vendor,d.info.product)==(0x2341,0x8036) for d in (wheel,buttons)):
                        with UInput({E.EV_KEY:[LEFT,RIGHT]},name='FightBox R5 Digital Steering',bustype=E.BUS_VIRTUAL) as keys:
                            print('Ready for',len(GAMES),'games',flush=True)
                            run(wheel,buttons,keys)
        except OSError as e:
            print('R5 offline',e,flush=True)
        time.sleep(1)
if __name__=='__main__':
    main()
