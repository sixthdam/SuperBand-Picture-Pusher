# SuperBand Badge Studio

Badge Studio is a desktop app for **JieLi "SuperBand" e-badges** (BG02, BJ-1).
It **converts** images, GIFs, and videos (including their audio), lets you
**customize** how they appear on the round screen, displays a **live preview**,
and verifies that the result **fits** on the badge before uploading it.

Like the command-line tool it is built on, Badge Studio does not require the
manufacturer's app or any cloud service. Everything travels directly from your
computer to the badge over Bluetooth, and no third-party servers are contacted.

> This project is a fork of
> [SuperBand-Picture-Pusher](https://github.com/AppliedMalice/SuperBand-Picture-Pusher)
> by **AppliedMalice**, who reverse-engineered the badge protocol and wrote the
> original uploader. All credit for the protocol work goes to them.

## Download

**Windows:** Download
[`BadgeStudio.exe`](https://github.com/sixthdam/SuperBand-Picture-Pusher/releases/latest/download/BadgeStudio.exe)
from the [latest release](https://github.com/sixthdam/SuperBand-Picture-Pusher/releases/latest)
and double-click it. Python is not required. If Windows displays "Windows
protected your PC," click **More info**, then **Run anyway**.

To run Badge Studio from source on any platform, see *Opening Badge Studio*
below.

```bash
python gui.py          # On Windows: py gui.py
```

> **Before you begin:** The badge accepts only one Bluetooth connection at a
> time. Close the phone app or turn off the phone's Bluetooth first. If the
> phone's connection remains stuck, restart the badge to release it.

---

## Features

| Feature | Description |
|---|---|
| **Broad format support** | JPG, PNG, BMP, WEBP, animated GIF, AVI, MP4, MOV, M4V, MKV, WEBM, and 3GP |
| **Audio** | Videos retain their audio, which plays through the badge's speaker |
| **Trimming** | Keep only part of a video or GIF by entering start and end times in seconds |
| **Framing** | Fill the round screen or show the entire picture; drag to reposition and zoom from 10% to 300% |
| **Background color** | Fills the letterbox bars and shows through transparent GIFs and PNGs |
| **Quality** | Adjustable from 10% to 100%; lower values produce smaller files |
| **Preview** | A round, animated preview with audio (Windows only) that matches what the badge will display |
| **Size check** | Displays the file size, the badge's available space, and whether the file fits |
| **Safe upload** | A progress bar, a warning not to power off either device, and clear error messages |

---

## Supported Badges

- **Verified:** the **BG02** round badge (240×240) and the **BJ-1** round badge
  (360×360).
- **Likely compatible (untested):** other JieLi badges that use the
  **SuperBand** app. Badge Studio reads the screen size and storage space from
  the badge itself, so it adapts to other models automatically.

If you have a different SuperBand badge, click **Connect** and share the model
and screen size that Badge Studio reports.

---

## Installation

Badge Studio requires Python 3.9 or later and the packages listed in
`requirements.txt`:

```bash
pip install -r requirements.txt
```

`imageio-ffmpeg` is optional; it is needed only for MP4 files and audio (see
*Video and Audio*).

- **Windows:** Windows 10 version 1709 or later. On Windows, start the
  application with `py gui.py`.
- **macOS:** The first time you connect, grant **Bluetooth** permission to your
  terminal (System Settings → Privacy & Security → Bluetooth).
- **Linux:** Requires **BlueZ 5.55** or later with `bluetoothd` running
  (`systemctl status bluetooth`). Root access is not required. If the badge is
  not found, make sure the adapter is powered on (`bluetoothctl power on`).

---

## Opening Badge Studio

1. **Download the project.** On the repository's GitHub page, click
   **Code > Download ZIP** and extract the ZIP file, or clone the repository
   with `git clone`.
2. **Open a terminal in the project folder.** On Windows 11, open the folder in
   File Explorer, right-click an empty area, and choose **Open in Terminal**.
   On Windows 10, hold **Shift**, right-click, and choose **Open PowerShell
   window here**. On macOS or Linux, open a terminal and use `cd` to go to the
   folder.
3. **Install the requirements** (first time only):
   `py -m pip install -r requirements.txt` on Windows, or
   `python3 -m pip install -r requirements.txt` on macOS and Linux.
4. **Start the app:** `py gui.py` on Windows, or `python3 gui.py` on macOS and
   Linux.

The Badge Studio window opens. Continue with the *Step-by-Step Guide* below.

---

## The Round Screen

The badge's display is round, so **the four corners of the image are not
visible**. Keep important content near the center. The preview shows exactly
which area will be visible.

- **Fill the screen (crop edges)** scales the picture to cover the whole screen
  without distortion; the parts that extend beyond it are cropped.
- **Full picture (letterbox)** shows the entire picture, smaller, with bars in
  the background color.

---

## Step-by-Step Guide

### 1. Badge
Click **Connect**. The label displays *Searching...* and then a message such as
`Badge found: BJ-1 (360x360 screen), 708 KB available`.
Connecting before you choose a file is optional. Until you connect, the preview
assumes a 360×360 screen, and the file size is an estimate.

### 2. File
Click **Browse...** and select a file. While a video loads, a small
*Preparing video...* window appears.

**Trim** (videos and GIFs only): Select the checkbox and enter the **Start** and
**End** times in seconds (either a comma or a period may be used as the decimal
separator). Changes take effect automatically shortly after you stop typing.
The line below shows how much of the clip will be kept, for example,
`Keeping 3.0 s (30 frames)`.

### 3. Options
- **Fill the screen (crop edges)** or **Full picture (letterbox)**.
- **Background color:** Click the color swatch to choose a color.
- **Quality:** Enter a value or use the arrows. The default is 60.
- **Mute video** (videos with audio only): See *Video and Audio* below.

### 4. Preview
- **Drag** to reposition the picture. **Scroll**, or enter a value in the
  **Zoom** box, to zoom. 100% is the default size for the selected mode, and
  switching modes resets the zoom.
- **Reset position** recenters the picture and returns the zoom to 100%.
- **Play with sound** (Windows only) plays the trimmed clip and its audio in a
  loop, synchronized with the picture. Playback continues while you adjust the
  trim.
- Below the preview, the application shows `File: ...`,
  `Available on badge: ...`, and either **Fits!** or
  **Too big. Lower the quality.**

The preview is generated in the background, so the window remains responsive.

### 5. Upload
Click **Upload to badge**. Keep the badge and the computer close together, and
do not turn off either device until the progress bar reaches 100%. When the
upload is complete, the status line displays **Done! Check your badge.**

---

## Video and Audio

The badge plays MJPEG AVI files with PCM audio (16 kHz, mono), the same format
that the phone app produces. Badge Studio performs this conversion
automatically:

| | Frames per second | Default quality |
|---|---|---|
| **With audio** | 10 | 30 |
| **Muted or silent** | 15 | 60 |

Larger frames cause the badge's audio to stutter, so videos with audio use a
lower quality setting. Selecting **Mute video** raises the quality to 60 and
keeps more frames.

MP4 files, other video formats, and audio require **ffmpeg**. Either add
`ffmpeg` to your PATH or install it with the following command:

```bash
pip install imageio-ffmpeg
```

Images, GIFs, and silent AVI files do not require ffmpeg.

---

## Badge Storage

Each upload consumes storage space on the badge. Deleting videos from the badge
frees up that space again. Check the *Available on badge* line before uploading. If
a file does not fit, lower the quality, shorten the clip, or delete videos from
the badge.

---

## Troubleshooting

If an error occurs, a message in red below the progress bar describes the
problem in plain language, while the box below it retains the full technical
log.

| Message | Recommended action |
|---|---|
| The badge's battery is low | Charge the badge and try again. |
| The badge is connected to another device | Turn off the phone's Bluetooth, restart the badge, and try again. |
| The badge is out of space, or the file does not fit | Lower the quality, shorten the clip, or delete videos from the badge. |
| The badge stopped responding | Keep the badge nearby, restart it, and try again. |
| The transfer got out of sync | Restart the badge and try again. |
| Badge not found | Make sure the badge is on and nearby and that the phone app is closed. |
| The upload completes, but the image does not appear | Wait for a full rotation; your upload is one entry among the badge's stock images. If it still does not appear, restart the badge. |
| The connection drops during the upload | Move the badge closer to the computer and try again. |

---

## Command-Line Tool

The original command-line uploader (`localupload.py`) is still included and
works as before. Its usage, options, and the full protocol description are in
[CLI.md](CLI.md).

---

## Files

- `gui.py` — Badge Studio, the desktop app.
- `localupload.py` — the command-line uploader (see [CLI.md](CLI.md)).
- `mkvideo.py` — MJPEG AVI builder (no ffmpeg).
- `jlbadge/baji27.py` — protocol message builders and decoder.
- `requirements.txt`, `LICENSE` (Apache 2.0).

---

## Credits and License

- **Original project:**
  [SuperBand-Picture-Pusher](https://github.com/AppliedMalice/SuperBand-Picture-Pusher)
  by **AppliedMalice**. The protocol was recovered from the SuperBand app's own
  debug logs. The JieLi BLE authentication (not used by this tool) was
  previously documented by Quarkslab in "A modern tale of blinkenlights."
- **Badge Studio, BJ-1 support, and video/audio conversion:**
  [sixthdam](https://github.com/sixthdam).
- Distributed under the Apache 2.0 license, the same as the original project.
  See [LICENSE](LICENSE).

This is interoperability tooling for a device you own. Custom firmware is out of
scope (the vendor's OTA updates are ECC-256 signed).
