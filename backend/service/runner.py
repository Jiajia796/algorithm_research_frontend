"""E1–E3 批量攻击实验运行器与图表导出 (分工 B) — 直接调用 A 的真实引擎"""
from __future__ import annotations

import csv
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import time
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .attacks import AttackSpec, apply_attack
from .audio_io import compute_file_sha256, read_stereo_wav, write_stereo_wav
from .engine_adapter import (
    WatermarkConfig,
    embed_audio,
    extract_audio,
    make_config,
    make_reframe_context,
)
from .metrics import evaluate_run

DEFAULT_ATTACK_SUITE: list[AttackSpec] = [
    AttackSpec("none", {}, seed=42),
    AttackSpec("awgn", {"snr_db": 20.0}, seed=42),
    AttackSpec("awgn", {"snr_db": 10.0}, seed=42),
    AttackSpec("amp_scale", {"factor": 0.8}, seed=42),
    AttackSpec("lpf", {"cutoff_hz": 4000.0, "order": 6}, seed=42),
    AttackSpec("jitter", {"ratio": 0.01}, seed=42),
    AttackSpec("jitter", {"ratio": 0.05}, seed=42),
    AttackSpec("fourier_resample", {"scale_percent": 90.0}, seed=42),
    AttackSpec("fourier_resample", {"scale_percent": 110.0}, seed=42),
    AttackSpec("time_scale", {"scale_percent": 90.0}, seed=42),
    AttackSpec("time_scale", {"scale_percent": 110.0}, seed=42),
    AttackSpec("pitch_scale", {"scale_percent": 90.0}, seed=42),
    AttackSpec("pitch_scale", {"scale_percent": 110.0}, seed=42),
]


def _attack_label(spec: AttackSpec) -> str:
    if not spec.params:
        return spec.name
    p = ",".join(f"{k}={v}" for k, v in sorted(spec.params.items()))
    return f"{spec.name}({p})"


