"""CPU inference for the bundled MobileNet v1 0.5 160 on a plate-relative crop."""

import base64
import hashlib
import zlib
from functools import lru_cache

import numpy as np

# ImageNet indices including class zero (background). Exclude car parts,
# bicycles, motorcycles, freight vehicles and unrelated road scenes.
_CARS = [437, 469, 512, 610, 628, 657, 662, 718, 752, 818]


@lru_cache(maxsize=1)
def _layers():
    from .vehicle_weights import TENSORS

    raw = zlib.decompress(base64.b64decode(TENSORS, validate=True))
    if (
        hashlib.sha256(raw).hexdigest()
        != "a042b2a50c97d223e66098484f2fea0cdaf0b912c5c245b2f7165d7a14771ecd"
    ):
        raise RuntimeError("Invalid vehicle model")
    offset = 0

    def tensor(dtype, *shape):
        nonlocal offset
        array = np.frombuffer(
            raw, dtype=dtype, count=int(np.prod(shape)), offset=offset
        )
        offset += array.nbytes
        return array.astype(np.float32).reshape(shape)

    layers = []
    channels = 3
    for index, size in enumerate(
        (
            16,
            16,
            32,
            32,
            64,
            64,
            64,
            64,
            128,
            128,
            128,
            128,
            256,
            256,
            256,
            256,
            256,
            256,
            256,
            256,
            256,
            256,
            256,
            256,
            512,
            512,
            512,
            1001,
        )
    ):
        bias = tensor("<f4", size)
        depthwise = index % 2 and index < 27
        side = 3 if index == 0 or depthwise else 1
        shape = (1 if depthwise else size, side, side, channels)
        if index < 12:
            kernel = tensor("<f2", *shape)
        else:
            scale = tensor("<f4", size)
            kernel = tensor("i1", *shape) * (
                scale if depthwise else scale[:, None, None, None]
            )
        layers.append((kernel, bias))
        channels = size
    if offset != len(raw):
        raise RuntimeError("Invalid vehicle model")
    return tuple(layers)


def _network(x, layers):
    """Use explicit contractions to keep inference bounded on a Pi CPU."""
    for i, (k, b) in enumerate(layers):
        if i == 27:
            x = x.mean((0, 1))
            y = np.einsum("c,kc->k", x, k[:, 0, 0, :]) + b
            probs = np.exp(y - y.max())
            return probs / probs.sum(), x
        if i % 2 == 0 and i:
            a = np.einsum("hwc,kc->hwk", x, k[:, 0, 0, :])
        else:
            stride = 2 if i in (0, 3, 7, 11, 23) else 1
            z = np.pad(x, ((2 - stride, 1), (2 - stride, 1), (0, 0)))
            h = x.shape[0] // stride
            a = np.zeros((h, h, len(b)), np.float32)
            for r in range(3):
                for c in range(3):
                    p = z[r : r + h * stride : stride, c : c + h * stride : stride]
                    if i == 0:
                        a += np.einsum("hwc,kc->hwk", p, k[:, r, c, :])
                    else:
                        a += p * k[0, r, c, :]
        x = np.clip(a + b, 0, 6)
    raise ValueError("Incomplete vehicle model")


def features(crop, *, retry_shadows=False):
    """Classify independently of registered text, retaining pooled appearance."""
    with crop.resize((160, 160)) as thumb:
        pixels = np.asarray(thumb, dtype=np.float32)
    layers = _layers()
    scores, pooled = _network(pixels / 127.5 - 1, layers)
    if (
        scores.argmax() not in _CARS
        or not np.all(np.isfinite(scores))
        or not np.all(np.isfinite(pooled))
    ):
        raise ValueError("Vehicle unclear")
    confidence = scores[_CARS].sum()
    if confidence < 0.42:
        # A dark car under cover can rank first with weak confidence. Retry
        # once on the same crop, never on another object or a wider scene.
        if not retry_shadows or confidence < 0.25:
            raise ValueError("Vehicle unclear")
        middle, high = np.percentile(pixels, (50, 95))
        if middle > 70 or high > 160 or high - middle < 40:
            raise ValueError("Vehicle unclear")
        contrast = np.clip((pixels - min(30.0, float(middle))) * 2, 0, 255)
        retry, _ = _network(contrast / 127.5 - 1, layers)
        if (
            not np.all(np.isfinite(retry))
            or retry.argmax() not in _CARS
            or retry[_CARS].sum() < 0.42
        ):
            raise ValueError("Vehicle unclear")
    # Keep the original embedding comparable to existing registrations.
    return np.rint(pooled * (255 / 6)).clip(0, 255).astype(np.uint8)
