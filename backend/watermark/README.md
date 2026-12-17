# 双声道 LCBC 音频水印核心算法

复现 Zong 等人的论文《Desynchronization-attack-resilient audio watermarking mechanism for stereo signals using the linear correlation between channels》，World Wide Web 25, 357–379 (2022)，DOI 10.1007/s11280-021-00897-0。

A 部分提供版权信息嵌入、独立提取、PN 加扰、双同步码校验、重复块和执行诊断。使用论文公式 (4) 的 DCT 权重及配套逆变换。目前正式引擎完成了一段真实 WAV 的无攻击、固定帧对齐闭环验证。

## 获取代码

首次获取本组 Fork 的算法开发分支，可在工作目录执行：

```powershell
git clone --branch feature/watermark https://github.com/Jiajia796/algorithm_research_frontend.git
cd algorithm_research_frontend
```

已有克隆时，先运行 `git status` 检查本地工作。保留自己的修改，再按小组分支约定获取 `origin/feature/watermark`。不要通过覆盖文件或强制重置获取算法。这是 A 部分开发分支，最终课程提交仍由小组成果分支向老师 main 创建统一 PR。

## 目录与调用入口

| 文件 | 职责 |
| --- | --- |
| `config.py` | 不可变配置、L/M 派生、完整块容量与容量不足异常 |
| `paper_dct.py` | 论文 DCT/IDCT，直流 1/√L、非直流 2/√L |
| `lcbc.py` | 前 M 个系数的 Pearson 相关系数 |
| `embed_zero_demo.py` | Algorithm 1，内部完成 DCT、系数修改和 IDCT |
| `embed_one_demo.py` | Algorithm 2，内部完成 DCT、交替交换和 IDCT |
| `watermark_codec.py` | 冻结的 PCG64 PN 接口和旧版编解码兼容接口 |
| `payload.py` | 32-bit hex 编解码、64-bit 块、PN XOR、逐块同步校验 |
| `engine.py` | B 部分应调用的正式数组嵌入与提取入口 |
| `framing.py` | 显式原始长度/比例上下文、绝对边界映射和分帧计划 |
| `tests/test_*.py` | 配置、协议、嵌入和提取单元测试 |
| `tests/validate_engine_a9_wav.py` | 手动执行的单段真实 WAV 验证 |

`dct_demo.py` 保留历史正交 DCT 示例。旧 `watermark_full_demo.py` 使用 8+8+8 bit 和 seed=2026；正式引擎使用下述新配置。队友直接调用 engine，无需自行拼接单帧算法。

## 环境与正确导入

源码使用 Python 3.10+ 类型语法。实际验证环境为 Windows、Python 3.12.0rc2、NumPy 2.5.4、SciPy 1.18.1、SoundFile 0.14.0。其他环境需运行下面的测试确认兼容性。仓库当前没有 Python requirements.txt、pyproject.toml 或依赖锁文件。

数组运算使用 NumPy 和 SciPy。当前 engine 导入的底层演示模块以及 codec 也导入 SoundFile，因此数组接口的当前导入链同样需要 SoundFile。真实 WAV 验证脚本使用 SoundFile 读写文件。Matplotlib 仅用于旧 `analyze_audio.py`，正式引擎和核心单元测试不需要它。

