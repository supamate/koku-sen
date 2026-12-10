# koku-sen

A small helper for Roblox. Use your moves like normal; it takes it from there.

- Runs quietly in the background with a tray icon to close it
- Any screen size (1080p, 1440p, ...), fullscreen or windowed
- Windows only

## Reqs

1. Install [Python](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"**
   in the installer.
2. Double-click `START koku-sen.bat`. The first time it installs `numpy` and `dxcam`
   (see `requirements.txt`), runs a quick self-check, then starts.

Nothing pops up when it starts - a dark-red icon shows up by the clock.

## Keys (only while Roblox is the active window)

| Key | What it does |
|---|---|
| 1-4 | Your move keys (see `ARM_KEYS`) |
| F10 | On / off |
| Ctrl+F10 | Reload (after editing the settings) |
| / | Pause while typing in chat (Enter, Esc or a click resumes) |
| Ctrl+Shift+F10 | Exit (works anywhere) - or right-click the dark-red icon -> Exit |

## Settings

Open `koku_sen.pyw` in any text editor. The settings are at the top, each with a
short note. Save, then press **Ctrl+F10** in game.

`py koku_sen.pyw --selftest` checks that everything works on your PC.

## Files it creates

`koku_sen.log`, `koku_sen_errors.log` and `koku_sen.pid` are made next to the script
while it runs. They are personal to your PC and ignored by git.
