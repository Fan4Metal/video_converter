# Video Converter

**English** | [Русский](README.md)

![Screenshot](images/screenshot.png)

## Overview

A simple Windows app for fast re-encoding of video files to MP4 using NVIDIA hardware acceleration (NVENC). Built on top of [FFmpeg](https://ffmpeg.org/).

The app is designed for batch work: a file list, shared encoding settings in the control panel and, when needed, per-row overrides. Everything required (`ffmpeg.exe`, `ffprobe.exe`, `mpv.exe`) ships with the app — nothing else has to be installed.

## Features

- **Batch conversion** of a file queue with both overall and per-row progress. Files can be added while a conversion is running — they are appended to the queue; any queued file can be skipped.
- **"Convert" item in the Explorer context menu** for video files (all input formats except TS): the selected files (several at once, too) are sent to the already open app window. The item is registered by an option in the installer.
- **NVENC hardware encoding** (`h264_nvenc`, preset `p4`, profile `high`, `spatial-aq`). If NVENC is unavailable, the app falls back to the `libx264` software encoder — slower, same output format.
- **NVDEC hardware decoding** (`-hwaccel cuda`) when the video is re-encoded: HEVC 10-bit 4K converts 2–2.5× faster. Codecs NVDEC can't handle are decoded in software; if ffmpeg fails with hardware decoding, the file is re-encoded once more with software decoding.
- **Two rate-control modes:** constant quality (QP/CRF, range 14–30) and constant bitrate (CBR).
- **Output size prediction** before the conversion starts — the "Expected size" column.
- **GPU HDR → SDR tone mapping** (Vulkan/libplacebo, BT.2390, scene brightness adaptation, gamut mapping and dithering) with Auto / On / Off. Falls back to `zscale` + Hable when GPU processing is unavailable; HLG is also handled automatically.
- **SDR without RAM transfers**: eligible 8-bit video without resizing goes straight from NVDEC to NVENC with the existing quality settings.
- **Downscale** to Full HD, HD or SD, aspect ratio preserved (portrait videos are handled).
- **Audio track selection** per file; re-encoded to AAC with a bitrate derived from the channel count (mono 128k, stereo 192k, 5.1 384k, 7.1 512k).
- **Subtitle muxing** into MP4 (`mov_text`), preserving track language and title.
- **"Don't convert" modes** for video and audio separately (stream copy, `-c:v copy` / `-c:a copy`).
- **Tag copying** from the source MP4 to the result (via `mutagen`).
- **Preview** of the source or converted file in the bundled mpv, using the selected audio track.
- **Drag & drop**, rubber-band row selection, sortable columns, context menu, FFmpeg log with a Debug mode.
- **HiDPI support**, sound notification when the queue finishes.

Input formats: MKV, MP4, M4V, MOV, AVI, WMV, FLV, WEBM, TS, M2TS, MTS, MPG, MPEG, VOB, 3GP, OGV, MXF. Output format: MP4 (H.264 + AAC).

## Installation

Download `Video_Converter <version> Setup.exe` from [Releases](https://github.com/Fan4Metal/video_converter/releases) and run it. The app installs into the user profile (`%APPDATA%\video_converter`) and does not require administrator rights.

The setup wizard offers the option "Add the 'Convert' item to the context menu of video files". When selected, files of all input formats except TS (which is also the TypeScript source extension) get the corresponding Explorer context menu item; the entries are written to `HKEY_CURRENT_USER` and removed on uninstall.

Requirements: Windows 10/11 x64. For hardware acceleration — an NVIDIA GPU with NVENC support and a current driver; without one the app runs on the CPU.

## Usage

1. Add files with **"Добавить файлы..."** (Add files), drop them onto the window, or use the **"Convert"** item in the Explorer context menu. Files can also be added while a conversion is running — they are appended to the queue.
2. Optionally pick a destination folder (**"Выбрать папку..."**). With no folder set, output files are written next to the sources. The path is remembered between runs.
3. The **`_conv`** toggle controls whether a suffix is appended to the output file name. If a file with that name already exists, a number is added.
4. Choose the rate-control mode and quality, tick the options you need.
5. Press **"▶ Начать конвертацию"** (Start). While running, the button turns into **"⏹ Отмена"** (Cancel).

> The user interface is in Russian only.

### Encoding settings

| Setting | Description |
| --- | --- |
| 🎯 Постоянное качество (QP) | The slider sets QP for NVENC (or CRF for libx264). Lower value — better quality, larger file. Sensible range: 18–28. |
| 📦 Постоянный битрейт (CBR) | The slider sets the video bitrate in Mbit/s. Use it when the output size has to be predictable. |
| Разрешение | "Не менять" (keep) or "До Full HD (1080p)", "До HD (720p)", "До SD (576p)": a frame larger than the 1920×1080, 1280×720 or 1024×576 box is scaled down, aspect ratio preserved. For portrait video the box is rotated (1080p means 1080×1920). Smaller frames are never upscaled. |
| HDR→SDR | "Авто" — tone mapping is enabled when ffprobe detects HDR (PQ/HLG); "Вкл"/"Выкл" force it on or off. |
| не конв. видео | The video stream is copied without re-encoding. |
| не конв. аудио | The audio stream is copied without re-encoding. |
| копировать теги | Copies tags from the source MP4 to the result. A global setting. |
| сохранить субтитры | Shows the subtitle column and muxes the checked text tracks into the MP4. |
| несколько аудио дорожек | Replaces the "Аудио дорожка" (Audio track) column with an "Аудио дорожки" (Audio tracks) check list. The checked tracks are muxed into the MP4 keeping language and title; the first of them becomes the main one (flagged as default). With nothing checked, the file is converted without audio. |
| Debug | Prints raw FFmpeg output to the log. |

### Global and per-row settings

By default the control panel settings apply to every file — such rows are marked **⚙️Глобальные** in the "Параметры" (Settings) column.

Select one or more rows and change a setting, and it is stored for those rows only (the row gets highlighted and "Параметры" shows something like `QP=22, ≤1080p, TM=auto`). From the context menu these settings can be **applied to all other files** or **reset back to global**.

### List columns

`File` · `Resolution` · `Bitrate` · `Size` · `Expected size` · `Duration` · `Audio track` · `Subtitles` · `Settings` · `Status` · `Progress`

Click a header to sort, click again to reverse the direction. When a frame is going to be downscaled, the "Resolution" column shows the chosen limit next to the source size (`3840×2160 → 1080p`), and the hover tooltip gives the exact output size. The subtitle column only appears when "сохранить субтитры" is enabled, and "несколько аудио дорожек" swaps the "Audio track" column for an "Audio tracks" check list.

**Expected size** is computed up front: `≈` marks an exact calculation (CBR or stream copy), `~` a rough estimate for QP mode (a blend of a bits-per-pixel model and the source bitrate, calibrated against real NVENC encodes). During encoding the estimate is refined from live FFmpeg data, and when the job finishes the column shows the actual file size. The context menu items "Estimate size with a test encode" (for the selected files or for all of them) encode six 10-second fragments with the same parameters as the conversion and replace the rough estimate with a measurement (`≈`); a later QP change rescales the measurement.

### Working with the list

- **Double click** — preview the file in mpv with the selected audio track.
- **Mouse drag** — rubber-band selection of rows; with Ctrl held the band adds rows to the current selection.
- **Delete** — remove the selected rows.
- **Right click** — context menu: play the source or the converted file, apply settings to other files, estimate size with a test encode, skip a file during conversion (or return it to the queue), reset conversion settings, open the source or output folder, remove from the list, clear the list.
- **Skipping during conversion:** for the file being encoded, encoding is aborted, the partial output is deleted and the queue moves on to the next file; a waiting file is marked and skipped when the queue reaches it. The queue itself keeps running.

## Building from source

The project uses [uv](https://docs.astral.sh/uv/) and requires Python 3.14+.

```bash
git clone https://github.com/Fan4Metal/video_converter
cd video_converter
uv sync            # app dependencies + the dev group (PyInstaller)
uv run main.py     # run from source
```

### External binaries

`ffmpeg.exe`, `ffprobe.exe` and `mpv.exe` are **not part of the repository** — download them separately and place them next to `main.py`:

- [FFmpeg Full for Windows from gyan.dev](https://www.gyan.dev/ffmpeg/builds/) — `ffmpeg.exe` and `ffprobe.exe` from `bin`; tested with 9.1 Full (Vulkan, libplacebo and CUDA). Essentials lacks GPU tone mapping and uses the CPU fallback;
- [mpv for Windows](https://mpv.io/installation/) — `mpv.exe`.

Without them the app won't start from source and `tools/make_release.py` won't produce an installer: PyInstaller pulls these files into the build via `--add-data`, and from there they end up in the Inno Setup installer. `LICENSE`, `sound.wav` and the icons are bundled the same way.

The licenses of every bundled component are listed in the [LICENSE](LICENSE) file, which is shown by the installer and in the About dialog.

### Building a release

On top of the project dependencies you need [Inno Setup 6](https://jrsoftware.org/isdl.php) installed — it builds the installer. The script looks for the `ISCC.exe` compiler in the standard locations (`C:\Program Files (x86)\Inno Setup 6` and `C:\Program Files\Inno Setup 6`) and falls back to calling it through `PATH`.

```bash
uv run tools/make_release.py
```

The script reads the version from `__VERSION__` in `vc/__init__.py`, builds `dist\VC` in `--onedir` mode with PyInstaller, copies the wxPython Russian locale, generates the context-menu extension list from `vc/formats.py` and invokes `ISCC.exe`, passing it the version and that list. The resulting installer lands in `dist`. `tools/setup.iss` cannot be compiled directly without the script: without these values the compiler stops with an error.

Tests in `tools/test_*.py` run before building. Run them separately with `uv run python -m unittest discover -s tools -p "test_*.py"`. To build after checks have already passed and install silently: `uv run tools/make_release.py --no-tests --install`.

The version lives only in `__VERSION__` (`vc/__init__.py`): `pyproject.toml` reads it from there (`dynamic = ["version"]`) and `uv.lock` does not store it. To release a new version, change it there.

With `--install` (`uv run tools/make_release.py --install`) the installer is then run silently over the installed copy, keeping the previous folder and context menu choice. The app (and its ffmpeg/mpv) running from the install folder is closed first.

If you don't need the build tools, install without them:

```bash
uv sync --no-dev
```

### Project layout

- `main.py` — entry point: single-instance check and window start-up.
- `vc/` — the application package: `frame.py` (main window), window mixins `conversion.py`, `probe.py`, `sorting.py`, `marquee.py`, `context_menu.py`, plus wx-free modules — `media_probe.py` (ffprobe), `estimate.py` (size estimation), `single_instance.py`, `settings.py`, `file_row.py` (a list row: file data, its widgets and queue state), `formats.py` (supported extensions; `make_release.py` also uses it to register the context menu in the installer), `utils.py`.
- `tools/` — `make_release.py` (release build), `setup.iss` (Inno Setup), `calibrate_estimate.py` (size-estimate calibration).

## Technical details

- HDR → SDR: NVDEC → Vulkan/libplacebo → NVENC, transferring CUDA ↔ Vulkan frames inside the GPU. Portrait phone videos are rotated there too (`transpose_vulkan`), and the rotation tag is reset. On failure, retries with software decoding and the same GPU tone mapping, then the CPU fallback. GPU tone mapping is checked with a short real encode on first use.
- SDR 8-bit 4:2:0 without resizing or rotation: NVDEC → NVENC, without pixel conversion or RAM transfers. Full-range video, other formats, rotation and resizing retain the existing CPU filters; NVDEC failures fall back to software decoding.
- Video: `h264_nvenc` (VBR with `-cq` for QP, or `-b:v`/`-maxrate`/`-bufsize` for CBR), falling back to `libx264` (`-crf` / CBR, preset `medium`).
- Output is 8-bit H.264 4:2:0. GPU tone mapping produces BT.709 limited-range using BT.2390, dynamic peak detection, perceptual gamut mapping and blue-noise dithering. Libplacebo applies Dolby Vision RPU; the profile is read from ffprobe side data. Profile 5 requires working libplacebo because a regular HDR10 fallback would produce incorrect colors.
- CPU tone mapping: `zscale=t=linear:npl=30:p=bt709 → tonemap=hable:desat=0 → zscale=t=bt709:m=bt709:r=pc → yuv420p`. Combining zscale passes preserves the previous pixels and avoids a separate pass. HDR brightness and dynamic metadata are stripped after HDR → SDR conversion.
- Downscaling: Lanczos inside libplacebo for GPU tone mapping; the existing `scale` Lanczos for SDR and the CPU fallback. Aspect ratio, even dimensions and orientation after phone rotation are preserved. Size-probe encodes use the same processing chains and retry order.
- Audio: `aac` with the source track's channel count and the bitrate from the table above.
- Container metadata (`-map_metadata -1`) and embedded EIA-608/CEA-608 closed captions (`-bsf:v filter_units=remove_types=6`) are stripped from the output.
- File information is collected with a single `ffprobe` call when a file is added, then cached.
- The destination folder path is stored in the registry under `HKEY_CURRENT_USER\SOFTWARE\video_converter`.
- The app runs as a single instance: a second launch (including one from the Explorer context menu) hands its paths to the already open window over a local socket and exits. Explorer starts a separate process for every selected file, which is how all of them end up in one window.
- The context menu item is registered by the installer under `HKEY_CURRENT_USER\Software\Classes\SystemFileAssociations\<.ext>\shell\VideoConverter` with `MultiSelectModel=Player`, which lifts Explorer's 15-item selection limit.

## License

[MIT](LICENSE)

FFmpeg Full from gyan.dev (GPL 3) and mpv (GPL 2) ship with the released build but are not part of the repository, and are distributed under their own licenses. Their notices, together with the attribution for the notification sound, are in the [LICENSE](LICENSE) file.
