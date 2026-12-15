# LCBC audio watermark core — stage A

Reproduction of Zong et al., “Desynchronization-attack-resilient audio watermarking mechanism for stereo signals using the linear correlation between channels”, World Wide Web 25, 357–379 (2022), DOI 10.1007/s11280-021-00897-0.

This development milestone contains the core algorithms and local demos. The team submission branch and final course PR will integrate the remaining components separately.

## Implementation

`paper_dct.py` implements equations (3)–(4): DC weight 1/sqrt(L), AC weight 2/sqrt(L). It scales orthonormal SciPy AC coefficients by sqrt(2), and removes that scaling before the inverse. `dct_demo.py` retains the historical orthonormal example. LCBC, both embedding algorithms and extraction use the paper transform.

`watermark_codec.py` implements PN XOR, identical double synchronization codes and repeated complete blocks. Current demo settings are 8+8+8 bits, PN seed 2026, 10 bps, gamma 0.136, T0 0.99, T1 0.80 and alpha step 0.1. Synchronization lengths and PN seed are engineering settings. Planned parameter unification is pending.

## Local execution and dependencies

Python dependencies are NumPy, SciPy and SoundFile; `analyze_audio.py` additionally uses Matplotlib. A pinned environment manifest is pending. From the repository root, run `python backend/watermark/watermark_full_demo.py` in an environment with these dependencies.

Audio demos require a locally supplied `backend/data/test.wav`. That audio is intentionally excluded from Git. Generated files and the pre-change source backup ZIP under `backend/output/` are also excluded. A clone alone does not contain everything required to run the audio demos. Use legally authorized stereo WAV input; the roundtrip demo requires 44100 Hz.

## Recorded validation

The existing local test audio was stereo, 44100 Hz, 563712 samples per channel. Full-signal DCT/IDCT maximum absolute errors were 2.4980e-16 (left) and 1.9429e-16 (right). Five 24-bit blocks (120 bits total) were embedded, saved as PCM16, read again and extracted with 0/120 bit errors, 5/5 synchronization checks and 5/5 correct payloads. Input peak was 0.246429443359375; readback peak was 0.24517822265625. The pre-save peak guard passed; its exact value was not logged.

These results apply only to that local audio, without attacks and with known frame length and alignment. Automatic synchronization for unknown boundaries and desynchronization robustness remain unverified. Attack evaluation, API, frontend and deployment are outside this milestone.


## A6-1 configuration and capacity

`config.py` provides frozen `WatermarkConfig` and `CapacityInfo` dataclasses. Algorithm defaults are 10 bps, gamma 0.136, t0 0.99, t1 0.80, alpha_step 0.10, pn_seed 42, sync_code `1101010110100011` and payload_bits 32. The sync code is used twice, giving a 64-bit block. These are engineering defaults. Existing audio demos retain their earlier settings until A6-2 integration.

Derived interfaces are `sync_length`, `block_length`, `decision_threshold`, `frame_length(sample_rate)` and `coefficient_count(sample_rate)`. The first release accepts 44100 Hz and 10/20 bps. Paths, channels and PCM metadata remain outside algorithm configuration. Positive integer payload lengths are supported, with 32 as the formal default; no hex conversion is implemented here.

`calculate_capacity(sample_count, sample_rate, config)` takes samples per channel and returns complete-block capacity. If no block fits, it raises `InsufficientCapacityError`; the computed `CapacityInfo` is available as `exception.capacity`, including zero repeats and the unused frames. Partial frames are recorded separately as `tail_samples`.

PN generation explicitly uses `Generator(PCG64(seed)).integers(0, 2, size=length, dtype=uint8)` with a fresh local generator each time. Reference outputs were captured before the change from `default_rng` in NumPy 2.5.4. The 64-bit seed-42 reference is `1010110111110000001010111100011111101000101110110001001101111101`. Tests also retain seed-2026 references and the old encrypted 24-bit block. PCG64 selection alone does not guarantee permanent cross-version compatibility of the higher-level integer sampler; record the NumPy version and check the fixed vectors when upgrading.

Run A6-1 checks from the repository root with `python -B -m unittest discover -s backend/watermark/tests -v`. They require the existing Python dependencies, and do not read or write audio files.


## A6-2 copyright information protocol

`payload.py` accepts exactly eight ASCII hexadecimal digits without a `0x` prefix. It preserves leading zeros, accepts either case, and returns uppercase IDs. Bits are MSB-first and conversion/build/XOR functions return independent one-dimensional NumPy uint8 arrays. This protocol requires `config.payload_bits == 32`.

The plaintext block is `Q = Q1 || Q2 || Q3`: two copies of the configured 16-bit synchronization string followed by the 32-bit copyright ID, totaling 64 bits. It is transformed to `W = Q XOR P` using the existing `watermark_codec.generate_pn(64, config.pn_seed)`. The repeated stream consists of identical copies of W, with one PN generation during construction. This is the paper's PN XOR operation, with no claim of modern cryptographic security.

