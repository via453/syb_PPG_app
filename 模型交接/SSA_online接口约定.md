# SSA_online与离线SSA：方案B对接约定

文档版本：v1.0，2026-10-18。在线接口版本：`ssa-online-v6-1.1`。

`SSA_online`是交付名称，实际算法为最新在线WFPV V6。离线仍为已经交付的SSA-HRT。此次仅更改在线入口、交付命名和对接说明，模型参数与数值计算不变。

## 两个模型的调用边界

|项目|运动中在线|运动结束后离线|
|---|---|---|
|交付包|`SSA_online.zip`|已有`SSA_HRT_Offline_ssa-1.0.zip`|
|公开适配模块|`ssa_online_adapter`|`ssa_adapter`|
|片段/全量函数|`ssa_online_adapter.analyze(ppg,acc,fs,ppg2=None)`|`ssa_adapter.analyze(ppg,acc,fs,ppg2=None)`|
|生产实时入口|`v6_session.OnlineV6Session.push(samples)`|不用于生产实时|
|返回版本|`ssa-online-v6-1.1`|`ssa-1.0`|
|App显示|实时心率参考|计算时“正在完成分析”，完成后“离线分析结果”|

两个解压目录可分别加入Python模块搜索路径，保留各自`model.npz`和私有代码目录。**不要把两份同名model.npz复制到同一个目录覆盖。**在线私有核心为`_v6/`，离线私有核心为`_ssa_hrt_r02/`。新在线包不再提供`ssa_adapter.py`兼容别名。App应移除旧在线包的运行路径，改用本包；离线包继续使用旧名。

```python
import ssa_online_adapter as online
import ssa_adapter as offline

# 仅调试/回放；不保存跨调用历史
preview = online.analyze(ppg, acc, fs=100, ppg2=None)

# 运动结束后，原始完整数据在手机本地分析
final = offline.analyze(full_ppg, full_acc_g, fs=100, ppg2=full_ppg2)
```

## 在线实时连续接口

每场连续记录创建一个会话，输入已经同步的125 Hz、5×N新样本，行序为PPG1、PPG2、ACCx、ACCy、ACCz，ACC单位g。只有一路PPG时复制主通道。每次只能发送尚未发送过的新点；不要传重叠的最近60秒。

```python
from v6_session import OnlineV6Session

session = OnlineV6Session()
rows = session.push(new_samples_5_by_n)['windows']
# 新采集点到来后继续使用同一个session
rows_next = session.push(next_new_samples_5_by_n)['windows']
session.reset()  # 换记录或发生真实采集中断时
```

首个结果在收到8秒数据后输出，之后每2秒产生一个窗口。任意分块都可输入，不要求每包恰好2秒。对象保留去基线、跟踪及V6恢复历史；不能每次调用都新建或reset。一个对象由单一串行任务调用，不并发push/reset。输入被拒绝时按返回message处理；数值算法失败后需reset。

**现有连续接口只接收125 Hz。**64/100 Hz的原始采集流需要有状态的上游重采样，必须另行确定相位、时间戳及延迟；不能把每2秒块独立resample_poly再声称等于整段重采样。本次命名调整没有实现该重采样器。

`ssa_online_adapter.analyze`仍是纯函数，接受64/100/125 Hz的原始片段。它用于回放/调试或在线算法的整段评估；每次重建历史。最近60秒调用可能与连续V6明显不同，不用它冒充保留历史的实时推理。

## 离线分析与界面切换

运动过程中持续保存原始PPG、原始ACC、采样率、单位、时间戳和采集中断位置，同时保存实时结果。不得只保存实时BPM，结束后再拿BPM当PPG输入。原始64/100 Hz数据不需要为了离线SSA提前转成125 Hz；离线包内部按其既有方法重采样。

运动结束后冻结本场原始数据，后台调用离线`ssa_adapter.analyze`。计算期间显示“正在完成分析”，保留实时曲线可供查看；成功后默认展示“离线分析结果”，同时保留实时结果用于调试追溯。离线失败时保留实时参考并显示失败/重试状态，不把实时数据改名成离线结果。

离线与实时分别落盘，按同一`recording_id`关联，建议保存`realtime_online.json`和`final_offline.json`。各自保存真实`version`、`algorithm_version`、`model_sha256`、窗口时间和质量状态，记录结果来源。重新离线分析时保留必要版本记录，不覆盖实时原始结果。

采集有真实中断时明确分段，不无说明拼接缺口。在线reset后窗口时间重新从0计，App需加上该段的会话时间偏移；离线分段结果也按同一时间轴拼接显示。全量重跑应在后台线程进行，不能卡住主界面。

现有离线函数没有逐窗进度回调。App可以先使用不确定进度的加载态；需要百分比时另行增加独立接口，不能用虚假百分比，也不能为进度把非因果离线算法切成互不相关的小片段而改变结果。

## 返回数据与JSON

保留约定的`version/model_sha256/fs_in/fs_model/window_s/step_s/windows`。逐窗为`t_end/bpm/confidence/status`，在线另有分支/恢复信息。窗长8秒、步长2秒，`t_end`是窗末时间，不是中心；中心时间为`t_end-4`。缺失BPM为null，质量分不是正确概率。

ACC统一接收g，CSV/UDP原始mg在调用前除1000；已经为g的输入不再次除。模型通过模块自身路径读取各自资产，不能依赖当前工作目录选择模型。

Kotlin片段回放/离线调用：

```kotlin
val onlineModule = python.getModule("ssa_online_adapter")
val offlineModule = python.getModule("ssa_adapter")
val result = offlineModule.callAttr("analyze", fullPpg, fullAccG, fs, fullPpg2)
val jsonText = python.getModule("json").callAttr("dumps", result).toString()
```

Kotlin原生125 Hz连续调用：

```kotlin
// 保存该对象，整场连续记录复用
val onlineSession = python.getModule("v6_session").callAttr("OnlineV6Session")
val result = onlineSession.callAttr("push", newSamples5ByN125Hz)
val jsonText = python.getModule("json").callAttr("dumps", result).toString()
// 真正切换记录或采集中断时调用onlineSession.callAttr("reset")
```

直接对Python字典toString不是严格JSON。Android构建和上机性能未验证，NumPy/SciPy固定依赖需在目标Chaquopy环境验证。

## 验收规则

在线入口更名后，要求其数值与原在线V6一致；离线SSA按自己的原始样例验收。分别检查各自JSON字段、时间轴、异常输入、确定性、模型哈希及同进程导入隔离。在线125 Hz任意分块应与同算法整段输入一致，不把两套不同算法拿来做此检查。

**在线与离线允许不同，不设置平均差3 BPM以内的门槛。**两者与ECG参考的MAE/RMSE分别评估，不能用两算法相互接近代替准确性。离线曲线更平滑也不自动意味着更准确。

目标手机需验证在线处理能否满足2秒节拍、较慢调用耗时和内存，以及运动结束后本地全量分析耗时。文件处理完成后再切换默认曲线，不删除实时追溯数据。此文规定App侧行为，本模型包不包含页面或存储代码。
