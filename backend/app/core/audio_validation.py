"""Bounded in-memory multipart upload reader and audio container/duration validator."""

from __future__ import annotations

import io
import struct
import wave
from dataclasses import dataclass
from typing import Any, Dict, Optional, Set, Tuple

from fastapi import Request
from mutagen import File as MutagenFile
from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from python_multipart.exceptions import MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header

from app.core.exceptions import (
    PayloadTooLargeError,
    UnsupportedMediaError,
    ValidationDomainError,
)

_MAX_FORM_FIELD_BYTES = 16 * 1024

_FORMAT_COMPATIBLE_MIMES: Dict[str, Set[str]] = {
    "wav": {"audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream"},
    "webm": {"audio/webm", "video/webm", "application/octet-stream"},
    "ogg": {"audio/ogg", "audio/opus", "application/ogg", "application/octet-stream"},
    "mp3": {"audio/mpeg", "audio/mp3", "audio/x-mp3", "audio/x-mpeg-3", "application/octet-stream"},
    "flac": {"audio/flac", "audio/x-flac", "application/octet-stream"},
    "mp4": {"audio/mp4", "audio/x-m4a", "audio/m4a", "video/mp4", "application/octet-stream"},
}

_FORMAT_CANONICAL_MIME: Dict[str, str] = {
    "wav": "audio/wav",
    "webm": "audio/webm",
    "ogg": "audio/ogg",
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "mp4": "audio/mp4",
}

_FORMAT_EXTENSION: Dict[str, str] = {
    "wav": "wav",
    "webm": "webm",
    "ogg": "ogg",
    "mp3": "mp3",
    "flac": "flac",
    "mp4": "m4a",
}


@dataclass
class BoundedAudioUpload:
    """In-memory bounded upload extracted from multipart/form-data without disk spooling."""

    audio_buffer: io.BytesIO
    filename: str
    declared_content_type: Optional[str]
    fields: Dict[str, str]

    def close(self) -> None:
        """Zero and release the in-memory audio buffer."""
        try:
            size = self.audio_buffer.getbuffer().nbytes
            if size > 0:
                self.audio_buffer.seek(0)
                self.audio_buffer.write(b"\x00" * size)
        except Exception:
            pass
        finally:
            self.audio_buffer.close()


@dataclass(frozen=True)
class ValidatedAudio:
    """Verified audio metadata ready for Sarvam STT submission."""

    container: str
    mime_type: str
    filename: str
    size_bytes: int
    duration_seconds: float


