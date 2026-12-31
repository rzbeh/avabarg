"""The only accepted wire format is a bounded 24 kHz PCM WAV."""
from io import BytesIO
import struct
import wave

RATE = 24_000
MAX_SECONDS = 75
MAX_BYTES = MAX_SECONDS * RATE * 2 + 44


class UnusableRecording(ValueError):
    pass


def validate(payload: bytes) -> int:
    if not 44 + 2 * RATE * 2 <= len(payload) <= MAX_BYTES or len(payload) % 2:
        raise UnusableRecording("duration")
    if payload[:4] != b"RIFF" or payload[8:16] != b"WAVEfmt " or payload[36:40] != b"data":
        raise UnusableRecording("header")
    if struct.unpack_from("<IHHIIHH", payload, 16) != (16, 1, 1, RATE, RATE*2, 2, 16):
        raise UnusableRecording("format")
    if struct.unpack_from("<I", payload, 4)[0] != len(payload)-8 or struct.unpack_from("<I", payload, 40)[0] != len(payload)-44:
        raise UnusableRecording("size")
    return (len(payload)-44)//2


def pack(pcm: bytes) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, RATE, 0, "NONE", ""))
        output.writeframes(pcm)
    return buffer.getvalue()
