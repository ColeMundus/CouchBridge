# CouchBridge

Use the remote that came with your Android TV to control a Linux media PC. Switch to the PC’s HDMI input to play, pause and seek. Switch away and the remote stays with the TV. No USB-CEC adapter, phone, cloud account or second computer required.

**v0.1.0 preview** · [Download for Linux X11](https://github.com/ColeMundus/CouchBridge/releases/download/v0.1.0/couchbridge-0.1.0-linux-x11.tar.gz) · [Watch the 17-second demo](https://github.com/ColeMundus/CouchBridge/releases/download/v0.1.0/couchbridge-demo.mp4) · [Release notes](https://github.com/ColeMundus/CouchBridge/releases/tag/v0.1.0)

[![Demo of a remote seeking forward in mpv](docs/demo.png)](https://github.com/ColeMundus/CouchBridge/releases/download/v0.1.0/couchbridge-demo.mp4)

The demo shows actual mpv playback with an Android 15 emulator, a simulated remote and simulated HDMI state. The cards and remote graphic illustrate the test. CouchBridge itself runs in the background.

## Will it work here?

| Component | v0.1 requirements |
| --- | --- |
| TV | Android TV or Google TV built into the display, Android 9 or newer. Network ADB, Accessibility key filtering and Android TV input sessions must be available. |
| Remote | Bluetooth or IR remote reported as a physical, non-typing input device. Some manufacturers intercept keys before Android receives them. |
| PC | Linux X11 desktop with an active user systemd session and Python 3.10+. The installer can fetch dependencies on Ubuntu 24.04 or Debian 12. |
| Player | mpv or a browser such as Helium. There are experimental mappings for VLC, Plex HTPC, Chrome, Chromium, Brave and Firefox. |

This preview targets a PC connected directly to the TV over HDMI. Wayland, Windows, webOS, Tizen and external streaming sticks are outside this release. The TV firmware must expose the active HDMI session to ADB. Setup checks this before accepting a profile.

**Test coverage** — mpv and Helium playback have been exercised on virtual X11 desktops. HDMI discovery was checked on a TCL Android 14 TV. The companion and button handoff were tested in an Android 15 emulator. A physical remote through the entire release and Plex Web remain unverified. Please report your model and results in [Issues](https://github.com/ColeMundus/CouchBridge/issues).

## Install

1. On the TV, enable developer options and wireless or network debugging. Keep your keyboard handy during setup. Use a trusted local network.
2. [Download the Linux bundle](https://github.com/ColeMundus/CouchBridge/releases/download/v0.1.0/couchbridge-0.1.0-linux-x11.tar.gz) to the **media PC**. It includes the signed TV app. Run these commands in a terminal on that PC from the download directory.

   ```bash
   tar -xzf couchbridge-0.1.0-linux-x11.tar.gz
   cd couchbridge-0.1.0-linux-x11
   ./install.sh --deps
   ```

   Only the optional Debian/Ubuntu dependency step uses sudo. If the dependencies are already present, run `./install.sh` instead. To install the files without starting setup, use `./install.sh --no-setup`.

3. Choose a detected device or enter its connection address. For pairing-code mode, use the pairing address and code first, then the connection address shown by the TV. Approve the PC on the TV. Confirm installation of the companion.
4. Enable **CouchBridge** under the TV’s **Accessibility** settings. On TCL, allow this app to auto-start if prompted. Return to the PC’s HDMI input, close any menus and press Enter at the terminal.
5. Choose the remote from the list, confirm the detected HDMI port and press **OK on the TV remote** for the connection test. This step consumes OK without sending any desktop keys. Choose whether to start at login.

Open mpv or a browser, give it focus and wait a second for the connection. No app launches or account sign-ins happen automatically.

The launcher is `~/.local/bin/couchbridge`. Use the full path if your shell has not picked up that directory.

## Controls

| Remote | Browser navigation | Browser with media playing | mpv |
| --- | --- | --- | --- |
| OK | Enter | Pause, then OK again to resume | Play / pause |
| Left / Right | Previous / next focusable item | Seek 10 seconds | Seek using mpv defaults |
| Up / Down | Scroll | Arrow keys | Larger seek |
| Back | Browser back | Browser back | Escape |
| Play / Pause | Media key | Toggle playback | Toggle playback |

Power, Home, input selection, volume and mute stay with the TV. Browser playback uses the foreground browser process’s MPRIS session, which can belong to another tab. When a site lacks media support the browser receives keyboard shortcuts. Navigation follows the page’s tab order. A paused player returns to navigation after an arrow press. Desktop shortcuts can override media keys.

Remap buttons by app, using the built-in actions. For example, to turn Channel Up into play/pause and leave Back with the TV in a browser, run the following.

```bash
couchbridge bind browser PGUP TOGGLE
couchbridge bind browser BACK OFF
couchbridge bind browser BACK DEFAULT
couchbridge bind --help
```

The third command restores the default Back behavior. The four profiles are `browser`, `mpv`, `plex` and `vlc`.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| No TV listed | Run `adb devices -l`. Check TV authorization. Enter the connection address manually if mDNS discovery is unavailable. Use recent Android platform tools if `adb pair` is missing. |
| No usable HDMI ports | The TV must report physical HDMI hardware IDs and a main input session. Close overlays and rerun `couchbridge setup`. A stick plugged into the TV cannot see sibling inputs. |
| No companion or remote | Wake the remote. Confirm Accessibility is enabled and the TV allows background startup. Close other key remappers. Check both IR and Bluetooth entries. |
| No response | Run `couchbridge doctor`, then `couchbridge test`. Keep the selected HDMI input visible. For normal use focus a supported media window. |
| A TV reboot changed the debugging port | Reconnect with `couchbridge setup`. The relay retries the saved address and checks TV identity before using it. |
| Buttons feel slow or the TV handles them | Avoid congested Wi-Fi. The companion returns control to the TV if approval takes longer than 300 ms. Some TV menus share the HDMI window and cannot be distinguished. |

Run `journalctl --user -u couchbridge.service -n 20` for connection messages. Redact device details before sharing logs. The app list and focus checks reduce accidental input. They are not a security boundary.

## Privacy and removal

The TV app has Accessibility key filtering. It accepts a fixed set of media and navigation buttons from selected devices. It requests neither screen-content access nor Internet permission. The companion talks to the PC over the authorized ADB connection. The PC checks the TV’s main input session and foreground window, then confirms the active X11 app before sending a command. Ordinary use does not record button presses. The interactive test prints button names. Settings live in `~/.config/couchbridge/config.json`.

ADB gives an authorized computer broad access to the TV. Use a trusted PC and network. CouchBridge adds no public network listener. Wireless debugging must stay available during use. Prefer pairing-code mode where supported.

```bash
couchbridge stop
couchbridge start
couchbridge autostart off
couchbridge uninstall
```

Uninstall offers to remove the paired TV app as well. If the TV is offline, decline and remove CouchBridge in Android Settings → Apps. You can disable the Accessibility service at any time. Revoke the PC’s debugging authorization and turn off debugging on the TV when you no longer need it. System packages and developer signing keys are left intact.

## Develop

Use JDK 17, Android SDK platform 35, build-tools 35.0.0, zip and OpenSSL. Set `ANDROID_HOME` if the SDK is outside `~/Android/Sdk`. The Linux dependencies are `adb`, `xdotool`, `xprop`, Python 3, PyGObject, GTK 3 introspection data and systemd user tools.

```bash
python3 -B -m unittest discover -s tests -v
./tv/build.sh
./scripts/package.sh
./install.sh
```

For the optional desktop test, install Xvfb, xauth, xfwm4, dbus-run-session, xmessage and mpv. Run `./tests/desktop.sh`. It also tests a temporary Helium profile when available.

The first build generates a private signing key under the user data directory, outside the project. Set `COUCHBRIDGE_SIGNING_DIR` to override it. Keep it private and back it up. Android requires the same key for updates. Switching between a release and a local build requires uninstalling the previous app and re-enabling Accessibility. For normal upgrades, run the new release installer and allow the wizard to update the companion.

[MIT license](LICENSE) · Contributions and hardware reports welcome.