async def parse_bounded_multipart_audio(
    request: Request,
    max_audio_bytes: int,
    multipart_overhead_bytes: int,
) -> BoundedAudioUpload:
    """Stream multipart/form-data directly into a bounded BytesIO (never spills to disk)."""
    content_type = request.headers.get("content-type", "")
    ctype_base, params = parse_options_header(content_type.encode("latin-1"))
    if ctype_base.lower() != b"multipart/form-data":
        raise UnsupportedMediaError(
            "Content-Type must be multipart/form-data.",
            code="unsupported_media_type",
        )

    boundary = params.get(b"boundary")
    if not boundary:
        raise ValidationDomainError("Missing multipart boundary.", code="invalid_multipart")

    max_total_bytes = max_audio_bytes + max(0, multipart_overhead_bytes)
    content_length_hdr = request.headers.get("content-length")
    if content_length_hdr:
        try:
            declared_len = int(content_length_hdr)
        except ValueError as exc:
            raise ValidationDomainError("Invalid Content-Length header.", code="bad_request") from exc
        if declared_len > max_total_bytes:
            raise PayloadTooLargeError(
                f"Upload exceeds maximum allowed size ({max_audio_bytes // (1024 * 1024)} MB audio limit)."
            )

    charset = params.get(b"charset", b"utf-8").decode("latin-1", errors="ignore") or "utf-8"

    fields: Dict[str, str] = {}
    audio_buffer = io.BytesIO()
    audio_size = 0
    file_seen = False
    file_filename = "audio.bin"
    file_content_type: Optional[str] = None

    current_field_name: Optional[str] = None
    current_is_file = False
    current_headers: Dict[bytes, bytes] = {}
    partial_header_name = bytearray()
    partial_header_value = bytearray()
    current_text_value = bytearray()

    def on_part_begin() -> None:
        nonlocal current_field_name, current_is_file, current_headers
        nonlocal partial_header_name, partial_header_value, current_text_value
        current_field_name = None
        current_is_file = False
        current_headers = {}
        partial_header_name = bytearray()
        partial_header_value = bytearray()
        current_text_value = bytearray()

    def on_header_field(data: bytes, start: int, end: int) -> None:
        partial_header_name.extend(data[start:end])

    def on_header_value(data: bytes, start: int, end: int) -> None:
        partial_header_value.extend(data[start:end])

    def on_header_end() -> None:
        key = bytes(partial_header_name).lower()
        val = bytes(partial_header_value)
        current_headers[key] = val
        partial_header_name.clear()
        partial_header_value.clear()

    def on_headers_finished() -> None:
        nonlocal current_field_name, current_is_file, file_seen, file_filename, file_content_type
        disp = current_headers.get(b"content-disposition", b"")
        _, disp_params = parse_options_header(disp)
        raw_name = disp_params.get(b"name")
        if not raw_name:
            raise ValidationDomainError("Multipart part missing field name.", code="invalid_multipart")
        current_field_name = raw_name.decode(charset, errors="replace")

        if b"filename" in disp_params:
            if current_field_name != "file":
                raise ValidationDomainError(
                    "Unexpected file field; audio must be uploaded under field 'file'.",
                    code="invalid_multipart",
                )
            if file_seen:
                raise ValidationDomainError("Only one audio file may be uploaded per request.", code="invalid_multipart")
            file_seen = True
            current_is_file = True
            decoded_name = disp_params[b"filename"].decode(charset, errors="replace").strip()
            if decoded_name:
                file_filename = decoded_name
            raw_part_ct = current_headers.get(b"content-type")
            if raw_part_ct:
                file_content_type = raw_part_ct.decode("latin-1", errors="ignore").strip()
        else:
            current_is_file = False

    def on_part_data(data: bytes, start: int, end: int) -> None:
        nonlocal audio_size
        chunk = data[start:end]
        if current_is_file:
            if audio_size + len(chunk) > max_audio_bytes:
                raise PayloadTooLargeError(
                    f"Audio file exceeds {max_audio_bytes // (1024 * 1024)} MB upload limit."
                )
            audio_buffer.write(chunk)
            audio_size += len(chunk)
        else:
            if len(current_text_value) + len(chunk) > _MAX_FORM_FIELD_BYTES:
                raise PayloadTooLargeError("Form field metadata exceeds allowed size.")
            current_text_value.extend(chunk)

    def on_part_end() -> None:
        if not current_is_file and current_field_name is not None:
            fields[current_field_name] = current_text_value.decode(charset, errors="replace")

    callbacks: Dict[str, Any] = {
        "on_part_begin": on_part_begin,
        "on_header_field": on_header_field,
        "on_header_value": on_header_value,
        "on_header_end": on_header_end,
        "on_headers_finished": on_headers_finished,
        "on_part_data": on_part_data,
        "on_part_end": on_part_end,
    }

    parser = MultipartParser(boundary, callbacks)
    total_streamed = 0

    try:
        async for chunk in request.stream():
            if not chunk:
                continue
            total_streamed += len(chunk)
            if total_streamed > max_total_bytes:
                raise PayloadTooLargeError(
                    f"Request payload exceeds maximum allowed upload limit ({max_audio_bytes // (1024 * 1024)} MB)."
                )
            parser.write(chunk)
        parser.finalize()
    except MultipartParseError as exc:
        _wipe_and_close(audio_buffer)
        raise ValidationDomainError("Malformed multipart/form-data upload.", code="invalid_multipart") from exc
    except Exception:
        _wipe_and_close(audio_buffer)
        raise

    if not file_seen or audio_size == 0:
        _wipe_and_close(audio_buffer)
        raise ValidationDomainError("Audio file is missing or empty.", code="empty_audio")

    audio_buffer.seek(0)
    return BoundedAudioUpload(
        audio_buffer=audio_buffer,
        filename=file_filename,
        declared_content_type=file_content_type,
        fields=fields,
    )


