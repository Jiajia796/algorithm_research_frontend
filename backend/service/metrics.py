"""实验评价指标统计模块 (分工 B) — 100% 适配 A 的 ExtractResult / PayloadBlockResult

指标口径：
- BER_synced : 仅在同步通过块 (block.sync_ok == True) 内按 32-bit 载荷计算；valid_blocks == 0 时为 None (N/A)
- SyncRate   : valid_blocks / total_blocks
- Coverage   : (valid_blocks > 0 时有效提取载荷位数 / 期望位数)，无有效块时为 0.0
- exact_match: extracted.ok 且 payload_hex 与原始 ID 完全一致
- SNR_dB     : 辅助音质指标（不冒充论文 ODG）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .engine_adapter import ExtractResult, hex_to_bits


@dataclass
class MetricsResult:
    ber_synced: float | None
    sync_success_rate: float
    coverage: float
    exact_match: bool
    valid_blocks: int
    total_blocks: int
    frames_tested: int
    snr_db: float | None
    time_s: float
    failure_reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def compute_snr_db(clean_audio: np.ndarray, marked_audio: np.ndarray) -> float | None:
    c = np.asarray(clean_audio, dtype=np.float64)
    m = np.asarray(marked_audio, dtype=np.float64)
    if c.shape != m.shape or c.size == 0:
        return None
    sig_power = float(np.sum(c ** 2))
    noise_power = float(np.sum((c - m) ** 2))
    if sig_power <= 1e-15:
        return None
    if noise_power <= 1e-15:
        return float("inf")
    return float(10.0 * np.log10(sig_power / noise_power))


def evaluate_run(
    original_payload_hex: str,
    extracted: ExtractResult,
    clean_audio: np.ndarray,
    marked_audio: np.ndarray,
    seconds: float,
) -> MetricsResult:
    orig_hex = original_payload_hex.strip().upper()
    orig_bits = hex_to_bits(orig_hex, 32)
    expected_bits = int(orig_bits.size)

    meta = extracted.metadata or {}
    total_blocks = int(meta.get("total_blocks") or len(extracted.blocks) or 0)
    synced_blocks = [b for b in extracted.blocks if getattr(b, "sync_ok", False)]
    valid_blocks = len(synced_blocks)
    sync_rate = (valid_blocks / float(total_blocks)) if total_blocks > 0 else 0.0
    frames_tested = int(meta.get("extracted_bits") or 0)
    snr_db = compute_snr_db(clean_audio, marked_audio)

    if valid_blocks == 0:
        return MetricsResult(
            ber_synced=None,  # N/A，严禁写成 0.0
            sync_success_rate=sync_rate,
            coverage=0.0,
            exact_match=False,
            valid_blocks=0,
            total_blocks=total_blocks,
            frames_tested=frames_tested,
            snr_db=snr_db,
            time_s=float(seconds),
            failure_reason=extracted.error_code or "NO_VALID_SYNC",
            details={"expected_hex": orig_hex, "recovered_hex": extracted.payload_hex},
        )

    # 在所有同步通过的块上累计计算载荷 BER_synced
    wrong_bits = 0
    total_compared_bits = 0
    for blk in synced_blocks:
        blk_bits = getattr(blk, "payload_bits", None)
        if blk_bits is None and getattr(blk, "payload_hex", None):
            blk_arr = hex_to_bits(blk.payload_hex, expected_bits)
        else:
            blk_arr = np.asarray(blk_bits, dtype=np.uint8).ravel()
        n = min(expected_bits, blk_arr.size)
        wrong_bits += int(np.sum(orig_bits[:n] != blk_arr[:n]))
        total_compared_bits += n

    ber_synced = (wrong_bits / float(total_compared_bits)) if total_compared_bits > 0 else None
    total_expected_bits = total_blocks * expected_bits
    coverage = min(1.0, total_compared_bits / float(total_expected_bits)) if total_expected_bits > 0 else 0.0
    exact_match = bool(extracted.ok and extracted.payload_hex == orig_hex)

    failure_reason = None
    if not exact_match:
        failure_reason = extracted.error_code or "PAYLOAD_MISMATCH"

    return MetricsResult(
        ber_synced=ber_synced,
        sync_success_rate=sync_rate,
        coverage=coverage,
        exact_match=exact_match,
        valid_blocks=valid_blocks,
        total_blocks=total_blocks,
        frames_tested=frames_tested,
        snr_db=snr_db,
        time_s=float(seconds),
        failure_reason=failure_reason,
        details={
            "expected_hex": orig_hex,
            "recovered_hex": extracted.payload_hex,
            "wrong_bits_across_synced_blocks": wrong_bits,
            "compared_bits_across_synced_blocks": total_compared_bits,
        },
    )
