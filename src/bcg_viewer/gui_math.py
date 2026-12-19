"""Small numeric helpers shared by the window and the text report."""
import numpy as np


def device_rate(t: np.ndarray, seconds: float = 4.0) -> float:
    """Sample rate from the device's own timestamps (unaffected by USB/Wi-Fi bursts)."""
    if t.size < 2:
        return 0.0
    recent = t[t > t[-1] - seconds]
    span = recent[-1] - recent[0]
    return (recent.size - 1) / span if span > 0 else 0.0
