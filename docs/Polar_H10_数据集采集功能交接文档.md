# Polar H10 + ESP32 数据集采集功能交接文档

## 1. 文档目的

在现有 PPG 运动记录 App 的基础上，增加独立的“数据集采集”功能。该功能用于同步采集 Polar H10 ECG 与 ESP32 PPG/ACC 原始数据，完成手机端时间标记、双设备数据对齐、质量记录和数据集导出。

本功能只负责：

- Polar H10 BLE 数据接收；
- ESP32 UDP 数据接收；
- 双设备时间轴建立与对齐；
- 原始数据保存；
- 数据集 CSV/ZIP 导出。

本功能不负责：

- 手机端实时心率模型；
- 手机端离线 SSA 模型；
- PPG 去伪影；
- 运动报告；
- AI 建议。

后续在电脑端或其他离线环境中，将导出的数据输入离线模型，计算去除运动伪影后的 PPG 心率，并与 Polar H10 参考心率比较。

## 2. 已知项目资料与地址

### 2.1 项目内资料

| 内容 | 地址 | 用途 |
|---|---|---|
| 项目说明 | `README.md` | 现有 CSV 导入、记录和模型链路概览 |
| 硬件采集交付 | `docs/A交付-v0.3.0硬件采集验收.md` | UDP 9000、ESP32 协议、采集归档、时间轴和缺口规则 |
| 在线模型交付 | `docs/A交付-v0.4.0在线模型与连续重采样.md` | 在线模型现状；数据集模式应绕开这条链路 |
| 原始 CSV 导出 | `docs/A交付-v1.6.0原始样本CSV导出.md` | 当前 `samples.csv` 和原始 CSV 导出格式 |
| 功能变化记录 | `docs/变化.md` | 实时结果与离线最终结果的产品背景 |
| UDP 接收实现 | `app/src/main/java/com/zelvia/ppg/modelcheck/UdpCapture.java` | UDP 监听、解析、时间轴和文件落盘 |
| 原始 CSV 导出实现 | `app/src/main/java/com/zelvia/ppg/modelcheck/RawCsvExporter.java` | 当前普通记录的 CSV 导出，不直接复用为数据集导出 |
| 主界面 | `app/src/main/java/com/zelvia/ppg/modelcheck/MainActivity.java` | 首页、底部导航、普通运动采集流程 |
| 报告界面 | `app/src/main/java/com/zelvia/ppg/modelcheck/ReportActivity.java` | 当前运动报告和导出入口 |
| 在线运行时 | `app/src/main/python/online_runtime.py` | 数据集模式不得初始化或调用 |
| 离线分析 | `app/src/main/python/session_analysis.py` | 数据集模式不得调用 |

### 2.2 Polar 官方资料