首次建立环境时，可使用合适的已安装 Python 创建虚拟环境并安装本次验证的依赖版本。以下命令供新环境使用，已有环境可直接使用：

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install numpy==2.5.4 scipy==1.18.1 soundfile==0.14.0
```

这些是已验证的依赖版本，尚未构成完整跨平台锁定环境。项目自身采用同目录模块导入。每次在项目根目录开启终端后，为当前进程及其子进程配置：

```powershell
$env:PYTHONPATH = (Resolve-Path backend/watermark).Path
.venv/Scripts/python.exe -B -c "from config import WatermarkConfig; from engine import embed_watermark, extract_watermark; print('engine imports OK')"
```

Linux/macOS 同样从仓库根目录设置 `PYTHONPATH="$PWD/backend/watermark"`，使用本机虚拟环境的 Python。B 的服务启动进程也需要此环境变量。实际导入路径为 `from config import WatermarkConfig` 和 `from engine import embed_watermark, extract_watermark`。当前代码未提供 `backend.watermark.engine` 或 `watermark.engine` 包式导入支持。

## 配置与信息协议

```python
from config import WatermarkConfig
cfg = WatermarkConfig()
# embed_rate_bps=10, gamma=0.136, t0=0.99, t1=0.80,
# alpha_step=0.10, pn_seed=42,
# sync_code="1101010110100011", payload_bits=32
```

44100 Hz 下支持配置 10/20 bps。10 bps 的 L=4410、M=599，20 bps 的 L=2205、M=299。20 bps 已有配置、容量和 mock 调度测试，尚未完成正式引擎真实音频联合验证。

L=`cfg.frame_length(sample_rate)`，M=`cfg.coefficient_count(sample_rate)`；`sync_length=16`、`block_length=64`、`decision_threshold=(t0+t1)/2=0.895`。`calculate_capacity(sample_count, sample_rate, cfg)` 的 sample_count 是每声道采样点数。

容量计算为 N=sample_count//L、K=N//64、embedded_bits=K*64、unused_frames=N-embedded_bits、tail_samples=sample_count-N*L。不足一块时抛出 `InsufficientCapacityError`，统计保留在其 `.capacity` 中。引擎将此异常转换成失败结果。

版权 ID 必须为 8 位 ASCII 十六进制字符，接受大小写，输出固定大写，保留前导零，采用 MSB-first。`A1B2C3D4` 对应 `10100001101100101100001111010100`。原始块 `Q=Q1||Q2||Q3`，Q1/Q2 是同一份 16-bit sync_code 的两份副本，Q3 是 32-bit 版权 ID。`W=Q XOR P` 后再重复同一个 W，PN 每组以相同 seed 重建。

论文规定双码相同、PN XOR 和重复结构，并采用 gamma=0.136、t0=0.99、alpha 步长0.1。16-bit 固定同步码、32-bit hex ID、MSB-first 和 seed=42 属于本组工程约定。t1=0.80 是可配置工程初值。PN XOR 不提供现代密码学安全保证。

PN 复用 `Generator(PCG64(seed)).integers(0,2,size=length,dtype=uint8)`，不依赖全局随机状态。NumPy 2.5.4 下 seed=42 的64位参考为 `1010110111110000001010111100011111101000101110110001001101111101`。测试保留 seed=2026 的旧参考。PCG64 选择本身不保证高级采样接口永久跨版本一致，升级后需检查参考向量。

## 嵌入接口

```python
embed_watermark(audio, sample_rate, payload_hex, config)
```

输入为有限 float64 NumPy 数组，shape=(samples,2)，非空，sample_rate=44100；payload_hex 和 config 遵守上述协议。输入不会被原地修改。函数返回 `EmbedResult`：

| 字段 | 含义 |
| --- | --- |
| `ok` | 本次嵌入是否完整成功 |
| `audio` | 成功时为新建 float64 双声道数组，失败时为 None |
| `error_code` | 成功时 None，失败时错误码 |
| `message` | 结果或失败原因 |
| `metadata` | 配置、容量、峰值、执行统计和逐帧诊断 |

bit=0 调用已有 Algorithm 1，bit=1 调用 Algorithm 2。底层已完成论文 DCT/IDCT，引擎无需重复变换。嵌入阈值检查保留原演示的1e-9舍入容差。只处理前 K*64 帧，其余完整帧和尾部采样点保持原样。

失败码包括 `INVALID_ARGUMENT`、`INSUFFICIENT_CAPACITY`、`WATERMARK_BUILD_FAILED`、`EMBEDDING_FAILED`。某帧失败即停止，不返回部分音频。调用者必须先检查 ok，失败时处理 message，不能保存 audio=None。

metadata 中 bit_zero_count/bit_one_count 为计划比特数量，successful_frames/failed_frames/unattempted_frames 表示实际执行状态。逐帧诊断记录零基 frame_index、embedded_bit、rho_before/rho_after、alpha 或 swap_count、success 和 failure_reason。Algorithm 1 未暴露迭代次数。失败时 peak_after=None。

## 独立提取接口

```text
extract_watermark(audio, sample_rate, config, *, reframe=None)
```

使用收到的 float64 双声道数组、44100 Hz 和正确配置，包括 PN seed。无需原始宿主音频、原版权 ID 或嵌入返回对象。返回 `ExtractResult`：

| 字段 | 含义 |
| --- | --- |
| `ok` | 至少一块通过同步，且所有通过块 ID 一致 |
| `payload_hex` | 成功时共同的大写 ID，失败时 None |
| `error_code`、`message` | 错误码及原因，成功时 error_code=None |
| `blocks` | 各块 PayloadBlockResult 的不可变 tuple，保留顺序 |
| `metadata` | 容量、实际提取位数、同步统计和逐块诊断 |

不传 reframe 时，从采样点0起按固定 L 分帧，按接收长度独立计算 K，仅提取完整的 K*64 帧。调用现有 LCBC，严格按论文公式 (25) 使用 rho>threshold 判0，其余有限值判1，等于阈值判1。零方差异常、NaN/Inf 或 LCBC 失败返回 `EXTRACTION_FAILED` 并保留失败帧位置，不将无效值默认为1。

比特序列交给已有 payload 解码：使用相同 PN 解扰，比较两份解密同步码。每块包含 sync_ok、payload_bits（成功时 tuple）、payload_hex、reason。双码不相同返回 sync_mismatch 并隐藏该块版权信息。按论文规则比较双码彼此相等，无需额外匹配固定原始码。

无有效块返回 `NO_VALID_SYNC`；不同有效块 ID 冲突返回 `PAYLOAD_CONFLICT`。部分块失败、其余有效 ID 一致时仍可返回共同 ID，失败块保留。同步率分母包含全部完整块，无多数投票。双码相等不能证明载荷绝对正确。

其他失败码包括 `INVALID_ARGUMENT`、`INSUFFICIENT_CAPACITY`、`DECODE_FAILED`。metadata 记录 total_blocks、valid_blocks、invalid_blocks、sync_success_rate、extracted_bits、unused_frames、tail_samples 和 per_block_diagnostics。LCBC 中途失败时同步统计仍为 None，表示尚未解码，返回块集合为空。

两种结果均为 frozen dataclass；其中音频和 metadata 等内部可变对象由调用者持有。引擎不会静默重采样、裁剪或归一化。浮点输出可超过PCM范围，B 保存前需检查幅值。

## 最小数组调用示例

先设置上面的 PYTHONPATH。以下代码可由 B 直接放入自己的程序，传入读取得到的数组。定义函数本身不执行音频实验：

```python
import numpy as np
from config import WatermarkConfig
from engine import embed_watermark, extract_watermark