def _wipe_and_close(buf: io.BytesIO) -> None:
    try:
        size = buf.getbuffer().nbytes
        if size > 0:
            buf.seek(0)
            buf.write(b"\x00" * size)
    except Exception:
        pass
    finally:
        buf.close()


def detect_audio_container(data: bytes) -> str:
    """Detect actual audio container strictly from magic bytes."""
    if len(data) < 12:
        raise ValidationDomainError("Uploaded audio is truncated or corrupt.", code="invalid_audio")

    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:4] == b"OggS":
        return "ogg"
    if data[:4] == b"fLaC":
        return "flac"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        # EBML container; verify WebM doctype appears near header
        if b"webm" in data[:128].lower():
            return "webm"
        raise UnsupportedMediaError("EBML container is not a supported WebM audio file.")
    if data[4:8] == b"ftyp":
        return "mp4"
    if data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "mp3"

    raise UnsupportedMediaError(
        "Unsupported audio file signature. Supported formats: WAV, WebM/Opus, OGG, MP3, FLAC, M4A."
    )


def validate_audio_upload(
    upload: BoundedAudioUpload,
    max_duration_seconds: float,
) -> ValidatedAudio:
    """Validate audio magic bytes, declared MIME compatibility, container integrity, and duration."""
    data = upload.audio_buffer.getvalue()
    if not data:
        raise ValidationDomainError("Audio file is empty.", code="empty_audio")

    container = detect_audio_container(data)

    if upload.declared_content_type:
        declared_base = upload.declared_content_type.split(";", 1)[0].strip().lower()
        if declared_base:
            all_known_audio = set().union(*_FORMAT_COMPATIBLE_MIMES.values())
            if declared_base not in all_known_audio:
                raise UnsupportedMediaError(
                    f"Unsupported MIME type '{declared_base}'."
                )
            if declared_base not in _FORMAT_COMPATIBLE_MIMES[container]:
                raise ValidationDomainError(
                    f"Declared MIME type '{declared_base}' does not match actual {container.upper()} audio content.",
                    code="invalid_audio",
                )

    duration = _extract_duration_seconds(data, container)
    if duration <= 0:
        raise ValidationDomainError("Audio contains zero playable duration.", code="invalid_audio")
    if duration > max_duration_seconds:
        raise ValidationDomainError(
            f"Audio duration ({duration:.1f}s) exceeds maximum allowed {int(max_duration_seconds)} seconds.",
            code="audio_duration_exceeded",
        )

    safe_filename = f"upload.{_FORMAT_EXTENSION[container]}"
    return ValidatedAudio(
        container=container,
        mime_type=_FORMAT_CANONICAL_MIME[container],
        filename=safe_filename,
        size_bytes=len(data),
        duration_seconds=round(duration, 3),
    )


