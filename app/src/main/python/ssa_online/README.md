# SSA_online：在线WFPV V6 App对接包

本包已按方案B更名：交付目录`SSA_online/`、压缩包`SSA_online.zip`。在线入口使用`ssa_online_adapter`，离线包继续使用`ssa_adapter`，不提供旧在线入口别名。将两包分别保留目录并加入模块搜索路径，不能混放或覆盖两份`model.npz`。详细调用与保存规则见[SSA_online接口约定](SSA_online接口约定.md)。

方案B：运动中使用本包连续会话并显示“实时心率参考”；结束后在手机本地调用离线SSA，计算期间显示“正在完成分析”，完成后默认显示“离线分析结果”。实时与离线结果分别保存，不删除实时追溯数据；两算法允许有差异，不以平均差3 BPM以内作为验收条件。此包不含App页面或存储实现。

本包交付前面优化后的 **Temko在线WFPV V6**，包含持续180 BPM失锁保护及有证据的低值恢复。业务入口为`ssa_online_adapter`，返回字段沿用原约定；算法已换成在线V6，版本为 `ssa-online-v6-1.1`，**不能与旧SSA离线模型或旧`ssa_hr`验收值混用**。默认历史更新阈值15，与此前外部数据集V6评估一致；没有重新训练或调参。

## App方先看这段

将整个目录放入App的Python模块路径，保持目录结构。运行资产是`ssa_online_adapter.py`、`model.npz`和完整`_v6/`；单独复制NPZ不能运行。仅依赖固定版本NumPy与SciPy，不依赖原工程、H盘、ECG标签、旧预测或PyTorch。

```python
from ssa_online_adapter import analyze
import json

result = analyze(ppg, acc, fs=100, ppg2=None)
text = json.dumps(result, ensure_ascii=False, allow_nan=False)
```

**重要：该入口按合同是无状态函数。每次传最近60秒，会从这60秒的起点重新建立V6历史。它不等同于连续运行整场记录的V6，也不能直接承诺保持此前四数据集的完整记录指标。**完整文件一次传入，则V6历史在此次调用内连续保留。API不会暗中缓存上一场或上一次调用的可变状态。

实测WildPPG an0：第300秒时，连续15分钟分析的同窗输出为74.3220 BPM，而独立最近60秒重算为59.7049 BPM，相差−14.6171 BPM。这是历史重置的区别，不能用提高采样率解决。四个时点的完整数值见`verification/rolling_60s_comparison.json`。这些差值比较的是两种调用方式，不是ECG误差。

方案B运动中使用附带的`v6_session.py`保留整场连续V6状态，见下方“连续状态接口”。`analyze`保留纯函数签名和行为，供回放、调试及整段在线算法评估。

## 输入和输出约定

`analyze(ppg, acc, fs, ppg2=None) -> dict`：

|参数|要求|
|---|---|
|ppg|长度N的一维原始PPG，float32/float64或数值列表|
|acc|N×3或逐样本XYZ展平的3N数值，单位g，与PPG等长、同步|
|fs|64、100或125 Hz；其他采样率明确返回error|
|ppg2|可选同步第二路PPG；None时复制主PPG|

输入统一转float64，按文档沿用：

```python
signal = np.vstack([ppg, ppg if ppg2 is None else ppg2, acc.T])
signal = resample_poly(signal, 125, int(fs), axis=1, padtype="line")
```

App不要提前带通、去基线或归一化。CSV/UDP加速度若为mg，应在App除1000转成g；本函数不猜单位，不二次换算。采样缺口应分段，不能把中断两边无说明拼接。传入片段不得与别的记录混合。

返回合同规定的`version/model_sha256/fs_in/fs_model/window_s/step_s/windows`。每窗有`t_end/bpm/confidence/status`，另增`selected_expert/selection_reason/recovery_applied`。顶层附加`algorithm_version/mode/state_scope/status`；错误时有`message`。所有值是原生Python类型，允许严格JSON序列化，无NaN/Inf。`t_end`以本次输入起点为0，依次8、10、12…秒，不超过原始输入时长。App滚动片段需加上会话起始偏移。

