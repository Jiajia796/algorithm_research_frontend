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