def run_experiment_suite(
    wav_paths: list[Path],
    output_dir: Path,
    cfg: WatermarkConfig | None = None,
    payload_hex: str = "A1B2C3D4",
    attacks: list[AttackSpec] | None = None,
    reframe_modes: tuple[bool, ...] = (False, True),
) -> dict[str, Any]:
    """对多段合法双声道 WAV 执行 E1–E3 批量实验，对比固定分帧 (False) 与受控重分帧 (True)。"""
    cfg = cfg or make_config()
    attacks = attacks or DEFAULT_ATTACK_SUITE
    output_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    full_logs: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for wav_path in wav_paths:
            clean_audio, sr = read_stereo_wav(wav_path)
            sha256 = compute_file_sha256(wav_path)
            orig_sample_count = int(clean_audio.shape[0])

            t0 = time.perf_counter()
            embed_res = embed_audio(clean_audio, sr, payload_hex, cfg)
            embed_time = time.perf_counter() - t0
            if not embed_res.ok or embed_res.audio is None:
                rows.append({
                    "audio_file": wav_path.name,
                    "attack": "EMBED_STAGE",
                    "mode": "embed",
                    "ber_synced": "N/A",
                    "sync_rate": 0.0,
                    "coverage": 0.0,
                    "exact_match": False,
                    "snr_db": "N/A",
                    "time_s": round(embed_time, 4),
                    "failure_reason": f"{embed_res.error_code}: {embed_res.message}",
                })
                continue

            # 强制模拟真实磁盘 PCM16 保存与回读
            marked_wav = tmp / f"{wav_path.stem}_marked.wav"
            write_stats = write_stereo_wav(marked_wav, embed_res.audio, sr, allow_clip=True)
            reloaded_marked, sr2 = read_stereo_wav(marked_wav)

            for spec in attacks:
                label = _attack_label(spec)
                try:
                    atk_res = apply_attack(reloaded_marked, sr2, spec)
                except Exception as exc:
                    for use_reframe in reframe_modes:
                        rows.append({
                            "audio_file": wav_path.name,
                            "attack": label,
                            "mode": "controlled_reframe" if use_reframe else "fixed",
                            "ber_synced": "N/A",
                            "sync_rate": 0.0,
                            "coverage": 0.0,
                            "exact_match": False,
                            "snr_db": "N/A",
                            "time_s": round(embed_time, 4),
                            "failure_reason": f"ATTACK_ERROR: {exc}",
                        })
                    continue

                for use_reframe in reframe_modes:
                    reframe_ctx = make_reframe_context(original_sample_count=orig_sample_count) if use_reframe else None
                    t1 = time.perf_counter()
                    ext_res = extract_audio(atk_res.audio, atk_res.sample_rate, cfg, reframe=reframe_ctx)
                    ext_time = time.perf_counter() - t1

                    metrics = evaluate_run(
                        original_payload_hex=payload_hex,
                        extracted=ext_res,
                        clean_audio=clean_audio,
                        marked_audio=reloaded_marked,
                        seconds=embed_time + ext_time,
                    )
                    mode_name = "controlled_reframe" if use_reframe else "fixed"
                    rows.append({
                        "audio_file": wav_path.name,
                        "attack": label,
                        "mode": mode_name,
                        "ber_synced": "N/A" if metrics.ber_synced is None else round(metrics.ber_synced, 6),
                        "sync_rate": round(metrics.sync_success_rate, 6),
                        "coverage": round(metrics.coverage, 6),
                        "exact_match": metrics.exact_match,
                        "snr_db": "N/A" if metrics.snr_db is None else round(metrics.snr_db, 3),
                        "time_s": round(metrics.time_s, 4),
                        "failure_reason": metrics.failure_reason or "",
                    })
                    full_logs.append({
                        "input_file": wav_path.name,
                        "input_sha256": sha256,
                        "orig_sample_count": orig_sample_count,
                        "write_stats": write_stats,
                        "mode": mode_name,
                        "attack_metadata": atk_res.metadata,
                        "extract_ok": ext_res.ok,
                        "extract_error_code": ext_res.error_code,
                        "extracted_hex": ext_res.payload_hex,
                        "metrics": asdict(metrics),
                    })

    csv_path = output_dir / "experiment_results.csv"
    if rows:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    json_path = output_dir / "experiment_logs.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(full_logs, f, ensure_ascii=False, indent=2, default=str)

    chart_path = output_dir / "summary_chart.png"
    _plot_comparison(rows, chart_path)

    return {
        "csv_path": str(csv_path),
        "json_path": str(json_path),
        "chart_path": str(chart_path),
        "total_runs": len(rows),
    }


def _plot_comparison(rows: list[dict[str, Any]], chart_path: Path) -> None:
    valid_rows = [r for r in rows if r["mode"] in ("fixed", "controlled_reframe")]
    if not valid_rows:
        return
    attack_order: list[str] = []
    for r in valid_rows:
        if r["attack"] not in attack_order:
            attack_order.append(r["attack"])

    fixed_sync, reframe_sync = [], []
    for atk in attack_order:
        f_sub = [r["sync_rate"] for r in valid_rows if r["attack"] == atk and r["mode"] == "fixed"]
        c_sub = [r["sync_rate"] for r in valid_rows if r["attack"] == atk and r["mode"] == "controlled_reframe"]
        fixed_sync.append(float(np.mean(f_sub)) if f_sub else 0.0)
        reframe_sync.append(float(np.mean(c_sub)) if c_sub else 0.0)

    x = np.arange(len(attack_order))
    w = 0.38
    fig, ax = plt.subplots(figsize=(12, 4.8))
    ax.bar(x - w / 2, fixed_sync, width=w, label="Fixed Framing", color="#94a3b8")
    ax.bar(x + w / 2, reframe_sync, width=w, label="Controlled Reframe", color="#2563eb")
    ax.set_ylim(0, 1.1)
    ax.set_ylabel("Sync Success Rate")
    ax.set_title("LCBC Audio Watermark: Fixed vs Controlled Reframe SyncRate")
    ax.set_xticks(x)
    ax.set_xticklabels(attack_order, rotation=35, ha="right", fontsize=8)
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(chart_path, dpi=150)
    plt.close(fig)
