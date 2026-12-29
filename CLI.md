# Command-Line Tool and Protocol Reference

> This is the original SuperBand-Picture-Pusher documentation by
> [AppliedMalice](https://github.com/AppliedMalice/SuperBand-Picture-Pusher),
> covering the command-line uploader (`localupload.py`), `mkvideo.py`, and the
> badge protocol. For the desktop app, see the main [README](README.md).

Upload images and videos to a **JieLi "SuperBand" e-badge** from Python, with
**no manufacturer app and no cloud server** (`hiapi.jusonsmart.com` is never
contacted). The protocol was reverse-engineered from the "SuperBand" Android
app's own debug logs, so every packet is byte-for-byte what the app sends.

Verified live on real **BG02** and **BJ-1** badges: custom images display and custom MJPEG
videos animate on-screen.

---

## Device & supported models

This is a **white-label** product, so it's sold under many names. Identify it by
what the hardware and app actually report:

| Attribute | Value |
|---|---|
| **Model string** (reported by the device itself) | **`BG02`** or **`BJ-1`** — from the "get model" command (funcType 26/sub 12 → `0442473032` = "BG02", `04424a2d31` = "BJ-1") |
| **Form factor** | round **240×240** (BG02) or **360×360** (BJ-1) color LCD "electronic badge" / digital photo name badge |
| **SoC** | **JieLi (Zhuhai Jieli Technology) AC697N** BLE |
| **Android app** | "SuperBand" — package `com.legend.smartwatch.electronicbadge.android` |
| **iOS app** | "Super Band" (App Store id `1514892138`), dev *Shenzhen Well Fitness Management Technology Co., Ltd.* |
| **Cloud backend** | `hiapi.jusonsmart.com` (**Juson Smart**, Shenzhen) |

There is no distinctive retail brand; these are generic ODM badges resold on
AliExpress/Amazon/etc. as "smart / digital photo name badge." The concrete
vendor-side names are **Shenzhen Well Fitness Management Technology** (app) and
**Juson Smart** (backend); the hardware is a JieLi AC697N reference design.

### What's supported

- **Verified:** the **BG02** round badge (240×240).
- **Verified:** the **BJ-1** round badge (**360×360**, model string `04424a2d31` = "BJ-1", dial id `5538`). Images and MJPEG video upload with the same protocol; the tool reads the 360×360 size from the device.
- **Likely (untested):** other JieLi badges driven by the **SuperBand** app that
  speak the same **0x27 "theme-OTA"** protocol (funcType 31). The tool is built
  to adapt rather than assume BG02:
  - it reads the **dial id from the device** (doesn't hardcode `5538`),
  - it reads the **display size from the device** and encodes images to that
    (so a non-240×240 panel auto-adjusts),
  - it confirms the target by the **MAC it reads over the air**.
  If you have a different SuperBand badge, `localupload.py info` is a safe
  read-only probe — please report the model string / display size it prints.
- **Not supported:** the *newer* "baji" `0x25` protocol (clean
  `com.baji.protocol`) — this firmware ignores it; and anything not using the
  SuperBand/JieLi stack.

---

## 1. The display: round, 240×240 (BG02) or 360×360 (BJ-1)

The badge is a **round** color panel with a **240×240** framebuffer (**360×360** on the BJ-1). The
visible area is the circle inscribed in that square — **the four corners are
not shown**. Keep anything important near the center.

Because of that, by default the tool **auto-crops** every photo:

- `--fit crop` *(default)* — aspect-preserving **center-crop to a square**,
  then scale to 240×240. Nothing is distorted; overflow at the long edges is
  trimmed. A circle in your photo stays a circle.
- `--fit pad` — scale the whole image to fit, adding black letterbox bars (you
  see the entire photo, smaller).
- `--fit stretch` — distort to 240×240 (not recommended; circles become ovals).
- `--circle` — additionally paint the (invisible) corners solid black for a
  clean round look. Optional and cosmetic.

`--raw` skips all of this and sends your file bytes unchanged (you are then
responsible for it being a 240×240 baseline JPEG).

### Sizes & formats at a glance

| | Format produced/expected | Dimensions | Notes |
|---|---|---|---|
| **Image** | baseline **JPEG** (JFIF) | **240 × 240** | auto-cropped from any source (jpg/png/bmp/gif/webp) |
| **Video** | **Motion-JPEG AVI** (`mjpg`) | **240 × 240** | ~3 fps, 24-bit; `mkvideo.py` builds one, or bring your own |
| **Batch** | one MJPEG AVI slideshow | **240 × 240** | cycles a folder of images (see §5) |

Keep uploads modest — a 240×240 JPEG is ~6–20 KB; videos are a few hundred KB.
The transfer is chunked at 5000 bytes and ACK-paced, so larger files just take
proportionally longer.

---

## 2. Install

Requires Python 3.9+ and two packages: **bleak** (BLE) and **pillow** (images).

### macOS
```bash
python3 -m venv venv
venv/bin/pip install bleak pillow
```
Grant your terminal **Bluetooth** permission the first time
(System Settings → Privacy & Security → Bluetooth).

### Linux
```bash
python3 -m venv venv
venv/bin/pip install bleak pillow
```
Needs **BlueZ ≥ 5.55** with `bluetoothd` running (`systemctl status bluetooth`).
No root required — bleak talks to BlueZ over D-Bus. If scanning finds nothing,
make sure the adapter is up (`bluetoothctl power on`).

### Windows
`pip install bleak pillow` works too (bleak uses WinRT; Windows 10 1709+).

Optional: To let Badge Studio (`gui.py`) read MP4 files and audio, run
`pip install imageio-ffmpeg` or add `ffmpeg` to your PATH.

No root, no Android phone, and no BLE sniffer are needed to **run** the tool —
a phone was only used once to capture the protocol during development.

---

## 3. One rule: exclusive BLE connection

**The badge accepts only ONE Bluetooth connection at a time.** Before running,
close the phone app / turn the phone's Bluetooth **off**. If a stale phone link
is stuck, **power-cycle the badge** to drop it.

Symptom of a second connection: `START` is refused forever with
`device error responseCode=4`.

---

## 4. Usage

```bash
# from the repo directory, with the venv active (or use venv/bin/python)
PY=venv/bin/python

$PY localupload.py info                       # connect, print dial id + size
$PY localupload.py image  photo.jpg           # auto-crop to 240x240 + upload
$PY localupload.py image  photo.jpg --circle  # + black round corners
$PY localupload.py image  wide.png --fit pad  # letterbox instead of crop
$PY localupload.py video  clip.avi            # upload a 240x240 mjpeg AVI
$PY localupload.py video  anim.gif            # convert a GIF to mjpeg AVI at the display size + upload
$PY localupload.py batch  ./my_photos         # slideshow of a folder (as video)
$PY localupload.py replay file.jpg image      # send bytes verbatim (no encode)
```

### All options
```
--fit MODE    crop (default) | pad | stretch     (see §1)
--circle      black out the invisible round corners
--quality Q   JPEG quality for image/batch encode (default 85)
--secs N      batch: seconds each image is shown  (default 3.0)
--fps N       batch: slideshow frame rate         (default 3)
--raw         image mode: send file unchanged (must already be 240x240 JPEG)
--mac M       target a specific badge by MAC (XX:XX:..); also via $BADGE_MAC.
              If unset, the strongest SuperBand badge in range is used.
--name N      badge advert name to scan for (default: BG02 or BJ-1)
--mtu N       ATT write chunk size (default 180; auto-clamped to negotiated MTU)
--wr          use write-with-response
-v            verbose (prints every decoded BLE reply)
```

First connect takes ~6 s (BLE scan); the badge's address handle is then cached
in `.badge_cache.json` for faster reconnects. The tool always re-confirms it is
the right badge by reading its MAC over the air before writing anything.

### Badge Studio (`gui.py`)

For the desktop app, which converts videos with audio, trims, frames, and
previews before uploading, see the main [README](README.md).

---

## 5. Rotating gallery → `batch`

The badge has a **single** custom slot (dial id `5538`, reported by the
device). Uploading a new image *replaces* it — you can't store several stills
independently. To show a **rotating gallery of your own images**, `batch`
encodes each image as a frame of one MJPEG video (each held for `--secs`
seconds) and uploads that; the badge then cycles through them all.

```bash
$PY localupload.py batch ./vacation --secs 4 --fps 3 --quality 85 --circle
```

---

## 6. `mkvideo.py` — standalone MJPEG AVI builder

Builds a badge-compatible 240×240 Motion-JPEG AVI **without ffmpeg** (PIL JPEG
frames muxed into RIFF/AVI). Handy for test clips or your own animations.

```bash
$PY mkvideo.py out.avi --fps 3 --frames 15   # demo clip (moving ball + text)
$PY localupload.py video out.avi
```
Programmatic use:
```python
import mkvideo
frames = [open(f"f{i}.jpg","rb").read() for i in range(n)]  # 240x240 JPEGs
open("out.avi","wb").write(mkvideo.build_avi(frames, fps=3))
```
> The codec fourcc must be lowercase `mjpg` to match what the badge expects —
> `mkvideo.py` already does this. A hand-made AVI from elsewhere should be
> 240×240 MJPEG; if in doubt, rebuild it with `mkvideo.py`.

---

## 7. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `could not find/confirm badge` | Badge asleep or out of range. Wake it; it must advertise as `BG02` or `BJ-1` (or pass `--name <advert name>` for another model). |
| `file does not fit` / odd `unexpected responseCode` after START | The badge is out of storage. `info` prints the free space it reports (funcType 32/sub 4). Use a smaller file. |
| `device error responseCode=4` after START | A second BLE connection (usually the phone). Phone Bluetooth off; power-cycle the badge to drop a stuck link. |
| Upload says SUCCESS but nothing shows | Watch a full rotation — the custom slot is one entry among stock images. Power-cycle if still not visible. |
| Photo looks squished / oval | You used `--fit stretch`; use the default `--fit crop` or `--fit pad`. |
| Content cut off at edges | Round display crops corners — recompose toward center, or use `--fit pad`. |
| Write errors mid-transfer | Lower `--mtu` (e.g. `--mtu 20`), move closer, retry. |

---

## 8. How it works (protocol summary)

All traffic is on GATT service `7e400001`, **write** char `7e400002`, **notify**
`7e400003`. **No authentication** on this channel. Frame:

```
CD | (5+payloadLen):2BE | funcType | 0x01 | subCmd | payloadLen:2BE | payload
```
(responses use marker `DC`.)

Upload = JieLi "theme OTA" (funcType 31), ACK-paced:

1. **Query dial id** — funcType 32 / sub 3 → device returns `watchId = 5538`.
2. **Build blob** = `4-byte BE length header` + file bytes (JPEG or MJPEG AVI).
3. **START** — funcType 31 / sub 2, 17-byte payload: `dialId(4) + fileType(1:
   image=2/video=1) + flags(1=0x08) + RGB(3=0) + size(4) + bgStyle(1) +
   timeStyle(1) + mixConfig(1=0) + bgColorStyle(1)`. Device → **1000 = ready**.
4. **DATA** — funcType 31 / sub 1: `index(2, from 1) + chunk(≤5000) +
   sum4(index+chunk)`. Device acks each with **1000+N**; host acks every device
   status with `dc00052001000c01`.
5. **COMPLETE** — funcType 31 / sub 3, payload = `sum4(whole blob)` → **2 = success**.

Builders live in `jlbadge/baji27.py`, verified byte-exact against the app logs.
`find_device()` matches the badge by MAC via funcType 26 / sub 10.

---

## 9. Cross-platform notes

- **Address cache self-heals.** macOS reports a CoreBluetooth UUID as the
  device address; Linux/Windows report the real MAC. A cache written on one OS
  is ignored on another (the badge is always re-confirmed by its MAC over the
  air), then rewritten. Delete `.badge_cache.json` for a clean first run on a
  new machine.
- **MTU** is auto-clamped to the negotiated ATT MTU after connect, so the write
  chunk size is correct on BlueZ (which may negotiate smaller than macOS).
- **Fonts:** `mkvideo.py` demo text falls back to PIL's built-in font if the
  macOS font paths are absent; the uploader itself uses no fonts.

---

## 10. Files

- `localupload.py` — the uploader (CLI): `info|image|video|batch|replay`.
- `gui.py` — Badge Studio, the desktop application (see [README](README.md)).
- `mkvideo.py` — MJPEG AVI builder (no ffmpeg).
- `jlbadge/baji27.py` — verified `0x27` theme-OTA builders + notification decoder.
- `requirements.txt`, `LICENSE` (Apache 2.0).
- `.badge_cache.json` *(created at runtime, git-ignored)* — cached
  `MAC → BLE handle` for fast reconnect.

### Scope & ethics
Image/video upload is complete and verified. This is **security research /
interoperability tooling** for a device you own; it talks to your own badge
over BLE and contacts no third-party servers. Custom firmware is out of scope
(the vendor OTA is ECC-256 signed).

## Credits
Protocol recovered from the SuperBand app's own debug logs. The JieLi BLE auth
(not used by this tool) was previously documented by Quarkslab,
"A modern tale of blinkenlights."
