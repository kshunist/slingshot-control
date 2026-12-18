# Slingshot Control

**Pull, aim, shot** — switch macOS desktops, full-screen apps and windows with one four-finger gesture on the trackpad.

<p>
  <img src="docs/aim-desktop.png" width="32%" alt="Aiming at a desktop">
  <img src="docs/open-windows.png" width="32%" alt="Picking a window on that desktop">
  <img src="docs/apps.png" width="32%" alt="Full-screen apps on the arc">
</p>

macOS lines your spaces up in a row, so a far desktop means swiping again and again, overshooting, and remembering where things are. Slingshot Control puts every space on one arc: put four fingers on the trackpad, pull back like a slingshot, aim the opposite way, and let go.

## Features
- **One gesture to any space**: every desktop and full-screen app open now is a segment of the arc, read again at every pull
- **Windows too**: aim at a desktop and click (or lift one finger, or pull further) to open its windows on a second arc, then pick one
- **Cancel** by coming back to the centre before you let go
- **Liquid Glass** arc on macOS 26 that follows your accent colour
- **Settings** for sensitivity, size, glass, highlight colour, pull stretch and haptics

## Requirements
- macOS 15 or later (the glass look needs macOS 26; earlier versions draw a flat arc)
- A Mac trackpad (built-in or Magic Trackpad)

## Install
1. Download **SlingshotControl.zip** from the [latest release](../../releases/latest) and unzip it.
2. Move **SlingshotControl.app** to your Applications folder.
3. Open it. macOS will say it cannot verify the developer (the app is not notarized yet). Click **Done**, then go to **System Settings › Privacy & Security**, scroll down and click **Open Anyway** next to SlingshotControl. You only do this once.
4. The app lives in the menu bar. Its window opens on the **Setup** tab: follow **Your steps** 1–5 until each one shows ✓.

### The setup steps (also shown in the app)
1. **Allow Accessibility** — lets the app switch desktops, bring windows forward and catch the click while aiming.
2. **Turn off four-finger trackpad gestures** — System Settings › Trackpad › More Gestures: set them to three fingers or off.
3. **Turn on "Switch to Desktop N"** — System Settings › Keyboard › Keyboard Shortcuts › Mission Control (create your desktops first).
4. **Turn on "Move left / right a space"** — same list.
5. **Turn off "Automatically rearrange Spaces based on most recent use"** — System Settings › Desktop & Dock › Mission Control. Otherwise the order changes and an aim points elsewhere.

## Usage
- Put **four fingers** on the trackpad and **pull**: the arc appears. The aim points the **opposite** way, like a slingshot.
- **Let go** on a segment to go there. The capsule in the middle tells you where.
- A desktop with several windows: while aiming at it, **click** the trackpad (or the way you chose under *Open windows by*) to open its windows, then aim at one and let go.
- **Look without going**: with four fingers down and nothing aimed (in the centre), **click** to open every desktop's windows at once, each group next to its desktop. Click again to hide them, or aim at a desktop to bring its windows forward.
- **Cancel**: come back towards the centre and let go.

## Settings
Menu bar icon › **Settings…** (⌘,)

If the menu bar icon is hidden (behind the notch, or turned off in System Settings › Menu Bar), open Slingshot Control again from Spotlight or Applications: the settings window appears.
- **General** — Sensitivity, how windows open (click / pull past the rubber band / lift one finger), on/off, haptics
- **Appearance** — Size, glass, highlight colour, pull stretch
- **Setup** — the steps above and what the app checks by itself

## Known limitations
- **Not notarized**: the first open needs *Open Anyway* (see Install).
- **Private macOS APIs**: bringing a window or a full-screen app forward uses the window server's private calls (as other window switchers do). A macOS update can break this.
- Switching desktops uses the *Switch to Desktop N* shortcuts, so those must be on.
- One display works best: the arc appears on the screen under the pointer.
- The arc shows up to 10 spaces and 6 windows per desktop (more windows show as "+N").

## Privacy
The app keeps an anonymous usage log on your Mac only (`~/Library/Application Support/SlingshotControl/usage_log.csv`: times, counts and which kind of target — no app names, no window titles). Nothing is sent anywhere. Menu bar › *Show usage log* opens it; delete it any time.

## Build from source
Needs Xcode 26 or later and [XcodeGen](https://github.com/yonaskolb/XcodeGen) (`brew install xcodegen`).

```bash
./build.sh --open      # generate the Xcode project, build (Debug) and open
./build.sh --test      # run the logic tests
./build.sh --release   # universal Release build -> dist/SlingshotControl.zip
```

Signing uses the team in `project.yml` (`DEVELOPMENT_TEAM`); change it to your own Apple team (a free Personal Team works) before building.

## Background
Slingshot Control started as a team project for **CSE333 Introduction to Human-Computer Interaction at UNIST (2026)**. The arc and its two layers (spaces, then windows) follow *hierarchic marking menus* (Kurtenbach & Buxton, 1993). Its layout and timing were tuned in a lab study comparing it with swiping, Mission Control and a keyboard switcher. The study's prototype and analysis scripts are in [`lab/`](lab/) (participant data is not published).

## License
[MIT](LICENSE)