def run_array_example(audio, sample_rate):
    cfg = WatermarkConfig()
    embedded = embed_watermark(audio, sample_rate, "A1B2C3D4", cfg)
    if not embedded.ok:
        raise RuntimeError(f"{embedded.error_code}: {embedded.message}")
    marked_audio = embedded.audio
    assert isinstance(marked_audio, np.ndarray)
    recovered = extract_watermark(marked_audio, sample_rate, cfg)
    if not recovered.ok:
        raise RuntimeError(f"{recovered.error_code}: {recovered.message}")
    print(recovered.payload_hex)
    print(recovered.metadata["valid_blocks"], recovered.metadata["total_blocks"])
    return marked_audio, recovered
```

B 可通过 `audio, sample_rate = soundfile.read(input_path, dtype="float64")` 得到输入，再调用 `run_array_example(audio, sample_rate)`。单独的接收端只调用 extract_watermark，传入磁盘回读或收到的音频和同一配置。PCM保存前检查 finite、shape 及范围 [-1,32767/32768]，明确处理越界，不可静默削波。

## A/B 对接职责

B读取WAV → float64双声道数组 → A的engine接口 → EmbedResult/ExtractResult → B保存文件或返回HTTP结果。

A负责DCT、LCBC、Algorithm 1/2、PN、同步码以及完整数组嵌入提取。B负责文件读写、格式转换和外部预处理、攻击实验、BER/SNR评价、FastAPI、前端与华为云部署。B无需重复实现上述数学和信息协议。

嵌入仍沿用旧演示的 redirect_stdout 抑制逐步输出，这是进程级操作。目前适合顺序调用，并发服务接入前需处理该日志方式。尚未进行此项改造。

## 验证命令与结果

从项目根目录、设置 PYTHONPATH 后执行：

```powershell
.venv/Scripts/python.exe -B -m unittest discover -s backend/watermark/tests -v
.venv/Scripts/python.exe -B -X utf8 backend/watermark/tests/validate_engine_a9_wav.py
```

第一条运行56项单元测试。引擎调度、阈值和异常处理测试使用mock，协议测试使用真实编解码。

第二条是手动真实WAV验证，使用真实Algorithm 1/2和正式引擎。需要自行准备合法的44100 Hz双声道 `backend/data/test.wav`。音频未上传GitHub，克隆后需另行提供。输出为 `backend/output/watermarked_engine_a9.wav` 和 `engine_a9_validation.json`，均被Git忽略。已有输出时脚本拒绝覆盖；在保留旧结果后再决定是否另行运行。

A9-1已完成一次真实验证，未在本轮文档整理时重复：

| 项目 | 结果 |
| --- | --- |
| 输入 | PCM16 WAV，44100 Hz，双声道，每声道563712点，约12.783秒 |
| 配置 | 正式默认值，10 bps，版权ID A1B2C3D4 |
| 容量 | 127帧，64 bit，1块，剩余63帧与3642点 |
| 嵌入 | 64帧成功，0失败；0比特34个，1比特30个 |
| Algorithm 1 | alpha=0.5/0.6/0.7分别10/18/6帧 |
| Algorithm 2 | 总交换56次，每帧1–4次 |
| 峰值 | 输入0.246429443359375；保存前0.24517924605439664；回读0.24517822265625 |
| 保存回读 | PCM16成功，无削波，最大量化误差约3.05173e-5 |
| 独立提取 | A1B2C3D4，与预期一致，双同步码1/1通过 |
| 输入保护 | 原始WAV哈希一致，输入数组及未使用采样点保留 |

早期24-bit演示还保留了120 bit/5组无攻击验证记录；它使用seed=2026，与正式64-bit协议分开。论文DCT/IDCT在原音频上的往返最大误差约2.50e-16。

## 当前限制

真实联合闭环与整体Fourier重采样对照目前仅验证一段素材、10 bps、起点对应的条件。20 bps真实联合验证、未知采样偏移搜索、保持音调的时间伸缩及完整攻击实验尚未完成。受控重分帧接口和DOUBLE/PCM16结果见下节。独立提取接口没有真值，也不输出完整提取比特流，因此当前不报告正式64-bit BER。同步率与载荷正确率分别记录。依赖锁定、并发接入和最终课程前后端部署交付仍待后续阶段。


## A8-2 受控整体缩放重分帧

旧三参数调用继续使用固定分帧。新增关键字 `reframe` 显式提供辅助信息：

```python
from config import WatermarkConfig
from framing import ReframeContext
from engine import extract_watermark