The paper specifies identical double synchronization codes, PN XOR and repeated copyright blocks. The 16-bit code `1101010110100011`, 32-bit hexadecimal ID, MSB-first convention and seed 42 are this project's engineering choices.

`decode_payload_block` returns a frozen `PayloadBlockResult` with `sync_ok`, `payload_bits`, `payload_hex` and `reason`. Successful payload bits are an immutable tuple. A mismatch between the two decrypted synchronization copies returns `False`, `None`, `None`, `"sync_mismatch"`. Following the paper, the test compares the two copies with each other. It does not require equality with the originally configured code. Payload integrity is not established by that equality alone.

`decode_repeated_watermark` returns a frozen `RepeatedWatermarkResult`. Its `blocks` tuple preserves each decoded ID or failure in input order. It also reports `total_blocks`, `valid_blocks`, `invalid_blocks`, `trailing_bits` (a count) and `sync_success_rate`. Incomplete trailing bits are validated but not decoded as a block. With zero complete blocks, the rate is `None`. No voting or ID merging is performed.

Example, with `backend/watermark` on the Python import path:

```python
from config import WatermarkConfig
from payload import payload_hex_to_bits, build_repeated_watermark, decode_repeated_watermark

cfg = WatermarkConfig()
bits = payload_hex_to_bits("a1b2c3d4", cfg)
# 10100001101100101100001111010100
stream = build_repeated_watermark("a1b2c3d4", 2, cfg)
result = decode_repeated_watermark(stream, cfg)
assert len(stream) == 128
assert result.total_blocks == result.valid_blocks == 2
assert result.invalid_blocks == result.trailing_bits == 0
assert result.sync_success_rate == 1.0
assert tuple(block.payload_hex for block in result.blocks) == ("A1B2C3D4", "A1B2C3D4")
```

Run the same unittest discovery command documented above for both A6-1 and A6-2 checks. This stage handles information blocks only; audio demos retain their previous parameters and entry points.


## Unified in-memory embedding engine

`engine.embed_watermark(audio, sample_rate, payload_hex, config)` accepts a finite float64 NumPy array shaped `(samples, 2)`, sample_rate 44100, an eight-digit hexadecimal ID and `WatermarkConfig`. It returns a frozen `EmbedResult` with `ok`, `audio`, `error_code`, `message` and `metadata`. The returned successful audio is a new float64 array of the original shape. Result audio and metadata remain mutable objects owned by the caller.

The engine reuses `calculate_capacity` and `build_repeated_watermark`. Capacity uses samples per channel: `N = sample_count // L`, `K = N // block_length`, `embedded_bits = K * block_length`. Only the first `embedded_bits` frames are modified. Unused complete frames and partial tail samples are preserved exactly. For 563712 samples at 10 bps, L=4410, M=599, N=127, K=1, embedded_bits=64, unused_frames=63 and tail_samples=3642. These are capacity calculations, not a new audio validation result.

Each bit dispatches a copied time-domain stereo frame to the existing algorithm: bit 0 calls `embed_bit_zero(..., gamma=cfg.gamma, T0=cfg.t0, delta_alpha=cfg.alpha_step)` and bit 1 calls `embed_bit_one(..., gamma=cfg.gamma, T1=cfg.t1)`. Those functions already perform paper DCT, first-M coefficient modification, complete-coefficient restoration and matching IDCT. The engine checks LCBC before/after and the final threshold, allowing the existing demo's 1e-9 roundoff tolerance.

Metadata records sample rate, canonical uppercase payload, configuration, capacity, zero/one bit counts, successful/failed/unattempted frames, input/output peaks and per-frame diagnostics. Bit counts and `embedded_bits` describe the planned stream; on failure `successful_frames` gives the completed work. Frame indices are zero-based. Diagnostics include LCBC values, success and failure reason, returned alpha for Algorithm 1, and swap_count for Algorithm 2. Algorithm 1 does not expose its iteration count, so no estimated count is reported.

Invalid inputs return `INVALID_ARGUMENT`; insufficient capacity returns `INSUFFICIENT_CAPACITY`; invalid generated streams return `WATERMARK_BUILD_FAILED`; a frame exception, invalid algorithm output, nonfinite LCBC or unmet threshold returns `EMBEDDING_FAILED`. Every failure returns `audio=None`. The first failed frame stops processing and retains its exception type and message. Remaining planned frames are counted as unattempted. Output peak is `None` on failure because partial audio is withheld. Samples are never resampled, clipped or normalized. Peaks above one are reported as floating-point values; PCM export is outside this engine.

Legacy algorithm debug prints are suppressed using the existing demo's `redirect_stdout` approach. This process-wide redirection is intended for sequential local calls; concurrent service use needs a logging approach in a later integration stage.

The unittest discovery command above runs all protocol and engine checks. Engine tests use mocks for dispatch, threshold, statistics, remainder preservation and failure handling. They establish unit behavior only. Real WAV embedding/save/read/extract validation for this engine remains pending A9. This stage adds no extraction engine or audio file I/O.
