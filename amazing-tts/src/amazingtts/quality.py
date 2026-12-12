"""Optional PCM checks performed before publishing a new edition."""

import wave
from pathlib import Path


def inspect_clip(path: Path, *, spoken_text: str | None = None, speech_rate: float = 1.0) -> list[str]:
    import numpy as np

    total = clipped = quiet = longest = peak = 0
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        while data := wav.readframes(rate):
            samples = np.abs(np.frombuffer(data, dtype="<i2").astype(np.int32))
            total += samples.size
            peak = max(peak, int(samples.max()))
            clipped += int(np.count_nonzero(samples >= 32767))
            # Check consecutive 10 ms windows, carrying silence across blocks.
            width = max(1, rate // 100)
            for level in np.maximum.reduceat(samples, np.arange(0, samples.size, width)):
                quiet = quiet + width if level < 104 else 0
                longest = max(longest, quiet)
    if peak < 104:
        raise ValueError(f"Silent or nearly silent WAV: {path.name}")
    warnings = []
    if clipped / total >= 0.001:
        warnings.append("possible clipping")
    if longest >= 2 * rate:
        warnings.append("silence of at least two seconds")
    if spoken_text is not None:
        # Only flag gross outliers. Leave room for pauses, spelled-out acronyms,
        # numbers, and long words in otherwise short utterances.
        words = len(spoken_text.split())
        normalized_seconds = total / rate * speech_rate
        if normalized_seconds < max(0.04, words / 15 if words >= 6 else 0):
            warnings.append("abnormally short speech")
        if normalized_seconds > 5 + max(2.5 * words, 0.35 * len(spoken_text)):
            warnings.append("abnormally long speech")
    return warnings
