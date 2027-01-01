# VidF

VidF is an interactive video converter written in Python, built in the spirit of AnyF
(its image-conversion sibling) and AuxF (its audio-conversion sibling). It asks for a
video file, shows what it found, lets you pick an output format from a numbered menu,
converts the whole video with its audio and saves the result next to the source file
(for example, `Downloads/holiday.mp4` → `Downloads/holiday_converted.mp4`). Videos can
also be converted to audio-only formats such as MP3 (`.mp4` → `.mp3`).

The whole program is one file: [`VidF.py`](VidF.py).

## Requirements

- Python 3.12 or newer (developed and tested on 3.12.3)
- One library: **PyAV** — its package name for `pip` is `av` (tested with version
  19.2.0). It bundles FFmpeg's video and audio codecs, so no system FFmpeg installation
  is needed.
- Written to be cross-platform (Linux, macOS and Windows); only Linux has been tested
  so far. PyAV provides pip wheels for Windows and macOS.
- Licensing note: PyAV is BSD-3-Clause; its wheels bundle FFmpeg libraries
  (LGPL/GPL depending on the build — the tested wheel includes libx264 and libx265).

## Installation

```bash
pip install av==19.2.0
```

The included `requirements.txt` pins the tested library version (`av==19.2.0`) under the
commented header `# List of libraries you need:` (matching AnyF's list style), so this
also works:

```bash
pip install -r requirements.txt
```

## Usage

```bash
python VidF.py
```

Example session:

```
Welcome to VidF
Enter the path of the video file you want to convert: /home/you/Downloads/holiday.mp4
Valid file.
Detected format: MP4/MOV
Video codec: H.264
Resolution: 1920x1080
Frame rate: 30 fps
Duration: 1:34
File size: 28.4 MB
Bit rate: 2516 kbps
Audio codec: AAC
Audio channels: 2
Audio sample rate: 48000 Hz
Which format do you want to convert the video to?
1. MP4 (H.264/AAC)
2. MKV (H.264/AAC)
3. WebM (VP9/Opus)
4. MOV (H.264/AAC)
5. AVI (MPEG-4/MP3)
6. FLV (H.264/AAC)
7. MPEG-TS (H.264/AAC)
8. WMV (WMV2/WMA)
9. GIF (animated, no audio)
10. MP3 (audio only)
11. WAV (audio only)
12. FLAC (audio only)
13. M4A (AAC, audio only)
14. OGG (Vorbis, audio only)
15. OPUS (audio only)
Enter the number of the format you want to convert to: 10
Selected format: MP3 (audio only)
Conversion successful. You can find the file here: /home/you/Downloads/holiday_converted.mp3
```

- If the video has no audio track, the summary ends with `Audio: none`.
- The output is always saved next to the input file as `<name>_converted.<ext>`; the source
  file is never modified.
- If the output file already exists, VidF asks `Overwrite it? (y/n): ` before replacing it.
- Paths with spaces or unicode work, `~` is expanded, and surrounding quotes from a pasted
  path are accepted.

## Supported output formats

| # | Format | Extension | Video codec | Audio codec | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | MP4 (H.264/AAC) | `.mp4` | `libx264` (CRF 23, preset medium) | `aac` 192 kbps | yuv420p; even dimensions required |
| 2 | MKV (H.264/AAC) | `.mkv` | `libx264` (CRF 23, preset medium) | `aac` 192 kbps | yuv420p; even dimensions required |
| 3 | WebM (VP9/Opus) | `.webm` | `libvpx-vp9` (CRF 32, `b=0`, good, cpu-used 4) | `libopus` 128 kbps | yuv420p; even dimensions required; VP9 is slower to encode than H.264 |
| 4 | MOV (H.264/AAC) | `.mov` | `libx264` (CRF 23, preset medium) | `aac` 192 kbps | yuv420p; even dimensions required |
| 5 | AVI (MPEG-4/MP3) | `.avi` | `mpeg4` 2 Mbps | `libmp3lame` 128 kbps | yuv420p; even dimensions required; MP3 bit reservoir disabled |
| 6 | FLV (H.264/AAC) | `.flv` | `libx264` (CRF 23, preset medium) | `aac` 192 kbps | yuv420p; even dimensions required |
| 7 | MPEG-TS (H.264/AAC) | `.ts` | `libx264` (CRF 23, preset medium) | `aac` 192 kbps | yuv420p; even dimensions required |
| 8 | WMV (WMV2/WMA) | `.wmv` | `wmv2` 2 Mbps | `wmav2` 192 kbps | yuv420p; even dimensions required; audio resampled when the source rate is not supported (48 kHz used first) |
| 9 | GIF (animated, no audio) | `.gif` | `gif` | none | rgb8; frame delay stored in 1/100 s; audio is dropped |
| 10 | MP3 (audio only) | `.mp3` | none | `libmp3lame` 128 kbps CBR | bit reservoir disabled (see limitations) |
| 11 | WAV (audio only) | `.wav` | none | `pcm_s16le` | 16-bit PCM |
| 12 | FLAC (audio only) | `.flac` | none | `flac` | Lossless |
| 13 | M4A (AAC, audio only) | `.m4a` | none | `aac` 192 kbps | Audio-only MP4 container |
| 14 | OGG (Vorbis, audio only) | `.ogg` | none | `vorbis` | FFmpeg's built-in encoder (experimental, stereo only — mono sources are upmixed to stereo) |
| 15 | OPUS (audio only) | `.opus` | none | `libopus` 128 kbps | Resamples to 48 kHz when the source rate is not one Opus supports |

**Input formats:** VidF accepts anything PyAV can decode that has a video stream — MP4,
MKV, WebM, MOV, AVI, FLV, MPEG-TS, WMV/ASF, GIF, MPEG and more. The format is detected
from the file's content, not its extension. Tested inputs in this release: H.264, FFV1,
WMV2 and GIF. Other codecs (H.265/HEVC, VP8/VP9, AV1, MPEG-4, MJPEG, ProRes, ...) should
work through PyAV but were not part of the test pass.

- VidF converts the **first video stream** and the **first audio stream**; extra audio
  streams, subtitle streams, data streams, attachments and chapters are dropped, and
  source metadata (title, artist, tags) is not copied.
- If the source has no audio track, video formats still convert (video only) and GIF is
  unaffected. Video-only formats never add a silent audio track. Audio-only formats report
  `Conversion failed.` + `No audio stream found in this file.`
- Files with no video stream (e.g. an MP3) are rejected while probing:
  `Could not identify video.` + `No video stream found in this file.`
  Cover art stored in an audio file (an attached picture) is not treated as a video
  stream, so an audio file with album art is still rejected the same way (tested with
  an MP3).
- Mono audio stays mono for all formats except OGG Vorbis; stereo and multichannel
  sources (e.g. 5.1) are written as stereo.
- Phone videos with a rotation flag (90°, 180°, 270°) are physically rotated during
  conversion and saved upright without rotation metadata; the resolution shown in the
  probe is the stored resolution before rotation.
- Sources with odd width/height are reduced by one pixel (right/bottom) for formats that
  need even dimensions; GIF keeps the original size.
- 10-bit/HDR and other pixel formats are converted to 8-bit yuv420p; HDR metadata is not
  kept.
- Frame timestamps are preserved, so variable-frame-rate sources keep their irregular
  timing and audio stays in sync. Output video is muxed at the source's average frame rate.

## Error handling and timeouts

Every handled problem prints a clear message and exits with code `1`:

| Situation | What you see |
| --- | --- |
| PyAV is not installed or cannot be loaded | `VidF needs the PyAV library, but it is not installed.` + `Install it with: pip install av` |
| File does not exist or is not a file | `Invalid file.` |
| File cannot be opened or is not a video | `Could not identify video.` + reason (e.g. `Could not open video file: Invalid data found when processing input` or `No video stream found in this file.`) |
| Video file has no decodable video | `Could not identify video.` + `The video file contains no video.` (or `Conversion failed.` + that message if found later) |
| Audio-only format chosen for a file with no audio | `Conversion failed.` + `No audio stream found in this file.` |
| Audio track has no decodable audio | `Conversion failed.` + `The audio track contains no audio.` |
| Bad menu choice | `You made a typo, try again.` |
| Output exists and you do not answer `y` | `Conversion cancelled.` |
| Output folder cannot be created | `Could not create the output folder.` + reason |
| `<name>_converted.<ext>` already exists as a folder | `Conversion failed.` + `The output path is a folder.` (the folder is left untouched) |
| Conversion fails | `Conversion failed.` + reason |
| Output is missing a stream or a frame can't be decoded | `Conversion failed.` + `The output file has no video stream.` / `The output file has no audio stream.` / `The video is too short to convert to this format.` / `The audio is too short to convert to this format.` |
| Conversion takes too long | `Conversion failed.` + `Conversion took longer than 7200 seconds.` |
| Reading the file takes too long | `Could not identify video.` + `Reading the video took longer than 60 seconds.` |
| Ctrl+C, closed input, SIGTERM or SIGHUP | `Cancelled.` |

- Timeouts: `PROBE_TIMEOUT = 60` seconds for reading the file's details and
  `CONVERSION_TIMEOUT = 7200` seconds (2 hours, raised from AuxF's 300 s because video
  encoding — especially VP9 — can take a long time) for one conversion. Both are
  constants at the top of `VidF.py` if you need different limits. The conversion loop
  also checks the deadline between packets.
- Conversions are written to a unique temporary `.part` file next to the output and only
  moved into place when they succeed, so two runs converting the same video at once do not
  overwrite each other's work. A failed, timed-out or cancelled conversion never damages
  an existing output file and never leaves partial files behind. (A `kill -9` or power
  loss cannot be caught and can leave a hidden `.*.part.*` file next to the output.)
- A timeout cannot forcibly stop a PyAV/FFmpeg call inside the worker thread; the main
  thread reports the timeout, cleans up the partial file and exits (which ends the
  process).
- If a file has junk or light damage after otherwise valid media, VidF converts what it
  can decode; if nothing can be decoded it reports `Conversion failed.` with
  `The video file contains no video.` or `The audio track contains no audio.` A truncated
  file can therefore produce a shorter output.
- Only a regular file (or a symlink to one) is accepted as input; directories, devices and
  pipes are rejected with `Invalid file.`
- The folder containing the input file must be writable; if it is read-only, conversion
  fails cleanly with `Conversion failed.` and the reason (`Permission denied`).

## Known limitations

- **MP3 is fixed at 128 kbps CBR** (both as audio-only MP3 and inside AVI) and the bit
  reservoir is disabled. The LAME-compatible MP3 encoder bundled in PyAV 19.2.0 fails at
  the end of CBR encodes above certain bit rates/sample-rate/layout combinations (it
  raises `Cannot allocate memory` because its end-of-stream flush needs more output buffer
  room), and with the bit reservoir enabled it also fails at 128 kbps for 44.1 kHz
  sources. `128 kbps` with `reservoir=0` was verified to work for all supported sample
  rates and mono/stereo sources. There is no quality menu; all encoder settings are fixed
  per format.
- Audio output is at most stereo; multichannel audio (5.1, etc.) is downmixed to stereo
  and mono stays mono (except OGG Vorbis, which always writes stereo).
- Only the first video and first audio stream are kept; no subtitle or attachment
  passthrough.
- HDR/10-bit video is converted to 8-bit yuv420p; HDR metadata is lost.
- GIF has no audio, uses a 256-colour palette (`rgb8`), and can become large or slow for
  long or high-frame-rate videos.
- Very short clips (a few dozen milliseconds) can be rejected by AAC/WMA with
  `The audio is too short to convert to this format.` because no audio frame survives
  encoding/verification.
- No two-pass encoding, trimming, resizing, subtitles or batch mode.

## Licence

VidF is released under the MIT License — see [`LICENSE`](LICENSE). PyAV is BSD-3-Clause
and its bundled FFmpeg build is LGPL/GPL (the tested wheel includes libx264 and libx265).