| 内容 | 地址 | 已知信息 |
|---|---|---|
| Polar BLE SDK | [GitHub: polarofficial/polar-ble-sdk](https://github.com/polarofficial/polar-ble-sdk) | Android SDK、H10 在线 ECG/HR 数据流和示例 |
| H10 产品说明 | [PolarH10.md](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/products/PolarH10.md) | ECG 约 130 Hz；HR/RR 约 1 Hz；支持在线数据流 |
| 在线数据流 API | [PolarOnlineStreamingApi](https://polarofficial.github.io/polar-ble-sdk/polar-sdk-android/com/polar/sdk/api/PolarOnlineStreamingApi.html) | ECG、HR 等在线流接口 |
| SDK 功能枚举 | [PolarBleSdkFeature](https://polarofficial.github.io/polar-ble-sdk/polar-sdk-android/com/polar/sdk/api/PolarBleApi.PolarBleSdkFeature.html) | 检查 ECG、HR 等功能支持 |
| 时间系统说明 | [TimeSystemExplained.md](https://github.com/polarofficial/polar-ble-sdk/blob/master/documentation/TimeSystemExplained.md) | H10 设备时间以 2000-01-01 为 epoch；ECG 时间戳为纳秒级设备时间 |
| Polar 开发者页面 | [Polar Developers](https://www.polar.com/us-en/business/developers) | 官方 SDK 和实时生理数据能力说明 |

注意：当前项目 `minSdk` 为 26，Polar 官方 Quickstart 当前资料要求或示例使用 `minSdk 33`。接入前必须实际验证 SDK 版本与项目最低系统版本的兼容性，不能只依据示例配置判断。

## 3. 总体产品结构

底部导航增加第三个入口：

```text
运动      采集      记录
```

- **运动**：保留当前普通运动记录、实时参考和最终报告；
- **采集**：新增 Polar H10 + ESP32 数据集采集工作台；
- **记录**：查看普通运动记录和数据集采集记录。

不在 App 首次启动时强制用户选择“运动”或“采集”模式。默认进入现有“运动”页面，研究人员通过底部“采集”进入数据集功能。

## 4. 数据流和职责边界

```text
Polar H10 ── BLE ──┐
                    ├── Android 数据集采集模式 ── 时间标记/对齐 ── CSV/ZIP
ESP32 ───── UDP ───┘
```

数据集模式的处理顺序：

1. 连接并确认 Polar H10；
2. 连接并确认 ESP32 UDP 数据流；
3. 记录手机单调时钟锚点；
4. 同时接收 BLE ECG/HR/RR 与 UDP PPG/ACC；
5. 为两路数据保留设备时间、手机时间、序号和质量状态；
6. 结束采集后检查持续时间、缺口和断连；
7. 导出原始数据集 ZIP；
8. 后续离线工具再计算 PPG 心率并与 Polar 参考心率比较。

## 5. 任务一：采集页面前端与 Polar H10 BLE 接收模块

### 5.1 页面入口

在 `MainActivity` 当前底部“运动/记录”导航基础上增加“采集”Tab。前端与“运动”页面风格大体一致，固定运动标签从慢跑跳绳等改为“静坐，打字，走路，剧烈运动”

### 5.2 采集页面状态

#### 采集前

页面标题：

```text
数据集采集
记录 PPG、ACC 与 Polar ECG 原始数据
```

设备状态卡：

```text
Polar H10       未连接 / 连接中 / 已连接 / 数据流中 / 已断开
ESP32 PPG设备   未连接 / 监听中 / 已连接 / 数据流中 / 已断开
数据同步        未开始 / 检查中 / 稳定 / 有偏移 / 不可用
```

采集前检查项：

- Polar H10 是否已连接；
- ECG 数据是否持续到达；
- ESP32 UDP 是否持续到达；
- 两路数据最近一次到达时间；
- 当前 ECG 和 PPG/ACC 采样率；
- 是否存在未处理的断连或缺口。

主按钮：

```text
开始采集
```

只有两路设备都达到可采集状态时才启用。

#### 采集中

显示：

- 采集状态：数据集采集中；
- 采集时长；
- Polar H10 ECG 接收速率；
- Polar HR/RR 接收状态；
- ESP32 PPG/ACC 接收速率；
- UDP 丢包或时间缺口计数；
- BLE 断连状态；
- 时间同步状态；
- 原始文件写入状态。

禁止显示或调用：

- 实时 PPG 心率；
- 在线 SSA 结果；
- 离线 SSA 结果；
- 去伪影波形；
- AI 建议。

主按钮：

```text
结束采集
```

采集期间建议保持 App 前台并保持屏幕常亮。若需要锁屏后持续采集，应将采集任务迁移到 Android 前台服务，并以通知显示采集状态。

#### 采集结束

显示采集摘要：

```text
采集完成
有效时长：xx:xx
Polar ECG：完整 / 有缺口
ESP32 PPG/ACC：完整 / 有缺口
BLE断连：x次
UDP缺口：x段
时间同步：稳定 / 需复核
```

按钮：

```text
导出数据集
重新采集
```

### 5.3 Polar H10 BLE 接收模块要求

建议使用 Polar 官方 Android BLE SDK，不在第一版自行实现 H10 私有协议。

模块职责：

1. 扫描、发现和连接 Polar H10；
2. 显示设备名称、设备标识和连接状态；
3. 订阅 ECG 数据流；
4. 订阅 Polar HR/RR 数据流；
5. 接收并解析 ECG 样本、设备时间戳和采样率；
6. 接收并保存 Polar 输出的 HR/RR；
7. 将原始回调转换为线程安全的采集记录；
8. 记录连接、断连、重连、流启动失败和数据异常；
9. 结束采集时停止流并释放 BLE 资源。

建议定义独立接口，避免让 `MainActivity` 直接处理 BLE 回调：

```text
PolarH10Manager
    connect(deviceId)
    startEcgStream(listener)
    startHrStream(listener)
    stopStreams()
    disconnect()
```

回调数据至少应包含：

```text
stream_type
device_timestamp
phone_monotonic_ns
sample_sequence
sample_rate_hz
value
unit
valid
```

ECG 单位统一保存为 `µV`。Polar HR 使用 `bpm`，RR 使用 `ms`。

### 5.4 Android 权限和兼容性

需要根据目标 Android 版本处理蓝牙权限，包括 Android 12 及以上的扫描和连接权限。还要验证：

- SDK 实际支持的最低 Android 版本；
- 项目 `minSdk 26` 是否需要升级；
- BLE 扫描是否需要位置权限；
- 用户拒绝权限后的页面状态；
- H10 已被其他手机或 Polar App 占用时的提示；
- 屏幕熄灭和 App 切后台时的数据流行为。

## 6. 任务二：双设备时间对齐与数据集 CSV 导出

### 6.1 时间源设计

必须同时保存三类时间信息：

1. **手机单调时间**：用于本次 App 会话内排序、计算间隔和判断断连；
2. **Polar H10 设备时间**：用于保留 ECG 的原始设备时间；
3. **ESP32 设备时间或样本序号**：用于恢复 PPG 的真实采样顺序。

当前 ESP32 格式为：

```text
PPG:red_ac,ir_ac,ax_mg,ay_mg,az_mg
```

该格式没有样本序号或设备时间。若能修改 ESP32 固件，建议增加序号或设备相对时间，例如：

```text
PPG:sequence,t_device_ms,red_ac,ir_ac,ax_mg,ay_mg,az_mg
```

如果暂时不能修改固件，则继续使用当前格式，但必须将 PPG 时间轴标记为“根据手机接收时间和 100 Hz 样本序号重建”，并在 `session.json` 中记录同步精度有限。

### 6.2 对齐策略

第一阶段只做数据采集级对齐，不在手机端计算 PPG 心率。

每个样本都映射到：

```text
session_time_s
```

推荐流程：

1. 开始采集前建立手机单调时钟锚点；
2. 记录第一批有效 Polar ECG 的设备时间和手机时间；
3. 记录第一批有效 ESP32 样本的手机时间和样本序号；
4. 运行期间持续保存两路手机单调时间；
5. 结束时计算两路相对会话时间；
6. 对缺口、断连和时间跳变单独标记；
7. 不为了对齐而插值、复制或伪造原始样本。

之后电脑端按相同时间窗口计算 PPG 心率和 Polar 参考心率，例如：

```text
20–28 s窗口
PPG模型心率：142 bpm
Polar参考心率：139 bpm
误差：3 bpm
```

不要在手机端把 100 Hz PPG 和 130 Hz ECG 强行重采样到同一行表格。原始数据保持各自采样率，窗口级比较由后续离线工具完成。

### 6.3 数据集导出结构

导出 ZIP 至少包含三类主要信号 CSV 和 `session.json`，并附带事件与 ESP32 原始数据报，便于数据质量复核和协议问题追踪：

```text
dataset_<recording_id>.zip
├── esp32_ppg_acc.csv
├── polar_ecg.csv
├── polar_hr_rr.csv
├── events.csv
├── esp32_packets.csv
├── esp32_raw.bin
└── session.json
```

#### `esp32_ppg_acc.csv`

```csv
session_time_s,esp_device_time,phone_monotonic_ns,ppg_red,ppg_ir,acc_x_g,acc_y_g,acc_z_g,udp_sequence,valid
```

如果现有 ESP32 没有设备时间或序号，对应列保留空值，并在 `session.json` 中说明。

#### `polar_ecg.csv`

```csv
session_time_s,polar_device_time,phone_monotonic_ns,ecg_uv,sequence,valid
```

#### `polar_hr_rr.csv`

```csv
session_time_s,polar_device_time,phone_monotonic_ns,heart_rate_bpm,rr_ms,valid
```

#### `session.json`

至少包含：

- recording_id；
- 采集开始和结束时间；
- 采集时长；
- ESP32 采样率和协议版本；
- Polar ECG 采样率；
- 单位说明；
- App、固件和 SDK 版本；
- 时间对齐方法；
- 是否修改 ESP32 协议；
- BLE 断连记录；
- UDP 缺口记录；
- 无效样本数量；
- 导出状态；
- 数据质量等级。

### 6.4 导出要求

- 导出前关闭两个数据流；
- 确保文件写入完成后再允许分享或保存；
- 原始数据文件不可被导出过程改写；
- UTF-8 编码；
- CSV 第一行固定列名；
- 数值使用统一小数格式；
- 缺失值留空或使用明确的 `valid=0`，不可填 0 冒充真实信号；
- 记录断连和缺口，不静默删除缺口；
- 导出失败时保留 App 内部采集归档；
- 导出文件名包含 recording_id 和采集日期。

## 7. 与现有代码的集成边界

建议新增独立类，而不是直接改写普通运动分析流程：

```text
DatasetCaptureActivity 或 DatasetCaptureFragment
DatasetCaptureController
PolarH10Manager
DatasetUdpCapture
DatasetTimelineAligner
DatasetArchive
DatasetExporter
```

现有 `UdpCapture` 可以复用 UDP 解析器和文件写入思想，但数据集模式必须移除以下副作用：

- 不创建 `OnlineCapture`；
- 不调用在线模型；
- 不写入 `realtime_online.json`；
- 不调用 `session_analysis.analyze_capture`；
- 不生成普通运动报告；
- 不向 AI 发送任何数据。

普通运动模式和数据集模式应共享底层 UDP 解析工具，但拥有独立的会话控制器、文件格式和结束流程。

## 8. 验收标准

### 页面验收

- 底部存在“运动 / 采集 / 记录”三个入口；
- 采集页面能分别显示 Polar H10 和 ESP32 状态；
- 未连接两路设备时不能开始完整数据集采集；
- 采集期间显示时长、数据流状态和缺口状态；
- 采集页面不显示任何 SSA 或 AI 结果；
- 结束后可导出数据集 ZIP。

### 采集验收

- H10 ECG 数据持续接收；
- H10 HR/RR 数据持续接收；
- ESP32 PPG/ACC 数据持续接收；
- 两路数据均保存原始设备时间和手机单调时间；
- BLE 断连后能记录事件；
- UDP 缺口后能记录事件；
- App 退出或异常时能明确标记记录未完成；
- 不能把缺失样本填成 0 或伪造为连续数据。

### 导出验收

- ZIP 包包含三份 CSV 和一个 `session.json`；
- CSV 可被 Python、MATLAB 或后续离线模型读取；
- ECG、PPG、ACC 保持各自原始采样率；
- 时间轴可以恢复两路数据的相对位置；
- 能根据窗口时间计算 PPG 与 Polar 参考心率误差；
- 普通运动记录流程不受影响。

### 长时间实测

至少进行以下测试：

- 1 分钟静止采集；
- 5–10 分钟连续运动采集；
- Polar H10 中途断开后重连；
- ESP32 中途停止发送后恢复；
- 手机切换 Wi-Fi 或屏幕熄灭；
- 两路设备同时运行时检查 CPU、内存、温度和文件完整性。

## 9. 当前未决问题

1. 是否可以修改 ESP32 固件，增加样本序号或设备相对时间？
2. 目标 Android 手机系统版本是否满足 Polar SDK 的实际要求？
3. 是否需要支持锁屏后台连续采集？
4. Polar 参考心率最终采用 H10 的 HR/RR 输出，还是由保存的 ECG 在电脑端重新检测 R 峰？
5. 数据集是否需要记录运动类型、受试者编号、设备编号和实验条件？
6. 采集结束后是否自动导出，还是由用户手动选择保存位置？

## 10. 研究数据语义

后续论文或数据集说明建议使用：

```text
ESP32原始PPG/ACC数据
Polar H10 ECG参考数据
Polar H10参考心率
PPG模型估计心率
运动伪影抑制后的PPG心率
```

不要在手机端把尚未经过离线模型处理的 PPG 称为“去伪影信号”，也不要把缺口数据填补后作为真实采样数据。手机端输出的是原始同步数据集，模型评价在后续离线阶段完成。

## 11. 本轮实现进度（2026-10-29）

### 已写入项目

- `PolarH10Manager` 保持 Polar 官方 SDK BLE 扫描/连接、ECG、HR/RR 接收；按批次设备时间或 130 Hz 样本间距映射到手机单调时钟。
- 新增 `DatasetUdpCapture` 和 `DatasetUdpParser`，独立监听 UDP 9000，支持跨数据报半行、每包多行、2/5字段协议、非 ASCII/非法数值计数和来源地址隔离；不调用 Chaquopy、在线模型或离线分析。
- 新增 `DatasetCaptureSession`，用有界队列和单独写入线程保存 PPG/ACC、Polar ECG、HR/RR、事件、UDP 包索引和原始数据报；周期刷新以缩小进程异常时的尾部损失。
- 新增 `DatasetExporter`，管理数据集记录、启动时标记中断会话，并通过 Android 系统文档选择器导出 ZIP。
- 采集页现有“连接两台设备 / 等待稳定 / 开始采集 / 结束采集”流程；开始前要求 Polar ECG、Polar HR/RR 与 ESP32 UDP 数据持续新鲜并稳定 3 秒。采集中保持屏幕常亮，切后台或离开页面时结束并标记中断。
- “记录”页将数据集记录独立列出，展示质量摘要并可重试导出。普通运动记录和数据集归档分开管理。

### 导出内容与限制

ZIP 包含 `esp32_ppg_acc.csv`、`polar_ecg.csv`、`polar_hr_rr.csv`、`events.csv`、`esp32_packets.csv`、`esp32_raw.bin` 和 `session.json`。PPG/ACC 单位和 ECG/HR/RR 单位在 CSV 与元数据中明确；无效 ACC 留空并用 `acc_valid` 标记，不填零。没有人工插值。

ESP32 固件仍使用 `PPG:red_ac,ir_ac,ax_mg,ay_mg,az_mg`，缺少设备时间戳和样本序号；PPG 时间用手机单调时间与标称 100 Hz 估算。明显 UDP 停顿会留下估算缺口与事件，但短缺失、重排和传输抖动无法精确区分。Polar ECG 设备时间戳也单独保留。该数据应作为采集级对齐，不应宣称为硬件时钟同步。

### 当前验证状态

- 最近一次 `build-apk.ps1` 成功，应用已安装并能在手机启动。
- 主机回归测试已验证 UDP 多行/拆包、2/5字段、非法输入后的恢复、UDP 长停顿估算；数据归档测试验证 ACC mg 到 g、ECG/HR/RR 输出、断连/缺口事件、ZIP 文件清单、异常退出恢复和 ZIP 不带模型结果。
- 真机页面和 Polar/ESP32 双设备状态尚未完成本轮复验：手机锁屏时无法进入采集页面；此前一次真机测试已确认 Polar H10 能进入 ECG 与 HR 数据流，但尚未用这版代码重新复核。实际 ESP32 发包、长时间采集、系统文件选择器写入和真机解压 ZIP 仍需真机验收。
