# CouchBridge

Map your TV remote to keyboard shortcuts in the focused Linux X11 window. CouchBridge only sends keys while the TV shows your PC’s HDMI input.

[Download the Debian/Ubuntu package](https://github.com/ColeMundus/CouchBridge/releases/download/v0.2.0/couchbridge_0.2.0_all.deb) and run these commands in the download folder on your PC.

```sh
sudo apt install ./couchbridge_0.2.0_all.deb
couchbridge
```

First launch pairs a compatible TV with built-in Android TV or Google TV and installs the included companion. It needs network debugging (ADB) and Accessibility. Press Ctrl+C to stop. Run `couchbridge` to start again.

Edit [`~/.config/couchbridge/keys.conf`](keys.conf) to remap buttons. Changes apply on the next press. Comment out a button to leave it with the TV.

```ini
OK = Return
BACK = Alt+Left
PLAY_PAUSE = space
```