状态为`valid/low_quality/insufficient/error`。`confidence`是已输出BPM附近的原V6谱支持度：对当前完成窗两路PPG线性去趋势、标准化、Hann FFT、三角频域平滑，再读出该BPM相对最大谱功率的比例并限制在0–1；小于0.2标为`low_quality`。**它不是概率，也未做医学意义的置信度校准。**该分数仅附加诊断，低质量窗仍保留原V6有效BPM，不通过删窗美化误差。没有数学有效结果时BPM为None/JSON null。

不足8秒返回空窗和`insufficient`；8秒即可产生V6第一窗，不需要旧SSA离线版的14秒。NaN/Inf、零/常量PPG、错误形状或数值失败返回error，不伪造60 BPM。**原V6对任一整段全零ACC轴的频谱归一化无定义，本包明确返回error，不加噪声伪造输入。**真实静止时ACC可以接近常量但不能用全零占位替代有效采样。PPG坏窗可能造成整个调用报错，建议按真实采集中断分段。

## 模型和确定性

`model.npz`包含原滤波系数、原WFPV配置、0.3 Hz去基线配置、逐窗去均值配置、V6保护/恢复全部配置。不是神经网络权重，没有离线Viterbi转移模型；推理不输入任何ECG标签。此前参数是在已暴露的工程数据上开发，不能视为独立盲测泛化证明。

模块导入时相对自身读取并校验NPZ。导入后`analyze`不读写文件、不联网、不打印、不改工作目录或环境变量；静态缓存不可写，各次历史独立。没有随机步骤，同一环境、同一输入重复调用完全一致，可由后台线程调用。不承诺不同平台/依赖版本的位级一致；手机端仍须跑附带样例。

三条专家各自保持独立历史：连续0.3 Hz高通、逐窗去均值、原WFPV。首8秒低DC时旁路到原算法；高DC时保留V5持续边界失锁保护，曾确认失锁后启用V6保守恢复。仅旧输出低于65 BPM且新谱证据、突出度、集中度及过去5次候选稳定性满足门槛时替换，不把低值统一抬高。旧专家主搜索约60–180 BPM，恢复候选40–180 BPM且接受值低于150 BPM；不能宣称完整30–220 BPM覆盖。

固定窗长8秒、步长2秒、内部125 Hz、FFT1024。核心只在收到完整8秒窗后输出，不读取后续窗口；恢复滤波在已接收窗内前后向运行，并非逐样本无等待滤波。**64/100→125的合同重采样是整片段`resample_poly(...padtype=line)`，含邻点和边界外推，故整个适配链不能宣称严格逐样本因果。**既有8秒核心的因果性与外层批量重采样应区分。

关于“训练ACC是g还是mg”：V6是信号处理与规则模型，不是用ACC训练的神经网络。本接口固定接收g，源IEEE归档未提供当前可核验的物理单位说明，旧外部评估也采用各数据源既有适配，不能捏造所有来源原本都已校准为g。旧主分支逐轴谱归一化会消去大部分恒定缩放，不能据此承诺任意单位、极端量级和所有分支都绝对等价。

## 连续状态接口（方案B实时使用）

`v6_session.OnlineV6Session`接收**已同步、125 Hz、5×N的新样本**，顺序为PPG1/PPG2/ACCx/y/z，ACC单位g。每次仅发送尚未送过的新点；对象属于一个连续记录，换人或真实中断必须reset。它保留V6完整历史，可按任意块长输入，内部未调用批量重采样。64/100 Hz的App若采用此接口，需要另行确定有持续状态及明确延迟的上游重采样方案；不能对每2秒块独立resample_poly然后声称与整段输入数值相同。

```python
from v6_session import OnlineV6Session
session = OnlineV6Session()
result = session.push(new_samples_5_by_n_125hz)
session.reset()  # 真正切换记录时，而不是每2秒调用
```

该扩展返回同样的逐窗基本字段，t_end从会话起点计时。它不替代合同纯函数，无静默跨调用缓存。App只有64/100 Hz采集流时，生产连续接入前需完成有状态重采样；analyze可先用于片段调试，但不能代替保留历史的实时会话。保持原始连续V6精度与无状态60秒重算是不同验收目标，不能混为一项。