def _extract_duration_seconds(data: bytes, container: str) -> float:
    buf = io.BytesIO(data)
    try:
        if container == "wav":
            with wave.open(buf, "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate <= 0 or frames <= 0:
                    raise ValidationDomainError("Invalid WAV audio parameters.", code="invalid_audio")
                return frames / float(rate)

        if container == "webm":
            return _extract_webm_duration_seconds(data)

        if container == "ogg":
            audio = MutagenFile(buf)
            if audio is None or not getattr(audio, "info", None):
                raise ValidationDomainError("Corrupt or unreadable OGG/Opus audio.", code="invalid_audio")
            return float(audio.info.length)

        if container == "mp3":
            audio = MP3(buf)
            return float(audio.info.length)

        if container == "flac":
            audio = FLAC(buf)
            return float(audio.info.length)

        if container == "mp4":
            audio = MP4(buf)
            return float(audio.info.length)
    except ValidationDomainError:
        raise
    except Exception as exc:
        raise ValidationDomainError(
            f"Corrupt or unreadable {container.upper()} audio file.",
            code="invalid_audio",
        ) from exc

    raise UnsupportedMediaError("Unsupported audio container.")


def _read_ebml_vint_id(data: bytes, pos: int) -> Tuple[int, int]:
    if pos >= len(data):
        raise ValueError("EOF reading EBML ID")
    first = data[pos]
    if first == 0:
        raise ValueError("Invalid EBML ID")
    length = 1
    mask = 0x80
    while length <= 4 and not (first & mask):
        mask >>= 1
        length += 1
    if length > 4 or pos + length > len(data):
        raise ValueError("Truncated EBML ID")
    val = int.from_bytes(data[pos : pos + length], "big")
    return val, pos + length


def _read_ebml_vint_size(data: bytes, pos: int) -> Tuple[Optional[int], int]:
    if pos >= len(data):
        raise ValueError("EOF reading EBML size")
    first = data[pos]
    if first == 0:
        raise ValueError("Invalid EBML size")
    length = 1
    mask = 0x80
    while length <= 8 and not (first & mask):
        mask >>= 1
        length += 1
    if length > 8 or pos + length > len(data):
        raise ValueError("Truncated EBML size")
    raw = int.from_bytes(data[pos : pos + length], "big")
    data_mask = (1 << (7 * length)) - 1
    val = raw & data_mask
    if val == data_mask:
        return None, pos + length  # Unknown/streaming size
    return val, pos + length


_WEBM_SEGMENT_ID = 0x18538067
_WEBM_INFO_ID = 0x1549A966
_WEBM_TIMESTAMPSCALE_ID = 0x2AD7B1
_WEBM_DURATION_ID = 0x4489
_WEBM_CLUSTER_ID = 0x1F43B675
_WEBM_CLUSTER_TS_ID = 0xE7
_WEBM_SIMPLE_BLOCK_ID = 0xA3
_WEBM_BLOCK_GROUP_ID = 0xA0
_WEBM_BLOCK_ID = 0xA1
_WEBM_BLOCK_DURATION_ID = 0x9B

# Master Segment children that terminate an unknown-size Cluster per WebM/Matroska spec.
_WEBM_SEGMENT_CHILD_IDS = {
    0x114D9B74,  # SeekHead
    _WEBM_INFO_ID,
    0x1654AE6B,  # Tracks
    _WEBM_CLUSTER_ID,
    0x1C53BB6B,  # Cues
    0x1941A469,  # Attachments
    0x1043A770,  # Chapters
    0x1254C367,  # Tags
}


def _extract_webm_duration_seconds(data: bytes) -> float:
    """Parse EBML Segment/Info Duration or streaming Cluster/Block timestamps for MediaRecorder WebM."""
    timecode_scale_ns = 1_000_000  # WebM default: 1 ms per tick
    info_duration_ticks: Optional[float] = None
    min_ts_ticks: Optional[int] = None
    max_ts_ticks: Optional[int] = None

    def record_ts(ts_ticks: int) -> None:
        nonlocal min_ts_ticks, max_ts_ticks
        if min_ts_ticks is None or ts_ticks < min_ts_ticks:
            min_ts_ticks = ts_ticks
        if max_ts_ticks is None or ts_ticks > max_ts_ticks:
            max_ts_ticks = ts_ticks

    def scan_info(start: int, end: int) -> None:
        nonlocal timecode_scale_ns, info_duration_ticks
        cur = start
        while cur < end:
            eid, after_id = _read_ebml_vint_id(data, cur)
            esize, payload_start = _read_ebml_vint_size(data, after_id)
            if esize is None:
                raise ValueError("Unknown-size leaf element in Info")
            payload_end = min(end, payload_start + esize)
            if eid == _WEBM_TIMESTAMPSCALE_ID:
                length = payload_end - payload_start
                if 1 <= length <= 8:
                    scale_val = int.from_bytes(data[payload_start:payload_end], "big")
                    if scale_val > 0:
                        timecode_scale_ns = scale_val
            elif eid == _WEBM_DURATION_ID:
                length = payload_end - payload_start
                if length == 4:
                    info_duration_ticks = struct.unpack(">f", data[payload_start:payload_end])[0]
                elif length == 8:
                    info_duration_ticks = struct.unpack(">d", data[payload_start:payload_end])[0]
            cur = payload_end

    def scan_block_group(start: int, end: int, cluster_ts: int) -> None:
        cur = start
        block_ts: Optional[int] = None
        block_dur: Optional[int] = None
        while cur < end:
            eid, after_id = _read_ebml_vint_id(data, cur)
            esize, payload_start = _read_ebml_vint_size(data, after_id)
            if esize is None:
                break
            payload_end = min(end, payload_start + esize)
            if eid == _WEBM_BLOCK_ID and payload_end - payload_start >= 4:
                _, after_track = _read_ebml_vint_size(data, payload_start)
                if after_track + 2 <= payload_end:
                    rel_ts = struct.unpack(">h", data[after_track : after_track + 2])[0]
                    block_ts = cluster_ts + rel_ts
                    record_ts(block_ts)
            elif eid == _WEBM_BLOCK_DURATION_ID:
                length = payload_end - payload_start
                if 1 <= length <= 8:
                    block_dur = int.from_bytes(data[payload_start:payload_end], "big")
            cur = payload_end
        if block_ts is not None and block_dur is not None and block_dur > 0:
            record_ts(block_ts + block_dur)

    def scan_cluster(start: int, end: int, unknown_size: bool) -> int:
        cur = start
        current_cluster_ts = 0
        while cur < end:
            eid, after_id = _read_ebml_vint_id(data, cur)
            if unknown_size and eid in _WEBM_SEGMENT_CHILD_IDS:
                return cur
            esize, payload_start = _read_ebml_vint_size(data, after_id)
            if esize is None:
                return end
            payload_end = min(end, payload_start + esize)
            if eid == _WEBM_CLUSTER_TS_ID:
                length = payload_end - payload_start
                if 1 <= length <= 8:
                    current_cluster_ts = int.from_bytes(data[payload_start:payload_end], "big")
                    record_ts(current_cluster_ts)
            elif eid == _WEBM_SIMPLE_BLOCK_ID and payload_end - payload_start >= 4:
                _, after_track = _read_ebml_vint_size(data, payload_start)
                if after_track + 2 <= payload_end:
                    rel_ts = struct.unpack(">h", data[after_track : after_track + 2])[0]
                    record_ts(current_cluster_ts + rel_ts)
            elif eid == _WEBM_BLOCK_GROUP_ID:
                scan_block_group(payload_start, payload_end, current_cluster_ts)
            cur = payload_end
        return cur

    try:
        pos = 0
        total = len(data)
        while pos < total:
            eid, after_id = _read_ebml_vint_id(data, pos)
            esize, payload_start = _read_ebml_vint_size(data, after_id)
            payload_end = total if esize is None else min(total, payload_start + esize)

            if eid == _WEBM_SEGMENT_ID:
                seg_cur = payload_start
                while seg_cur < payload_end:
                    child_id, child_after = _read_ebml_vint_id(data, seg_cur)
                    child_size, child_payload = _read_ebml_vint_size(data, child_after)
                    child_unknown = child_size is None
                    child_end = payload_end if child_unknown else min(payload_end, child_payload + child_size)

                    if child_id == _WEBM_INFO_ID:
                        if child_unknown:
                            break
                        scan_info(child_payload, child_end)
                        seg_cur = child_end
                    elif child_id == _WEBM_CLUSTER_ID:
                        seg_cur = scan_cluster(child_payload, child_end, unknown_size=child_unknown)
                    else:
                        if child_unknown:
                            break
                        seg_cur = child_end
                pos = payload_end
            else:
                if esize is None:
                    break
                pos = payload_end
    except ValueError as exc:
        raise ValidationDomainError("Corrupt WebM container structure.", code="invalid_audio") from exc

    if info_duration_ticks is not None and info_duration_ticks > 0:
        return (info_duration_ticks * timecode_scale_ns) / 1_000_000_000.0

    if min_ts_ticks is not None and max_ts_ticks is not None and max_ts_ticks > min_ts_ticks:
        return ((max_ts_ticks - min_ts_ticks) * timecode_scale_ns) / 1_000_000_000.0

    raise ValidationDomainError(
        "Could not verify playable WebM audio duration.",
        code="invalid_audio",
    )
