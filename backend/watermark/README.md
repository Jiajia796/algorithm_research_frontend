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

```python
extract_watermark(audio, sample_rate, config)
```

使用收到的 float64 双声道数组、44100 Hz 和正确配置，包括 PN seed。无需原始宿主音频、原版权 ID 或嵌入返回对象。返回 `ExtractResult`：

| 字段 | 含义 |
| --- | --- |
| `ok` | 至少一块通过同步，且所有通过块 ID 一致 |
| `payload_hex` | 成功时共同的大写 ID，失败时 None |
| `error_code`、`message` | 错误码及原因，成功时 error_code=None |
| `blocks` | 各块 PayloadBlockResult 的不可变 tuple，保留顺序 |
| `metadata` | 容量、实际提取位数、同步统计和逐块诊断 |

从采样点0起按固定 L 分帧，按接收长度独立计算 K，仅提取完整的 K*64 帧。调用现有 LCBC，严格按论文公式 (25) 使用 rho>threshold 判0，其余有限值判1，等于阈值判1。零方差异常、NaN/Inf 或 LCBC 失败返回 `EXTRACTION_FAILED` 并保留失败帧位置，不将无效值默认为1。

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

真实联合闭环仅验证一段素材、10 bps、无攻击、固定帧起点。20 bps、未知采样偏移搜索、时间缩放后的重分帧和完整攻击实验尚未完成。独立提取接口没有真值，也不输出完整提取比特流，因此当前不报告正式64-bit BER。同步率与载荷正确率分别记录。依赖锁定、并发接入和最终课程前后端部署交付仍待后续阶段。
