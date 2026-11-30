# SSA 与手机 App 的接口约定

版本：v1.0　　编写日期：2026-10-17

用途：模型同学按本文实现一个薄适配层，App 通过它调用 SSA。适配层负责把 App 给的原始数据变成算法需要的形状，App 不关心内部实现。

---

## 1. 交付物

请提供四样东西：

1. `ssa_adapter.py`：唯一入口 `analyze(...)`，见第 2 节；
2. `model.npz` 及它依赖的代码文件（保持现有目录结构即可）；
3. `requirements.txt`：固定 numpy、scipy 版本；
4. `README.md`：写明算法版本、参数、加速度单位、支持的采样率、已知限制。

另附一个 `run_fixture.py`，读取第 4 节的 npz 并输出第 3 节的 JSON，方便双方对结果。

---

## 2. 入口函数

```python
# ssa_adapter.py
import numpy as np

def analyze(
    ppg: np.ndarray,               # (N,) 主 PPG 通道，float32 或 float64
    acc: np.ndarray,               # (N, 3) 三轴加速度，单位 g，与 ppg 等长
    fs: float,                     # 原始采样率，当前会传 64 或 100
    ppg2: np.ndarray | None = None # 第二路 PPG，可为 None
) -> dict:
    ...
```

约定：

- 输入是**原始采样率**的数据，不需要 App 先重采样；内部按现有做法转到 125 Hz；
- `ppg2` 为 None 时，按现有做法把 `ppg` 复制成两路；
- 内部完成通道堆叠、重采样、滤波等全部预处理；
- 纯函数：不读文件、不写文件、不联网、不打印、不依赖全局可变状态；模型可以缓存，但必须只读；
- 不做线程假设：App 可能从后台线程调用，同一时刻只会有一个调用；
- 输入 `float32` 时内部转 `float64` 计算。

### 2.1 内部预处理（沿用现有做法）

现有 `ssa_prediction` 的做法是：

```python
signal = np.vstack([ppg, ppg if ppg2 is None else ppg2, acc.T])   # 5 × N
signal = resample_poly(signal, 125, fs, axis=1, padtype="line")    # 转到 125 Hz
```

适配层请沿用这套预处理，App 不做任何重采样或通道拼接。输出的窗口数与输入长度对齐；如果算法多算出一个尾部窗口，直接截掉，不要返回。

---

## 3. 返回值

```json
{
  "version": "ssa-1.0",
  "model_sha256": "…",
  "fs_in": 100.0,
  "fs_model": 125.0,
  "window_s": 8.0,
  "step_s": 2.0,
  "windows": [
    {"t_end": 8.0,  "bpm": 72.3, "confidence": 0.81, "status": "valid"},
    {"t_end": 10.0, "bpm": null, "confidence": 0.12, "status": "low_quality"}
  ]
}
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `t_end` | 窗口结束时刻，单位秒，以输入第一个样本为 0 |
| `bpm` | 该窗口心率；没有有效结果时为 null |
| `confidence` | 内部质量分，0 到 1；App 不展示 |
| `status` | `valid`、`low_quality`、`insufficient`、`error` 四选一 |

要求：

- 所有值必须是 Python 原生类型，能直接被 `json.dumps` 序列化（不要返回 `np.float32`）；
- `windows` 按时间升序；
- 数据长度不足一个窗口时返回空数组，不抛异常；
- 输入含 NaN 或全零时返回 `error` 或 `insufficient`，不能返回一个看似正常的 bpm；
- 同一个输入多次调用，结果必须完全一致。

---

## 4. 测试样例

项目 `samples/` 目录下有两份现成数据：

| 文件 | 内容 |
| --- | --- |
| `synthetic_smoke_input.npz` | `ppg`(3840)、`ppg2`(3840)、`acc`(3840,3)、`ppg_fs`=64、`acc_fs`=64 |
| `synthetic_smoke_estimate.npz` | 期望输出，含 `window_center_seconds`、`ssa_hr`、`final_hr` |
| `40min_sample.csv` | 2434 秒、100 Hz、单通道 `ppg0` 加 `ax/ay/az`（mg），附参考心率列 |
| `demo_60s.csv` | 上面这份的前 60 秒 |

第一份是硬性验收：

```text
analyze(ppg, acc, fs=64, ppg2=ppg2) 的 windows[i].bpm
应等于 synthetic_smoke_estimate.npz 的 ssa_hr[i]（允许浮点误差）
```

窗口中心与 `t_end` 的换算关系：`t_end = window_center_seconds + 4`。

第二份用于真实数据检查：把 `ppg0` 转成 `ppg`、`ax/ay/az`（mg）除以 1000 转成 `acc`（g），`fs=100`。结果不需要与文件里的 `心率_bpm` 完全一致（那是设备自带估计），但趋势应当一致。

---

## 5. 必须在 README 里回答的问题

1. 确认训练时加速度单位是 g（App 已统一：UDP 与 CSV 的 mg 除以 1000，NPZ 原样）；如果训练用的是 mg，必须提前说明；
2. 只给单路 PPG 时是否复制成两路，还是需要第二路真实数据；
3. 支持的采样率范围，64 与 100 是否都能直接吃；
4. 窗口长度和步长是否固定为 8 秒与 2 秒；
5. 内部是否还有随机性，如何保证确定性；
6. 单次调用耗时与内存占用（在电脑上测即可）。

---

## 6. App 侧如何使用

App 在 Kotlin 里通过 Chaquopy 调用，传入 `double[]`，适配层第一行统一转成 numpy：

```kotlin
val result = python.getModule("ssa_adapter")
    .callAttr("analyze", ppg, acc, fs, ppg2)
    .toString()
```

```python
ppg = np.asarray(ppg, dtype=np.float64)
acc = np.asarray(acc, dtype=np.float64).reshape(-1, 3)
```

所以适配层不要依赖命令行参数、环境变量或工作目录，模型路径用相对模块自身的绝对路径。

调用方式分两种，接口不变：

- 实时模式：每 2 秒把最近约 60 秒的数据传一次（100 Hz 下约 6000 点），不要传整场；
- 文件模式：整段数据一次传入，40 分钟约 24 万点。

函数本身无状态，实时模式每次重算尾部窗口即可。

---

## 7. 变更规则

- 算法或参数任何改动，升 `version` 并记录 `model_sha256`；
- 改动后必须重跑第 4 节两份样例；
- 输出字段只增不改，删字段或改语义必须双方确认。
