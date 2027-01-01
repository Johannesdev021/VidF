#!/usr/bin/env python3
"""VidF — an interactive video converter, built in the spirit of AnyF and AuxF.

VidF asks for a video file, shows what it found, offers a numbered menu of
output formats, converts the video (with its audio) using PyAV and saves the
result next to the source file. Video files can also be converted to audio-only
formats such as MP3.

The only dependency is PyAV (`pip install av`, or see requirements.txt).
Run with:  python VidF.py
"""

# imports
import sys

try:
    import os
    import signal
    import threading
    import time
    from dataclasses import dataclass
    from fractions import Fraction
    from pathlib import Path
except KeyboardInterrupt:
    print("\nCancelled.")
    sys.exit(1)

try:
    import av
except (ImportError, OSError):
    print("VidF needs the PyAV library, but it is not installed.")
    print("Install it with: pip install av")
    sys.exit(1)
except KeyboardInterrupt:
    print("\nCancelled.")
    sys.exit(1)

# settings
PROBE_TIMEOUT = 60  # seconds allowed to read the video file's details
CONVERSION_TIMEOUT = 7200  # seconds allowed for one conversion


# errors and data
class VideoError(Exception):
    """Raised when a video file cannot be probed or converted."""


@dataclass(frozen=True)
class AudioSettings:
    """How the audio track should be encoded."""

    codec: str
    bit_rate: int | None = None
    options: tuple[tuple[str, str], ...] = ()
    stereo_only: bool = False
    sample_rates: tuple[int, ...] | None = None


@dataclass(frozen=True)
class OutputFormat:
    """One selectable output format (video+audio, or audio only)."""

    label: str
    extension: str
    video_codec: str | None = None
    audio: AudioSettings | None = None
    video_options: tuple[tuple[str, str], ...] = ()
    video_bit_rate: int | None = None
    pixel_format: str = "yuv420p"
    even_dimensions: bool = False

    @property
    def is_audio_only(self) -> bool:
        return self.video_codec is None


@dataclass(frozen=True)
class VideoInfo:
    """What VidF found out about an input file."""

    format_name: str
    video_codec: str
    width: int
    height: int
    frame_rate: float | None
    duration: float | None
    file_size: int | None
    bit_rate: int | None
    has_audio: bool
    audio_codec: str | None
    audio_channels: int | None
    audio_sample_rate: int | None


# format menu (the numbered menu is built from this table)
FORMATS: tuple[OutputFormat, ...] = (
    # video + audio formats (menu entries 1-9)
    OutputFormat(
        "MP4 (H.264/AAC)",
        "mp4",
        "libx264",
        AudioSettings("aac", bit_rate=192_000),
        video_options=(("crf", "23"), ("preset", "medium")),
        even_dimensions=True,
    ),
    OutputFormat(
        "MKV (H.264/AAC)",
        "mkv",
        "libx264",
        AudioSettings("aac", bit_rate=192_000),
        video_options=(("crf", "23"), ("preset", "medium")),
        even_dimensions=True,
    ),
    OutputFormat(
        "WebM (VP9/Opus)",
        "webm",
        "libvpx-vp9",
        AudioSettings("libopus", bit_rate=128_000),
        video_options=(
            ("crf", "32"),
            ("b", "0"),
            ("deadline", "good"),
            ("cpu-used", "4"),
        ),
        even_dimensions=True,
    ),
    OutputFormat(
        "MOV (H.264/AAC)",
        "mov",
        "libx264",
        AudioSettings("aac", bit_rate=192_000),
        video_options=(("crf", "23"), ("preset", "medium")),
        even_dimensions=True,
    ),
    OutputFormat(
        "AVI (MPEG-4/MP3)",
        "avi",
        "mpeg4",
        # 128 kbps and no bit reservoir: works around PyAV's bundled MP3
        # encoder (see readme.md, Known limitations).
        AudioSettings(
            "libmp3lame",
            bit_rate=128_000,
            options=(("reservoir", "0"),),
        ),
        video_bit_rate=2_000_000,
        even_dimensions=True,
    ),
    OutputFormat(
        "FLV (H.264/AAC)",
        "flv",
        "libx264",
        AudioSettings("aac", bit_rate=192_000),
        video_options=(("crf", "23"), ("preset", "medium")),
        even_dimensions=True,
    ),
    OutputFormat(
        "MPEG-TS (H.264/AAC)",
        "ts",
        "libx264",
        AudioSettings("aac", bit_rate=192_000),
        video_options=(("crf", "23"), ("preset", "medium")),
        even_dimensions=True,
    ),
    OutputFormat(
        "WMV (WMV2/WMA)",
        "wmv",
        "wmv2",
        AudioSettings(
            "wmav2",
            bit_rate=192_000,
            sample_rates=(
                48_000,
                44_100,
                32_000,
                24_000,
                22_050,
                16_000,
                12_000,
                11_025,
                8_000,
            ),
        ),
        video_bit_rate=2_000_000,
        even_dimensions=True,
    ),
    OutputFormat(
        "GIF (animated, no audio)",
        "gif",
        "gif",
        None,
        pixel_format="rgb8",
    ),
    # audio-only formats (menu entries 10-15)
    OutputFormat(
        "MP3 (audio only)",
        "mp3",
        None,
        # 128 kbps and no bit reservoir: works around PyAV's bundled MP3
        # encoder (see readme.md, Known limitations).
        AudioSettings(
            "libmp3lame",
            bit_rate=128_000,
            options=(("reservoir", "0"),),
        ),
    ),
    OutputFormat("WAV (audio only)", "wav", None, AudioSettings("pcm_s16le")),
    OutputFormat("FLAC (audio only)", "flac", None, AudioSettings("flac")),
    OutputFormat(
        "M4A (AAC, audio only)",
        "m4a",
        None,
        AudioSettings("aac", bit_rate=192_000),
    ),
    OutputFormat(
        "OGG (Vorbis, audio only)",
        "ogg",
        None,
        AudioSettings(
            "vorbis",
            options=(("strict", "experimental"),),
            # FFmpeg's built-in Vorbis encoder only accepts stereo.
            stereo_only=True,
        ),
    ),
    OutputFormat("OPUS (audio only)", "opus", None, AudioSettings("libopus", bit_rate=128_000)),
)