cfg = WatermarkConfig()
# 两种方式择一。original_sample_count 是原始整段每声道采样点数。
context = ReframeContext(original_sample_count=563712)
# 或明确提供 接收长度/原始长度 的比例，例如：
# context = ReframeContext(length_scale=1.10)
result = extract_watermark(received_audio, 44100, cfg, reframe=context)
```

这是一项本组工程补充，以两声道共享、全文件均匀时间缩放及采样点0保持对应为前提。只使用明确传入的辅助信息和接收音频，不读取原始波形、版权真值或嵌入结果。没有未知偏移搜索、裁剪恢复、局部抖动纠正或自动估计比例。

新增 `framing.py` 提供 frozen `ReframeContext`、`ReframePlan` 和 `build_reframe_plan(received_sample_count, sample_rate, config, context)`。上下文两字段 original_sample_count/length_scale 必须恰好提供一个。原始长度须为正整数，比例须为有限正数，bool拒绝。

已知原始采样点数 S 时，取接收长度 R，以有理数 r=R/S 表示比例。复用原有容量函数按 S 计算原始 N、K、unused_frames 和 tail_samples。只为前 K*B 个水印帧构造边界：b_j=round_half_up(j*L*R/S)。使用整数算术按最近整数、半值向上取整，每个绝对边界独立计算。接收第j帧为 audio[b_j:b_(j+1)]，不将尾部采样点均摊进全部原始帧，也不累加一个取整后的新帧长。

仅给比例 r 时，将其十进制表示转成有理数，以 floor(R/r) 作为原始长度估计，并按相同方法求容量及映射边界。该路径 metadata 标记 capacity_is_estimated=True；输入比例的精度和接收长度舍入可能导致容量临界处少算一帧或一组。优先使用实际原始采样点数。这里没有通过同步结果自动修正比例或容量。

每个接收帧的实际长度 L_j 可以相差一个采样点。沿用现有 calculate_lcbc，由它根据实际长度计算 M_j=floor(gamma*L_j)，阈值及PN解码规则保持相同。重复/倒退边界、越界、过短帧及M_j<2都明确拒绝，不裁剪边界来隐藏问题。

提取 metadata 的 framing_mode 区分 fixed/controlled_reframe。受控模式记录原始长度（比例路径为None）、接收长度、planning_sample_count、容量是否估计、scale_numerator/scale_denominator、scale_source 和 boundary_rounding。frame_length/coefficient_count 为None，实际值列在 frame_lengths/coefficient_counts，frame_boundaries记录映射边界，original_frame_length记录原始L。total_frames、unused_frames、tail_samples均属于原始规划网格；source_unused_frames/source_tail_samples进一步明确其含义，比例路径下这些值也是估计值。received_unprocessed_samples 是最后一个已处理边界之后的接收采样点数。

当容量不足时沿用 INSUFFICIENT_CAPACITY，映射参数或边界非法返回 INVALID_ARGUMENT。LCBC和块解码失败保持原有错误处理。没有修改嵌入引擎、算法配置、DCT、LCBC、Algorithm 1/2或PN协议。

本阶段新增10项单元测试，连同原有测试共66项通过。测试使用数值边界计算和mock LCBC调度，覆盖比例1恒等、非整数长度、半值取整、63/64/65帧、尾部、比例估计、非法上下文及原接口兼容。实际整体Fourier重采样结果见下节。此处单元测试只验证边界计算和调度，不作为真实攻击效果证据。


## A8-3/A8-4 真实重采样与PCM16回读对照

A部分继续提供 `embed_watermark()` 和 `extract_watermark()`，B负责读写、攻击、评价、API、前端和部署。`reframe` 是可选关键字参数，旧调用兼容。B调用受控模式时应保存并显式提供原始音频每声道采样点数，或提供定义明确的接收长度/原始长度比例。这里的原始采样点数是整段长度，不是嵌入位数，也不是两声道长度之和。

已知固定帧条件下直接调用：

```python
from config import WatermarkConfig
from engine import extract_watermark

