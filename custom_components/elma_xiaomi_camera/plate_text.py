"""Small CPU-only glyph reader for single-line plates."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import ClassVar


class EnrollmentIssue(ValueError):
    """Pass only fixed, camera-independent hints back to the administrator."""

    _hints: ClassVar = {
        "plate": "No clear plate reading yet. Draw one box around a single vehicle or try a sharper view.",
        "mismatch": "The live reading differs from the entry. Compare the letters and digits. Spaces and hyphens are ignored.",
        "color": "The plate matched, but the paint color was unclear. Try daylight or a well-lit color view.",
        "car": "The plate matched, but the car was unclear. Show the whole vehicle and its bumper in the live view.",
        "movement": "The views could not be linked. Keep the car still until the spotlight is off and the plate is readable again.",
        "lighting": "Spotlight assist could not complete. Check that the camera is fixed, Night vision and Spotlight are off and brightness is above zero.",
        "restore": "Spotlight restoration is unconfirmed. Check the light in Xiaomi Home before reloading the integration.",
        "cooldown": "Spotlight assist is cooling down. Wait at least one minute after the last attempt.",
    }

    def __init__(self, reason):
        self.reason = reason
        super().__init__(self._hints[reason])


def normalize(value):
    """Ignore separators only. Never substitute a look-alike from a saved ID."""
    if type(value) is str and 5 <= len(value) <= 18 and value.isascii():
        text = value.replace(" ", "").replace("-", "").upper()
        if re.fullmatch("[A-Z0-9]{5,8}", text) and not text.isalpha():
            return text
    raise ValueError("Enter 5 to 8 letters or digits including at least one digit")


@lru_cache(maxsize=1)
def _parameters():
    import numpy as np

    from . import plate_weights as net

    def unpack(blob, scale, shape):
        return (
            np.frombuffer(blob, dtype=np.int8).astype(np.float32).reshape(shape) * scale
        )

    return (
        unpack(net.W1, net.W1_SCALE, (217, 96)),
        unpack(net.B1, net.B1_SCALE, (96,)),
        unpack(net.W2, net.W2_SCALE, (96, len(net.LABELS))),
        unpack(net.B2, net.B2_SCALE, (len(net.LABELS),)),
    )


def _scores(shapes, widths):
    import numpy as np

    w, b, out, bias = _parameters()
    features = np.column_stack(
        (shapes.reshape(len(widths), 216) - 0.5, widths / 100 - 0.5)
    ).astype(np.float32)
    logits = np.maximum(0, features @ w + b) @ out + bias
    scores = np.exp(logits - logits.max(axis=1, keepdims=True))
    return scores / scores.sum(axis=1, keepdims=True)


def non_character(shape, width):
    """Only strongly rejected marks are eligible for emblem removal."""
    import numpy as np

    from .plate_weights import LABELS

    return _scores(shape[None, ...], np.array([width]))[0, LABELS.index("?")] >= 0.85


def classify(shapes, widths, separated=False, *, minimum=0.60):
    """Abstain on weak or ambiguous characters, including the negative class."""
    from .plate_weights import LABELS

    scores = _scores(shapes, widths)
    confidence = scores.max(axis=1)
    try:
        text = "".join(LABELS[i] for i in scores.argmax(axis=1))
        if separated and re.fullmatch("[0-9IO]{2}[A-Z]{2}[0-9]{3}", text):
            # Count confidence in visually indistinguishable zero/O together
            # only where two printed separators already establish this layout.
            for i in (0, 1):
                if text[i] in "0O":
                    confidence[i] = scores[i, 0] + scores[i, LABELS.index("O")]
            text = text[:2].replace("I", "1").replace("O", "0") + text[2:]
        if confidence.min() < minimum:
            return None
        return normalize(text)
    except ValueError:
        return None
