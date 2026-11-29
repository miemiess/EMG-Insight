"""Streaming filters and EMG metrics for the viewer.

The band-pass uses the same design as emginsight.common.signal.bandpass (4th-order
Butterworth, causal SOS), applied chunk by chunk with persistent state so the live view
matches what the offline analysis will see. MDF/MNF use the 20-450 Hz band, as in the
fatigue features.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

EMG_BAND = (20.0, 450.0)
MAINS_HZ = 50.0


def design_sos(fs: float, band=EMG_BAND, notch: bool = True) -> np.ndarray:
    hi = min(band[1], 0.45 * fs)
    sos = signal.butter(4, (band[0], hi), btype="bandpass", fs=fs, output="sos")
    if notch:
        f = MAINS_HZ
        while f < hi:
            b, a = signal.iirnotch(f, Q=30.0, fs=fs)
            sos = np.vstack([sos, signal.tf2sos(b, a)])
            f += MAINS_HZ
    return sos


class StreamFilter:
    """Causal SOS filter over several channels that keeps its state between chunks."""

    def __init__(self, sos: np.ndarray, channels: int) -> None:
        self.sos = sos
        self.channels = channels
        self.reset()

    def reset(self) -> None:
        self._zi = None

    def process(self, x: np.ndarray) -> np.ndarray:
        """x: shape (n, channels). Returns the filtered chunk."""
        if len(x) == 0:
            return x
        if self._zi is None:
            # start from the steady state of the first sample to avoid a large step transient
            zi1 = signal.sosfilt_zi(self.sos)
            self._zi = zi1[:, :, None] * x[0][None, None, :]
        y, self._zi = signal.sosfilt(self.sos, x, axis=0, zi=self._zi)
        return y


def rms(x: np.ndarray) -> np.ndarray:
    return np.sqrt(np.nanmean(np.square(x), axis=0))


def spectrum(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """Welch PSD per channel. x: (n, channels). Returns f, psd (len(f), channels)."""
    nper = int(min(len(x), max(64, 2 ** int(np.log2(max(fs / 4, 64))))))
    f, p = signal.welch(np.nan_to_num(x), fs=fs, nperseg=nper, axis=0)
    return f, p


def mean_median_frequency(f: np.ndarray, p: np.ndarray, band=EMG_BAND) -> tuple[np.ndarray, np.ndarray]:
    """MNF and MDF per channel within band."""
    m = (f >= band[0]) & (f <= band[1])
    f, p = f[m], p[m]
    total = p.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mnf = (f[:, None] * p).sum(axis=0) / total
        cum = np.cumsum(p, axis=0)
        idx = np.argmax(cum >= total / 2, axis=0)
    mdf = f[idx]
    mdf = np.where(total > 0, mdf, np.nan)
    return mnf, mdf