config = WatermarkConfig()
result = extract_watermark(audio, 44100, config)
```

受控模式按上节传 `ReframeContext(original_sample_count=563712)`。它只需要长度辅助信息，不需要原始波形或预先知道版权ID。适用前提是起点对应、整体长度近似均匀变化。完全未知采样起点搜索、任意局部剪切及非均匀抖动自动纠正仍未实现。

论文核心方法包括DCT、LCBC、Algorithm 1/2、PN加扰、双同步码及相关系数判决。本组工程补充包括已知原始长度或比例条件下的受控重分帧、离散边界映射及其异常处理。受控重分帧不是完全未知条件下的自动同步。

本次素材为44100 Hz双声道，每声道563712点，正式默认配置10 bps，64-bit水印，版权ID A1B2C3D4。使用 `scipy.signal.resample(audio, target_samples, axis=0, window=None)`，左右声道统一处理，保存采样率仍为44100 Hz。Fourier重采样改变时长及音调，不等同于保持音调的时间伸缩。

| 条件 | 文件格式 | 实际采样点数 | 固定模式同步通过/总块数 | 受控模式同步通过/总块数 | 受控模式ID及正确性 |
| --- | --- | ---: | --- | --- | --- |
| 无攻击 | 原带水印PCM16 | 563712 | 1/1 | 1/1 | A1B2C3D4，正确 |
| 90%长度 | DOUBLE | 507341 | 0/1 | 1/1 | A1B2C3D4，正确 |
| 90%长度 | PCM16 | 507341 | 0/1 | 1/1 | A1B2C3D4，正确 |
| 110%长度 | DOUBLE | 620083 | 0/2 | 1/1 | A1B2C3D4，正确 |
| 110%长度 | PCM16 | 620083 | 0/2 | 1/1 | A1B2C3D4，正确 |

实际长度比分别约0.900000354791099和1.099999645208901。受控帧长分别为3969和4851点。固定模式在两个重采样条件下均返回NO_VALID_SYNC，所有完整块及其失败原因都保留；110%下两模式块数不同，不能将它们视为同等样本量的BER比较。

DOUBLE与PCM16回读后最终版权恢复结果一致，无LCBC计算异常或载荷冲突。PCM16保存前峰值分别为0.2408498557253771、0.24215519592607573，回读后分别为0.2408447265625、0.24212646484375。保存范围检查通过，未削波、裁剪或归一化。最大量化误差约3.05173e-5。原始文件、基线水印WAV及既有DOUBLE结果的哈希保持一致。

这些结果只适用于当前单段素材和上述方法。不能据此推断所有音频的恢复能力。同步通过率与版权ID正确性分别记录，没有计算64-bit BER。当前提取诊断也没有逐帧LCBC，因此未宣称已定位具体判决翻转帧。

### 从项目根目录运行验证脚本

沿用环境章节的导入方式：

```powershell
$env:PYTHONPATH = (Resolve-Path backend/watermark).Path
.venv/Scripts/python.exe -B -m unittest discover -s backend/watermark/tests -v
# 如需在另一个环境复现实验，按以下顺序逐项运行：
.venv/Scripts/python.exe -B -X utf8 backend/watermark/tests/validate_engine_a9_wav.py
.venv/Scripts/python.exe -B -X utf8 backend/watermark/tests/validate_reframe_a8.py
.venv/Scripts/python.exe -B -X utf8 backend/watermark/tests/validate_reframe_pcm16_a8.py
```

单元测试共66项，不依赖本地音频。三份手动验证脚本依赖本地文件，具体为：

1. A9脚本需要 `backend/data/test.wav`，生成 `backend/output/watermarked_engine_a9.wav` 和 `engine_a9_validation.json`。
2. DOUBLE对照脚本需要上述原始test.wav及基线水印WAV，并校验原始长度恰为563712点。它创建 `backend/output/reframe_a8_validation/`，写入 `length_90_percent.wav`、`length_110_percent.wav`（DOUBLE）及 `comparison.json`。
3. PCM16脚本依赖基线水印WAV、原始test.wav、此前两份DOUBLE WAV和comparison.json。它会验证输入哈希、配置以及新重采样与既有DOUBLE数组完全一致，再生成 `_pcm16.wav` 后缀文件及 `comparison_pcm16.json`。若依赖版本改变导致重采样不一致，脚本会明确失败，不能改数据强行通过。

所有脚本使用真实引擎，不使用mock或私人绝对路径。原始素材及实验输出均未上传，克隆后必须自行提供合法的符合要求的素材。使用其他素材时不能直接套用本报告结果；A8脚本的563712点校验限定了本轮实验。所有输出均被Git忽略。已有文件或实验目录存在时脚本拒绝覆盖，保留旧结果后再决定是否在独立工作副本复验。

本轮成果整理只重新运行66项单元测试及导入检查，没有重复处理真实音频。

## G2/G3 网页演示素材与可选边界平滑

[预置样例](../../public/samples/group_42_audio_watermark/)是本组用 Python 合成的 16 秒电子音乐，采用 44.1 kHz 双声道 PCM16 WAV。素材未使用第三方录音或采样。目录包含 `input.wav`、正式引擎生成的未平滑基线 `marked_baseline.wav`，以及网页默认播放的平滑版 `marked.wav`。

网页嵌入默认打开“边界平滑（仅嵌入）”，同预置样例共用约 1 ms 的余弦窗处理。关闭此开关即可运行未平滑路径。直接调用 `POST /process` 时，只有嵌入请求的 JSON 参数 `boundary_smoothing: true` 才会开启此功能，报告记录 `boundary_smoothing_ms`。核心引擎和论文数学参数独立保留。

该工程后处理发生在嵌入后、写 PCM16 之前，用原始宿主的边界跳变作参照，保持采样点数、原有分帧位置及未嵌入尾部。提取仍只需要带水印音频与原来的提取配置。开启平滑时，超出 PCM16 范围会返回错误。验证范围限于本组这段音乐和下列受控条件，尚未评估其他素材或主观音质。

| PCM16 回读条件 | 未平滑 | 约 1 ms 平滑 |
| --- | --- | --- |
| 10 bps 无攻击 | 2/2，A1B2C3D4 | 2/2，A1B2C3D4 |
| 20 bps 无攻击 | 5/5，A1B2C3D4 | 5/5，A1B2C3D4 |
| 10 bps、90% 或 110% Fourier 重采样，受控重分帧 | 各 2/2，A1B2C3D4 | 各 2/2，A1B2C3D4 |
| 同上，固定分帧 | 各 0/2 | 各 0/2 |

10 bps 时，边界相邻样点幅差 P95 从约 0.145 降到原音同位置的 0.033。全段波形 SNR 约 11.43 → 11.44 dB，128 个嵌入帧的固定分帧判决均保持一致。Fourier 重采样会改变时长和音调，受控模式需要原始每声道采样点数。

在仓库根目录使用项目 Python 运行 `python scripts/generate_lcbc_demo_audio.py --output-dir backend/output/g2-g3-reproduction` 可重建三份音频。目录中已有同名文件时脚本会拒绝覆盖。运行 `python scripts/audit_lcbc_boundaries.py` 可复验边界和上表条件，报告、图和实验 WAV 写入忽略目录 `backend/output/`。
