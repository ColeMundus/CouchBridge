#!/bin/bash
# Reuse the receiver on an isolated X11 display and D-Bus, never on the user's desktop.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${1:-}" != --inside ]]; then
  CB_TEST=$(mktemp -d)
  export CB_TEST
  trap 'rm -rf -- "$CB_TEST"' EXIT
  export XDG_CONFIG_HOME="$CB_TEST/config" XDG_CACHE_HOME="$CB_TEST/cache"
  xvfb-run -a -s "-screen 0 1280x720x24" dbus-run-session -- bash "$0" --inside
  exit
fi
test -d "$CB_TEST" && [[ "$DISPLAY" != :0 ]] || exit 1
xfwm4 --compositor=off >"$CB_TEST/wm.log" 2>&1 &
for _ in {1..120}; do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'; then break; fi
    sleep .1
done
if ! xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'; then
    cat "$CB_TEST/wm.log"
    exit 1
fi
mpv --no-config --no-terminal --ao=null --pause --force-window --vo=x11 --input-ipc-server="$CB_TEST/mpv.sock" --fullscreen 'av://lavfi:testsrc=size=320x180:rate=12' &
mpvpid=$!
if ! timeout 12 xdotool search --onlyvisible --sync --class '^mpv$' windowactivate --sync; then
    cat "$CB_TEST/wm.log"
    xwininfo -root -tree
    exit 1
fi
xprop -id "$(xdotool getactivewindow)" WM_CLASS _NET_WM_PID
python3 -B - <<'PY'
import json, os, socket, subprocess, time
from couchbridge import player
s = socket.socket(socket.AF_UNIX)
s.connect(os.environ['CB_TEST']+'/mpv.sock')
def paused():
    s.sendall(b'{"command":["get_property","pause"]}\n')
    return json.loads(s.recv(1024).splitlines()[0])['data']
for _ in range(60):
    target=player.foreground()
    if target and target[0]=='mpv':break
    time.sleep(.05)
assert target and target[0]=='mpv', target
assert paused()
assert player.send(target,"OK")
time.sleep(.2)
assert not paused()
assert player.send(target,"TOGGLE")
time.sleep(.2)
assert paused()
other=subprocess.Popen(['xmessage','Focus guard test'])
subprocess.run(["timeout","8","xdotool","search","--onlyvisible","--sync","--class","^Xmessage$","windowactivate","--sync"],check=True)
assert not player.foreground()
assert not player.send(target,"OK")
other.terminate()
print("mpv playback and focus guard passed")
PY
kill "$mpvpid" || true
if ! command -v helium >/dev/null; then echo 'Helium not installed. Skipping browser test.'; exit 0; fi
python3 -B - <<'PY'
import wave,os
with wave.open(os.environ['CB_TEST']+'/silence.wav','wb') as w:
    w.setparams((1,2,44100,0,'NONE','not compressed'))
    w.writeframes(bytes(44100*2*90))
PY
helium --autoplay-policy=no-user-gesture-required --no-first-run --no-default-browser-check --disable-background-networking --disable-sync --disable-gpu --password-store=basic --user-data-dir="$CB_TEST/profile" "file://$CB_TEST/silence.wav" >"$CB_TEST/browser.log" 2>&1 &
browser=$!
sleep 4
xprop -id "$(xdotool getactivewindow)" WM_CLASS _NET_WM_PID
python3 -B - <<'PY'
from couchbridge import player
t=player.foreground()
print(t)
assert t and t[0]=='browser'
from gi.repository import Gio, GLib
import time
bus=Gio.bus_get_sync(Gio.BusType.SESSION)
def call(name,path,interface,func,arg=None):
    return bus.call_sync(name,path,interface,func,arg,None,Gio.DBusCallFlags.NO_AUTO_START,500,None).unpack()[0]
db = 'org.freedesktop.DBus'
names=call(db, '/org/freedesktop/DBus',db,'ListNames')
players=[n for n in names if n.startswith('org.mpris.MediaPlayer2.')]
print('Players',players)
assert players
def status():
    return call(players[0],'/org/mpris/MediaPlayer2','org.freedesktop.DBus.Properties','Get',GLib.Variant('(ss)',('org.mpris.MediaPlayer2.Player','PlaybackStatus')))
print('Initial status',status())
assert status()=='Playing'
def position():
    return call(players[0],'/org/mpris/MediaPlayer2','org.freedesktop.DBus.Properties','Get',GLib.Variant('(ss)',('org.mpris.MediaPlayer2.Player','Position')))
before=position()
assert player.send(t,'RIGHT')
time.sleep(.35)
print('Seek delta',position()-before)
assert position()-before > 7_000_000
for key,expected in [('OK','Paused'),('OK','Playing'),('TOGGLE','Paused'),('PLAY','Playing'),('PAUSE','Paused')]:
    assert player.send(t,key)
    time.sleep(.25)
    print('Browser media',key,status())
    assert status()==expected
for key in ('RIGHT','LEFT','UP','DOWN','OK','BACK'):
    assert player.send(t,key),key
    print('Browser key sent',key)
PY
kill "$browser" || true
sleep 1
