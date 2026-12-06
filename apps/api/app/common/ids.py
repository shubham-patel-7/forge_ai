"""UUIDv7: time-ordered IDs that clients can also create offline (ADR 0002)."""

import secrets
import time
from uuid import UUID


def uuid7() -> UUID:
    """RFC 9562 UUID version 7: 48-bit Unix milliseconds, then 74 random bits."""
    millis = time.time_ns() // 1_000_000
    value = (millis & 0xFFFF_FFFF_FFFF) << 80
    value |= 0x7 << 76
    value |= secrets.randbits(12) << 64
    value |= 0b10 << 62
    value |= secrets.randbits(62)
    return UUID(int=value)