# friendly names for the probe output
_FORMAT_LABELS = {
    "mov,mp4,m4a,3gp,3g2,mj2": "MP4/MOV",
    "matroska,webm": "Matroska/WebM",
    "matroska": "Matroska",
    "avi": "AVI",
    "flv": "FLV",
    "mpegts": "MPEG-TS",
    "asf": "WMV/ASF",
    "gif": "GIF",
    "mpeg": "MPEG",
    "webm": "WebM",
}

_CODEC_LABELS = {
    "h264": "H.264",
    "hevc": "H.265/HEVC",
    "vp8": "VP8",
    "vp9": "VP9",
    "av1": "AV1",
    "mpeg4": "MPEG-4",
    "mpeg2video": "MPEG-2",
    "mpeg1video": "MPEG-1",
    "flv1": "FLV1",
    "wmv2": "WMV2",
    "gif": "GIF",
    "mjpeg": "Motion JPEG",
    "prores": "ProRes",
    "ffv1": "FFV1",
    "aac": "AAC",
    "mp3": "MP3",
    "mp3float": "MP3",
    "opus": "Opus",
    "vorbis": "Vorbis",
    "wmav2": "WMA",
    "ac3": "AC-3",
    "flac": "FLAC",
    "alac": "ALAC",
    "pcm_s16le": "PCM 16-bit",
    "pcm_s16be": "PCM 16-bit",
}


def _friendly_format(name: str) -> str:
    return _FORMAT_LABELS.get(name, name.upper())


def _friendly_codec(name: str) -> str:
    return _CODEC_LABELS.get(name, name)


def _error_text(error: Exception) -> str:
    """Return a short, readable message without FFmpeg's numeric errno codes."""
    message = getattr(error, "strerror", None)
    return message or str(error)


# general helpers
def _run_with_timeout(function, timeout: float, timeout_message: str):
    """Run function in a worker thread and give up after timeout seconds."""
    outcome = {}

    def worker() -> None:
        try:
            outcome["value"] = function()
        except Exception as error:
            outcome["error"] = error

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(timeout)

    if thread.is_alive():
        raise VideoError(timeout_message)
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