## 依赖、Chaquopy及样例验收

`requirements.txt`固定numpy==1.24.4、scipy==1.9.1，已在Windows Python3.9.13验证。未提供Android工程，本次未验证Chaquopy原生wheel、APK构建、设备耗时和功耗，不把电脑通过当成手机部署通过。若Android需要换依赖版本，先重跑固定样例。

Python字典直接`.toString()`不是严格JSON，Kotlin建议：

```kotlin
val python = Python.getInstance()
val result = python.getModule("ssa_online_adapter")
    .callAttr("analyze", ppg, acc, fs, ppg2)
val jsonText = python.getModule("json")
    .callAttr("dumps", result).toString()
```

原文档旧`synthetic_smoke_estimate.npz/ssa_hr`属于SSA离线算法，不能作为V6应当相等的目标。新样例`online_v6_smoke_input.npz`是60秒、64 Hz合成双PPG；`online_v6_smoke_expected.npz/v6_hr`由**未修改的原V6在独立进程**计算，不是抄新接口输出。它检验移植一致性，不证明ECG精度。新版按合同变更规则升版本，原字段语义保留。

解压后在包目录运行：

```powershell
python -B run_fixture.py samples/online_v6_smoke_input.npz --expected samples/online_v6_smoke_expected.npz --output result.json
python -B -m unittest discover -s tests -v
```

JSON写入指定文件，验收摘要写stderr；不一致退出码2。CSV列`ppg0/ax/ay/az`、mg单位时：

```powershell
python -B run_fixture.py your_sample.csv --fs 100 --acc-mg --output result.json
```

不把CSV里的设备自带心率作为算法输入。原文档两份指定CSV/旧合成文件在本工程不可用，本次未宣称其验收通过。

## 实际验收与性能

结果和测量见`verification/validation_report.json`、`benchmark_*.json`、`interface_tests.txt`。本包做原V6同输入同历史配置的逐窗数值对照，不重新声称四数据集MAE/RMSE。来源哈希见`source_provenance.json`，全部交付文件哈希见`SHA256SUMS.json`；ZIP另有.sha256。

已完成25项接口/连续状态测试；六种输入合计707窗与未修改原V6的心率、专家选择和恢复标记逐点一致，最大差0 BPM。真实an0片段447窗包含3次V6新增恢复，173点任意分块的连续Session与整段分析也完全一致。

独立子进程先加载模型与输入，再计时3次；下面耗时取后两次中位数。Windows Python3.9.13、NumPy1.24.4、SciPy1.9.1，开发测量进程将MKL/BLAS/OMP设置为1线程，生产推理不修改环境。桌面负载会影响耗时，原始3次值均保留。

|输入|窗口数|重复调用中位耗时|进程峰值工作集|追踪峰值分配|
|---|---:|---:|---:|---:|
|合成60秒，100 Hz双PPG|27|0.0382 s|72.52 MiB|1.04 MiB|
|Wild真实15分钟，125 Hz双PPG|447|5.1217 s|86.70 MiB|9.42 MiB|
|实测2434.22秒，100 Hz|1214|1.1562 s|104.59 MiB|22.09 MiB|

模型SHA-256：`a3507cfeae1d4de5df5c270f19011f0936b88d777fbd500954dd9f2b4beb15ca`。

桌面计时不含进程启动、模块导入、输入文件读取和JSON序列化；内存包含Python/依赖/输入，不代表模型独占或Android内存。

## 此次更名的验证范围

接口更名版本为`ssa-online-v6-1.1`，实际算法仍是原在线V6，model.npz与_v6核心逐字节不变。已重新运行25项测试、707窗原V6对照及在线/离线两种导入顺序的交替调用。上方性能表及benchmark文件来自原包的既有测量，本次命名变更没有重测性能。当前更名复核见verification/renaming_validation.json；verification/SSA接口约定_v1.0.md仅是旧合同归档，当前在线对接以本README及SSA_online接口约定.md为准。
