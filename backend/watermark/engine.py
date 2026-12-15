"""In-memory embedding orchestration over the existing paper algorithms."""

from contextlib import redirect_stdout
from dataclasses import asdict, dataclass
from io import StringIO

import numpy as np

from config import WatermarkConfig, InsufficientCapacityError, calculate_capacity
from embed_zero_demo import embed_bit_zero
from embed_one_demo import embed_bit_one
from lcbc import calculate_lcbc
from payload import payload_hex_to_bits, build_repeated_watermark


@dataclass(frozen=True)
class EmbedResult:
    ok: bool
    audio: np.ndarray | None
    error_code: str | None
    message: str
    metadata: dict


def embed_watermark(audio, sample_rate, payload_hex, config):
    """Embed complete repeated blocks; every failure returns audio=None.

    Accept only finite float64 arrays shaped (samples, 2). Existing single-frame
    functions own DCT, coefficient modification and IDCT. The caller's array is
    never passed to them directly. Threshold checks allow 1e-9 roundoff, as in
    the existing full demo. Frame indices are zero-based.
    """
    metadata = {
        "successful_frames": 0,
        "failed_frames": 0,
        "per_frame_diagnostics": [],
        "peak_before": None,
        "peak_after": None,
    }
    try:
        if not isinstance(config, WatermarkConfig):
            raise ValueError("config must be a WatermarkConfig")
        metadata.update(asdict(config))
        if not isinstance(audio, np.ndarray):
            raise ValueError("audio must be a NumPy ndarray")
        if audio.ndim != 2 or audio.shape[1] != 2 or audio.shape[0] == 0:
            raise ValueError("audio must be nonempty with shape (samples, 2)")
        if audio.dtype != np.dtype(np.float64):
            raise ValueError("audio dtype must be float64")
        if not np.all(np.isfinite(audio)):
            raise ValueError("audio must contain only finite samples")
        length = config.frame_length(sample_rate)
        if sample_rate % config.embed_rate_bps != 0:
            raise ValueError("sample_rate must be divisible by embed_rate_bps")
        coefficient_count = config.coefficient_count(sample_rate)
        payload_hex_to_bits(payload_hex, config)
        metadata.update(
            sample_rate=sample_rate,
            payload_hex=payload_hex.upper(),
            coefficient_count=coefficient_count,
            peak_before=float(np.max(np.abs(audio))),
        )
        capacity = calculate_capacity(len(audio), sample_rate, config)
    except InsufficientCapacityError as exc:
        metadata.update(asdict(exc.capacity))
        metadata["unattempted_frames"] = 0
        return EmbedResult(False, None, "INSUFFICIENT_CAPACITY", str(exc), metadata)
    except (TypeError, ValueError) as exc:
        return EmbedResult(False, None, "INVALID_ARGUMENT", str(exc), metadata)

    metadata.update(asdict(capacity))
    metadata["unattempted_frames"] = capacity.embedded_bits
    try:
        bits = build_repeated_watermark(payload_hex, capacity.repeat_count, config)
        if (not isinstance(bits, np.ndarray) or bits.ndim != 1
                or bits.size != capacity.embedded_bits or bits.dtype != np.uint8
                or not np.all((bits == 0) | (bits == 1))):
            raise ValueError("generated watermark must match embedded_bits and contain uint8 binary values")
    except Exception as exc:
        return EmbedResult(False, None, "WATERMARK_BUILD_FAILED", f"{type(exc).__name__}: {exc}", metadata)

    metadata["bit_zero_count"] = int(np.count_nonzero(bits == 0))
    metadata["bit_one_count"] = int(np.count_nonzero(bits == 1))
    marked = audio.copy()
    for index, value in enumerate(bits):
        bit = int(value)
        start, end = index * length, (index + 1) * length
        left = marked[start:end, 0].copy()
        right = marked[start:end, 1].copy()
        diagnostic = {
            "frame_index": index,
            "embedded_bit": bit,
            "rho_before": None,
            "rho_after": None,
            "alpha": None,
            "swap_count": None,
            "success": False,
            "failure_reason": None,
        }
        metadata["unattempted_frames"] -= 1
        try:
            rho_before = float(calculate_lcbc(left, right, config.gamma))
            diagnostic["rho_before"] = rho_before
            if not np.isfinite(rho_before):
                raise ValueError("LCBC before embedding is not finite")
            # Match the existing demo's suppression of legacy per-step prints.
            with redirect_stdout(StringIO()):
                if bit == 0:
                    new_left, new_right, alpha = embed_bit_zero(
                        left, right, gamma=config.gamma,
                        T0=config.t0, delta_alpha=config.alpha_step,
                    )
                    diagnostic["alpha"] = float(alpha)
                else:
                    new_left, new_right, swaps = embed_bit_one(
                        left, right, gamma=config.gamma, T1=config.t1,
                    )
                    diagnostic["swap_count"] = int(swaps)
            for channel in (new_left, new_right):
                if (not isinstance(channel, np.ndarray) or channel.shape != (length,)
                        or channel.dtype != np.float64 or not np.all(np.isfinite(channel))):
                    raise ValueError("algorithm output must be finite float64 arrays of frame length")
            rho_after = float(calculate_lcbc(new_left, new_right, config.gamma))
            diagnostic["rho_after"] = rho_after
            if not np.isfinite(rho_after):
                raise ValueError("LCBC after embedding is not finite")
            if (bit == 0 and rho_after < config.t0 - 1e-9
                    or bit == 1 and rho_after > config.t1 + 1e-9):
                raise RuntimeError(f"embedding threshold not met: bit={bit}, rho={rho_after}")
            marked[start:end, 0] = new_left
            marked[start:end, 1] = new_right
            diagnostic["success"] = True
            metadata["successful_frames"] += 1
        except Exception as exc:
            diagnostic["failure_reason"] = f"{type(exc).__name__}: {exc}"
            metadata["failed_frames"] += 1
            metadata["per_frame_diagnostics"].append(diagnostic)
            return EmbedResult(
                False, None, "EMBEDDING_FAILED",
                f"Frame {index} failed: {diagnostic['failure_reason']}", metadata,
            )
        metadata["per_frame_diagnostics"].append(diagnostic)

    metadata["peak_after"] = float(np.max(np.abs(marked)))
    return EmbedResult(True, marked, None, "Watermark embedding completed", metadata)