def _format_duration(seconds: float | None) -> str:
    """Turn a number of seconds into a readable m:ss or h:mm:ss string."""
    if seconds is None or seconds < 0:
        return "unknown"
    total_seconds = int(round(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _format_bitrate(bit_rate: int | None) -> str:
    """Turn a bit rate in bits per second into a readable kbps string."""
    if not bit_rate:
        return "unknown"
    return f"{round(bit_rate / 1000)} kbps"


def _format_size(size: int | None) -> str:
    """Turn a number of bytes into a readable size string."""
    if size is None or size < 0:
        return "unknown"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def _format_fps(frame_rate: float | None) -> str:
    """Turn a frame rate into a readable string."""
    if not frame_rate or frame_rate <= 0:
        return "unknown"
    rounded = round(frame_rate, 3)
    if abs(rounded - round(rounded)) < 0.001:
        return f"{int(round(rounded))} fps"
    return f"{rounded:g} fps"


# probe helpers
# PyAV's disposition flags are an enum, so test the attached_pic bit directly.
_ATTACHED_PIC_FLAG = int(av.stream.Disposition.attached_pic)


def _is_attached_picture(stream) -> bool:
    """True for cover art streams (attached pictures), e.g. in MP3 files."""
    return bool(int(stream.disposition) & _ATTACHED_PIC_FLAG)


def _first_video_stream(container):
    """Return the first real video stream, skipping cover art (attached pictures)."""
    for stream in container.streams.video:
        if not _is_attached_picture(stream):
            return stream
    return None


def _probe_file(path: Path) -> VideoInfo:
    """Read basic information about a video file with PyAV."""
    try:
        with av.open(str(path)) as container:
            # Cover art in audio files is an attached picture, not a real video.
            stream = _first_video_stream(container)
            if stream is None:
                raise VideoError("No video stream found in this file.")

            context = stream.codec_context

            # Duration: use the container's value, else the video stream's.
            duration = None
            if container.duration is not None:
                duration = container.duration / 1_000_000
            elif stream.duration is not None and stream.time_base is not None:
                duration = float(stream.duration * stream.time_base)

            # Frame rate: use the first value PyAV can provide.
            frame_rate = None
            for candidate in (
                getattr(stream, "average_rate", None),
                getattr(stream, "guessed_rate", None),
                getattr(stream, "base_rate", None),
            ):
                if candidate:
                    frame_rate = float(candidate)
                    break

            # No duration in the header? Check that a frame can be decoded.
            if duration is None or duration <= 0:
                if next(container.decode(stream), None) is None:
                    raise VideoError("The video file contains no video.")

            file_size = None
            try:
                file_size = path.stat().st_size
            except OSError:
                pass

            audio_stream = container.streams.audio[0] if container.streams.audio else None
            audio_context = audio_stream.codec_context if audio_stream else None

            return VideoInfo(
                format_name=_friendly_format(container.format.name),
                video_codec=_friendly_codec(context.name),
                width=context.width,
                height=context.height,
                frame_rate=frame_rate,
                duration=duration,
                file_size=file_size,
                bit_rate=container.bit_rate or None,
                has_audio=audio_stream is not None,
                audio_codec=(
                    _friendly_codec(audio_context.name) if audio_context is not None else None
                ),
                audio_channels=(audio_context.channels if audio_context is not None else None),
                audio_sample_rate=(
                    audio_context.sample_rate if audio_context is not None else None
                ),
            )
    except VideoError:
        raise
    except (av.FFmpegError, OSError, ValueError) as error:
        raise VideoError(f"Could not open video file: {_error_text(error)}") from error


def probe(path: Path) -> VideoInfo:
    """Read basic information about a video file, with a timeout."""
    return _run_with_timeout(
        lambda: _probe_file(path),
        PROBE_TIMEOUT,
        f"Reading the video took longer than {PROBE_TIMEOUT:g} seconds.",
    )


# conversion helpers
def _pick_sample_rate(
    encoder: av.codec.Codec,
    source_rate: int,
    preferred_rates: tuple[int, ...] | None = None,
) -> int:
    """Keep the source rate when the encoder allows it, else use 48 kHz."""
    allowed = preferred_rates or encoder.audio_rates
    if not allowed or source_rate in allowed:
        return source_rate
    return 48_000 if 48_000 in allowed else max(allowed)


def _audio_layout(settings: AudioSettings, input_channels: int) -> str:
    """Pick mono for mono sources, stereo for everything else (or if required)."""
    if settings.stereo_only or input_channels != 1:
        return "stereo"
    return "mono"


def _video_output_rate(stream) -> Fraction:
    """Pick the frame rate for the video output."""
    for candidate in (
        getattr(stream, "average_rate", None),
        getattr(stream, "guessed_rate", None),
        getattr(stream, "base_rate", None),
    ):
        if candidate:
            return candidate
    return Fraction(30, 1)


def _video_output_time_base(stream, frame_rate: Fraction, video_format: OutputFormat) -> Fraction:
    """Pick an output time base that keeps the source frame timing."""
    if video_format.video_codec == "gif":
        return Fraction(1, 100)
    time_base = stream.time_base
    if time_base and time_base > 0:
        return time_base
    return 1 / frame_rate


def _remove_partial(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


# Physically rotate phone videos so every player shows them upright.
def _rotation_filter_graph(input_video, rotation: int):
    """Build a filter graph that physically rotates the video, or None."""
    rotation = rotation % 360
    if rotation not in (90, 180, 270):
        return None
    graph = av.filter.Graph()
    nodes = [graph.add_buffer(template=input_video)]
    if rotation == 90:
        nodes.append(graph.add("transpose", "clock"))
    elif rotation == 270:
        nodes.append(graph.add("transpose", "cclock"))
    elif rotation == 180:
        nodes.append(graph.add("hflip"))
        nodes.append(graph.add("vflip"))
    nodes.append(graph.add("buffersink"))
    graph.link_nodes(*nodes)
    graph.configure()
    return graph


def _convert_file(
    source: Path,
    target: Path,
    output_format: OutputFormat,
    deadline: float,
) -> None:
    """Convert source into target; target is replaced only if this succeeds."""
    audio_settings = output_format.audio

    # Stop a long encode once the deadline passes.
    def check_deadline() -> None:
        if time.monotonic() > deadline:
            raise VideoError(
                f"Conversion took longer than {CONVERSION_TIMEOUT:g} seconds."
            )

    try:
        with av.open(str(source)) as input_container:
            # Pick the input streams (audio-only targets skip video).
            input_video = None
            if not output_format.is_audio_only:
                input_video = _first_video_stream(input_container)
                if input_video is None:
                    raise VideoError("No video stream found in this file.")

            input_audio = None
            if audio_settings is not None:
                if not input_container.streams.audio:
                    if output_format.is_audio_only:
                        raise VideoError("No audio stream found in this file.")
                else:
                    input_audio = input_container.streams.audio[0]

            with av.open(str(target), "w") as output_container:
                # State shared by the helpers below.
                state = {
                    "video_stream": None,  # created on the first video frame
                    "video_time_base": None,
                    "video_graph": None,
                    "video_ready": False,
                    "audio_stream": None,  # created before the first packet
                    "audio_resampler": None,
                    "audio_time_base": None,
                    "audio_next_pts": None,
                    "video_next_pts": None,
                    "video_frame_rate": None,
                }
                video_frames = 0
                audio_frames = 0
                pending_packets = []

                # Hold audio packets until the video stream exists (MP4/AVI
                # need all of their streams before the first packet).
                def mux_packet(packet) -> None:
                    """Mux a packet once every stream has been added to the output."""
                    if state["video_ready"] or output_format.is_audio_only:
                        output_container.mux(packet)
                    else:
                        pending_packets.append(packet)

                # Create the video stream on the first frame, when size and
                # rotation are known.
                def initialize_video(frame):
                    """Create the video output stream on the first decoded frame."""
                    rotation = int(getattr(frame, "rotation", 0) or 0) % 360
                    graph = _rotation_filter_graph(input_video, rotation)
                    if graph is not None:
                        graph.push(frame)
                        frame = graph.pull()
                    width, height = frame.width, frame.height
                    if output_format.even_dimensions:
                        width -= width % 2
                        height -= height % 2
                    frame_rate = _video_output_rate(input_video)
                    time_base = _video_output_time_base(
                        input_video, frame_rate, output_format
                    )
                    stream = output_container.add_stream(
                        output_format.video_codec, rate=frame_rate
                    )
                    codec_context = stream.codec_context
                    codec_context.width = width
                    codec_context.height = height
                    codec_context.pix_fmt = output_format.pixel_format
                    stream.time_base = time_base
                    codec_context.time_base = time_base
                    if output_format.video_bit_rate is not None:
                        codec_context.bit_rate = output_format.video_bit_rate
                    if output_format.video_options:
                        codec_context.options = dict(output_format.video_options)
                    state.update(
                        video_stream=stream,
                        video_time_base=time_base,
                        video_graph=graph,
                        video_ready=True,
                        video_frame_rate=frame_rate,
                    )
                    # All streams exist now, so send the buffered packets.
                    for pending in pending_packets:
                        output_container.mux(pending)
                    pending_packets.clear()
                    return frame

                # Audio setup as in AuxF: keep mono mono, everything else stereo.
                def initialize_audio() -> None:
                    """Create the audio output stream before any packet is muxed."""
                    context = input_audio.codec_context
                    encoder = av.codec.Codec(audio_settings.codec, "w")
                    sample_format = encoder.audio_formats[0].name
                    sample_rate = _pick_sample_rate(
                        encoder, context.sample_rate, audio_settings.sample_rates
                    )
                    layout = _audio_layout(audio_settings, context.channels)
                    stream = output_container.add_stream(
                        audio_settings.codec, rate=sample_rate, layout=layout
                    )
                    time_base = Fraction(1, sample_rate)
                    stream.time_base = time_base
                    stream.codec_context.time_base = time_base
                    if audio_settings.bit_rate is not None:
                        stream.codec_context.bit_rate = audio_settings.bit_rate
                    if audio_settings.options:
                        stream.codec_context.options = dict(audio_settings.options)
                    resampler = av.AudioResampler(
                        format=sample_format,
                        layout=layout,
                        rate=sample_rate,
                    )
                    state.update(
                        audio_stream=stream,
                        audio_resampler=resampler,
                        audio_time_base=time_base,
                    )

                # Rescale timing, fix pixel format, then encode the frame.
                def write_video_frame(frame) -> None:
                    nonlocal video_frames
                    video_frames += 1
                    time_base = state["video_time_base"]
                    original_time_base = frame.time_base
                    if frame.pts is not None and original_time_base:
                        pts = int(
                            round(frame.pts * original_time_base / time_base)
                        )
                    elif state["video_next_pts"] is not None:
                        pts = state["video_next_pts"]
                    else:
                        pts = 0
                    if frame.duration and original_time_base:
                        ticks = int(
                            round(frame.duration * original_time_base / time_base)
                        )
                    else:
                        ticks = int(
                            round(1 / (state["video_frame_rate"] * time_base))
                        )
                    frame.pts = pts
                    frame.time_base = time_base
                    state["video_next_pts"] = pts + max(1, ticks)

                    width = frame.width
                    height = frame.height
                    if output_format.even_dimensions:
                        width -= width % 2
                        height -= height % 2
                    if (
                        width != frame.width
                        or height != frame.height
                        or frame.format.name != output_format.pixel_format
                    ):
                        frame = frame.reformat(
                            width=width,
                            height=height,
                            format=output_format.pixel_format,
                        )
                    for packet in state["video_stream"].encode(frame):
                        mux_packet(packet)

                # Rotate every frame after the first one too.
                def handle_video_frame(frame) -> None:
                    if not state["video_ready"]:
                        frame = initialize_video(frame)
                    elif state["video_graph"] is not None:
                        state["video_graph"].push(frame)
                        frame = state["video_graph"].pull()
                    write_video_frame(frame)

                # Audio timestamps are counted in samples.
                def write_audio_frames(frames) -> None:
                    nonlocal audio_frames
                    stream = state["audio_stream"]
                    time_base = state["audio_time_base"]
                    for frame in frames:
                        audio_frames += 1
                        if frame.pts is not None and frame.time_base is not None:
                            pts = int(
                                round(frame.pts * frame.time_base / time_base)
                            )
                        elif state["audio_next_pts"] is not None:
                            pts = state["audio_next_pts"]
                        else:
                            pts = 0
                        frame.pts = pts
                        frame.time_base = time_base
                        state["audio_next_pts"] = pts + max(1, frame.samples)
                        for packet in stream.encode(frame):
                            mux_packet(packet)

                def handle_audio_frame(frame) -> None:
                    try:
                        frames = state["audio_resampler"].resample(frame)
                    except av.FFmpegError:
                        return
                    write_audio_frames(frames)

                if input_audio is not None and audio_settings is not None:
                    initialize_audio()

                input_streams = []
                if input_video is not None:
                    input_streams.append(input_video)
                if input_audio is not None:
                    input_streams.append(input_audio)

                # Main loop: read packets, decode frames, encode them.
                for packet in input_container.demux(*input_streams):
                    check_deadline()
                    try:
                        frames = packet.decode()
                    except av.FFmpegError:
                        # Skip damaged packets; if nothing decodes, report below.
                        continue

                    for frame in frames:
                        if isinstance(frame, av.VideoFrame):
                            handle_video_frame(frame)
                        elif isinstance(frame, av.AudioFrame):
                            handle_audio_frame(frame)

                # Nothing decoded? Report which stream was empty.
                if input_video is not None and video_frames == 0:
                    raise VideoError("The video file contains no video.")
                if input_audio is not None and audio_frames == 0:
                    raise VideoError("The audio track contains no audio.")

                # Flush the resampler and both encoders.
                if state["audio_stream"] is not None:
                    try:
                        leftover = state["audio_resampler"].resample(None)
                    except av.FFmpegError:
                        leftover = []
                    write_audio_frames(leftover)
                    for packet in state["audio_stream"].encode(None):
                        mux_packet(packet)
                if state["video_stream"] is not None:
                    for packet in state["video_stream"].encode(None):
                        mux_packet(packet)
                for pending in pending_packets:
                    output_container.mux(pending)
                pending_packets.clear()

        # Check that the finished file really decodes.
        _verify_output(
            target,
            expect_video=not output_format.is_audio_only,
            expect_audio=audio_settings is not None and input_audio is not None,
        )
    except VideoError:
        raise
    except (av.FFmpegError, OSError, ValueError) as error:
        raise VideoError(_error_text(error)) from error


# output verification
def _verify_output(path: Path, expect_video: bool, expect_audio: bool) -> None:
    """Reopen the output and make sure it contains decodable media."""
    try:
        with av.open(str(path)) as container:
            if expect_video:
                if not container.streams.video:
                    raise VideoError("The output file has no video stream.")
                if next(container.decode(video=0), None) is None:
                    raise VideoError("The video is too short to convert to this format.")
            if expect_audio:
                if not container.streams.audio:
                    raise VideoError("The output file has no audio stream.")
                if next(container.decode(audio=0), None) is None:
                    raise VideoError("The audio is too short to convert to this format.")
    except VideoError:
        raise
    except (av.FFmpegError, OSError, ValueError) as error:
        raise VideoError(_error_text(error)) from error


def convert(source: Path, target: Path, output_format: OutputFormat) -> None:
    """Convert source into target; replace target only if conversion succeeds."""
    # Unique hidden temp name so parallel runs don't collide.
    token = f"{os.getpid()}-{os.urandom(4).hex()}"
    partial = target.with_name(f".{target.stem}.part.{token}{target.suffix}")
    deadline = time.monotonic() + CONVERSION_TIMEOUT
    try:
        _run_with_timeout(
            lambda: _convert_file(source, partial, output_format, deadline),
            CONVERSION_TIMEOUT + 1,
            f"Conversion took longer than {CONVERSION_TIMEOUT:g} seconds.",
        )
        partial.replace(target)
    except VideoError:
        _remove_partial(partial)
        raise
    except OSError as error:
        _remove_partial(partial)
        raise VideoError(_error_text(error)) from error
    except BaseException:
        # On Ctrl+C or any other abort, remove the partial file.
        _remove_partial(partial)
        raise


# interactive steps
# path checks never crash on bad paths
def _path_exists(path: Path) -> bool:
    """Check existence without crashing on bad paths (too long, no permission)."""
    try:
        return path.exists()
    except (OSError, ValueError):
        return False


def _is_file(path: Path) -> bool:
    """Check that something is a regular file without crashing on bad paths."""
    try:
        return path.is_file()
    except (OSError, ValueError):
        return False


def _is_dir(path: Path) -> bool:
    """Check whether something is a folder without crashing on bad paths."""
    try:
        return path.is_dir()
    except (OSError, ValueError):
        return False


# typed paths may use ~ and pasted quotes
def _path_from_text(text: str) -> Path:
    """Make a Path, expanding a leading ~ unless the user does not exist."""
    path = Path(text)
    if not text.startswith("~"):
        return path
    try:
        return path.expanduser()
    except RuntimeError:
        return path


def _path_from_input(raw: str) -> Path:
    """Turn typed text into a Path, expanding ~ and stripping pasted quotes."""
    text = raw.strip()
    path = _path_from_text(text)
    if (
        not _path_exists(path)
        and len(text) >= 2
        and text[0] == text[-1]
        and text[0] in "\"'"
    ):
        path = _path_from_text(text[1:-1])
    return path


# prompts
def ask_for_path() -> Path:
    """Ask for the video file to convert and check that it exists."""
    raw = input("Enter the path of the video file you want to convert: ")
    video_path = _path_from_input(raw)

    if not _is_file(video_path):
        print("Invalid file.")
        sys.exit(1)

    print("Valid file.")
    return video_path


def choose_format() -> OutputFormat:
    """Show the numbered format menu and return the chosen format."""
    print("Which format do you want to convert the video to?")
    choices = {}
    for number, output_format in enumerate(FORMATS, start=1):
        print(f"{number}. {output_format.label}")
        choices[str(number)] = output_format

    choice = input("Enter the number of the format you want to convert to: ").strip()
    selected = choices.get(choice)
    if selected is None:
        print("You made a typo, try again.")
        sys.exit(1)

    print(f"Selected format: {selected.label}")
    return selected


def confirm_overwrite(output_path: Path) -> None:
    """Ask before replacing an existing converted file."""
    if _is_dir(output_path):
        print("Conversion failed.")
        print("The output path is a folder.")
        sys.exit(1)
    if _path_exists(output_path):
        print(f"A file named {output_path.name} already exists.")
        overwrite = input("Overwrite it? (y/n): ").strip().lower()
        # "y" or "Y" means yes; anything else cancels (as in AnyF/AuxF).
        if overwrite != "y":
            print("Conversion cancelled.")
            sys.exit(1)


# main program
def main() -> None:
    print("Welcome to VidF")

    source = ask_for_path()

    # Read the file's details.
    try:
        info = probe(source)
    except VideoError as error:
        print("Could not identify video.")
        print(error)
        sys.exit(1)

    # Show what VidF found.
    print(f"Detected format: {info.format_name}")
    print(f"Video codec: {info.video_codec}")
    print(f"Resolution: {info.width}x{info.height}")
    print(f"Frame rate: {_format_fps(info.frame_rate)}")
    print(f"Duration: {_format_duration(info.duration)}")
    print(f"File size: {_format_size(info.file_size)}")
    print(f"Bit rate: {_format_bitrate(info.bit_rate)}")
    if info.has_audio:
        print(f"Audio codec: {info.audio_codec}")
        print(f"Audio channels: {info.audio_channels}")
        print(f"Audio sample rate: {info.audio_sample_rate} Hz")
    else:
        print("Audio: none")

    # Pick a format, then check the source can provide it.
    target_format = choose_format()

    if target_format.is_audio_only and not info.has_audio:
        print("Conversion failed.")
        print("No audio stream found in this file.")
        sys.exit(1)

    # Save next to the source as <name>_converted.<ext>.
    try:
        output_dir = source.parent
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print("Could not create the output folder.")
        print(_error_text(error))
        sys.exit(1)

    output_path = output_dir / f"{source.stem}_converted.{target_format.extension}"
    confirm_overwrite(output_path)

    try:
        convert(source, output_path, target_format)
    except VideoError as error:
        print("Conversion failed.")
        print(error)
        sys.exit(1)

    if not _is_file(output_path):
        print("Conversion failed: output file was not created.")
        sys.exit(1)

    print(f"Conversion successful. You can find the file here: {output_path}")


# terminal and signal safety
def _make_stdio_safe() -> None:
    """Avoid crashes when the terminal cannot show or send some characters."""
    try:
        sys.stdin.reconfigure(errors="surrogateescape")
    except (AttributeError, ValueError, OSError):
        pass
    try:
        sys.stdout.reconfigure(errors="backslashreplace", line_buffering=True)
    except (AttributeError, ValueError, OSError):
        pass
    try:
        sys.stderr.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass


def _install_signal_handlers() -> None:
    """Treat termination signals like Ctrl+C so partial files are cleaned up."""

    def abort(signum, frame):
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGHUP"):
        number = getattr(signal, name, None)
        if number is None:
            continue
        try:
            signal.signal(number, abort)
        except (OSError, ValueError):
            pass


def run() -> None:
    """Run VidF and handle the user aborting with Ctrl+C or closing input."""
    try:
        main()
        sys.stdout.flush()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(1)
    except BrokenPipeError:
        # Output was piped into something that closed early, e.g. `head -1`.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except OSError:
            pass
        sys.exit(1)


if __name__ == "__main__":
    _make_stdio_safe()
    _install_signal_handlers()
    run()
