# B 交付物交接说明

版本：v3.0　日期：2026-10-19　配套压缩包：`交付物 .zip`

本文列出 B 交付给 A 的内容，按环节分成八部分，并说明每份文件是什么、对应哪一步。压缩包解压后，根目录即是本文（`B→A交接说明.md`）。

---

## 一、交接内容概览

本包是 B 负责部分的全部产出，覆盖「算法模型本体 → 契约 → 接入 → 调度 → 摘要 → AI → 中转 → 解析与测试」整条链路，另含 2026-10-19 新增的双模型架构（实时在线 + 离线）。共八块内容：

| 序号 | 内容 | 对应工作包 |
| --- | --- | --- |
| 1 | 算法模型本体（离线 SSA，ssa-1.0） | B2 |
| 2 | 模型契约与接入 | B1、B3 |
| 3 | 窗口调度 | B10 |
| 4 | 会话摘要 | B6 |
| 5 | AI 请求与提示词 | B1、B7 |
| 6 | 中转服务 | B8 |
| 7 | 文件解析与测试工具 | B9、B11 |
| 8 | 实时在线模型（SSA_online）＋双模型架构 | 新增（B12） |

---

## 二、交接物清单

### 1. 算法模型本体（离线 SSA，ssa-1.0）

位于压缩包 `SSA模型/`，是模型同学交付的**离线**算法包，运动结束后对整场数据做最终分析。

- `ssa_adapter.py` — 算法入口，提供 `analyze(ppg, acc, fs, ppg2)`。
- `model.npz` — 模型权重。
- `_ssa_hrt_r02/` — 算法核心实现。
- `config.json` — 模型配置。
- `requirements.txt` — 依赖清单（版本见「备注」）。
- `README.md` — 模型自带说明。
- `SHA256SUMS.json` — 模型文件校验值。
- `run_fixture.py` — 跑样例脚本。
- `samples/` — 冒烟样例（`generated_64hz_smoke_input.npz` 及期望输出），用于真机 M0 验证。
- `tests/`、`verification/` — 模型自带的测试与验证材料。`verification/` 内有一份旧版接口约定 `SSA接口约定_v1.0.md`，仅作参考，接口以本包根目录 `SSA接口约定.md` 为准。

### 2. 模型契约与接入

- `model-contract.md` — SSA 算法的完整契约：入口函数、输入 5 通道顺序、输出窗口/状态/时间戳的定义。已注明 SSA 为**离线分析模型**。
- `SSA接口约定.md` — App 侧接口约定（B1 冻结版）。
- `b3-chaquopy接入.md` — Chaquopy 嵌入 Python 算法的说明：gradle 配置、依赖版本、数组传法，以及 `analyze` 结果到 `HeartRatePoint` 的映射关系。已注明 SSA **只离线一次**。
- `params-hash.md` / `contract-params.json` — 模型文件哈希与冻结参数，用于核对模型文件。

### 3. 窗口调度

- `b10-窗口调度.md` — 窗口调度的设计说明（v2.0）：时间戳映射、预热、断流规则对实时与离线通用；实时改由 SSA_online，SSA 离线一次。

### 4. 会话摘要

- `b6-会话摘要.md` — `summarize` 的定义：起始/均值/最高/最低/结束/峰值位置/范围，以及「是否足够去问 AI」的判定条件。
- `b6_summarize.py` — 会话摘要的 Python 参考实现。

### 5. AI 请求与提示词

- `ai-request.md` — AI 请求结构（B1 冻结版）：`CoachRequest` 与 `SessionSummary` 的字段定义。
- `b7-ai提示词.md` — 系统提示词、5 组样例、禁用词、temperature=0.3。
- `b7_prompts.py` — 提示词与请求构造的 Python 参考实现。
- `b7-评审记录.md` — 提示词评审记录（5 样例通过）。

### 6. 中转服务

- `b8-relay/` — FastAPI 中转服务，接口 `POST /v1/coach`，SSE 流式返回。目录内含：
  - `main.py` — 服务实现
  - `README.md` — 使用说明
  - `requirements.txt` — 依赖清单
  - `.env.example` — 环境变量模板（真实 `.env` 含密钥，不入包、不入 git，由 B 部署时单独配置）
  - `smoke_test.py` — 冒烟测试

### 7. 文件解析与测试工具

- `import-format.md` — CSV/NPZ 导入格式定义。
- `b9-解析.md` — 解析规则与错误码。
- `b9-parsers/` — 解析器参考实现（`parsers.py`）与测试（`test_parsers.py`）。
- `b11-测试工具.md` — 测试工具使用说明。
- `b11-tools/fake_esp32.py` — 模拟手环 UDP 发送（100 Hz，可注入丢包/断流/乱码/跨包）。
- `b11-tools/fake_ai.py` — 本地假 AI，与真实中转服务同协议。
- `b11-tools/demo_60s.csv` + `demo_60s.expected.json` — 60 秒演示样例与期望输出（真实解析 + 真实算法算出，27 窗、约 72 BPM）。

### 8. 实时在线模型（SSA_online）＋双模型架构

位于压缩包 `SSA_online/`，是模型同学交付的**实时在线**算法包（在线 WFPV V6，接口版本 `ssa-online-v6-1.1`），运动中边采边算、增量出心率。

- `ssa_online_adapter.py` — 回放/调试入口 `analyze(ppg, acc, fs, ppg2=None)`（纯函数，64/100/125 Hz）。
- `v6_session.py` — 生产实时入口 `OnlineV6Session.push(samples)`（增量，125 Hz 连续）+ `reset()`。
- `model.npz` — 在线模型权重（与离线 `SSA模型/model.npz` **不是同一个文件，不要互相覆盖**）。
- `_v6/` — 在线算法私有核心。
- `requirements.txt` / `README.md` / `SHA256SUMS.json` / `run_fixture.py` / `samples/` / `tests/` / `verification/` — 依赖、说明、校验、样例与测试。

另有四份架构与证据文件（位于压缩包根目录）：

- `SSA_online接口约定.md` — 在线/离线调用边界、两个入口、125 Hz 重采样坑、落盘规范、验收规则。
- `SSA_online_delivery.json` — 验收证据（PASS、25 项测试、707 窗比对、哈希）。
- `SSA_online.zip` + `SSA_online.zip.sha256` — 模型同学原始交付归档及校验值，用于核对。
- `b12-双模型架构与离线切换.md` — 双模型架构总规：实时 + 离线、切换规则（离线覆盖实时、实时标「参考」、「已完成分析」过渡、不并排展示两条曲线）、落盘规范、页面更新要求。
- `交接表-双模型更新.md` — 本次架构更新的交接表（新增/改动/不变/新依赖/页面更新）。

---

## 三、备注

1. 算法运行环境依赖版本：`numpy==1.24.4`、`scipy==1.9.1`、Python 3.9.13。使用 numpy 2.x 时结果有极小漂移（约 0.0000003 BPM，对心率无实际影响，但会超过逐位校验容差）。
2. 离线模型文件 SHA-256：`bcaad63b7689466f329608e325802a306de98a4ca1710eee3471c74a76c9d511`；在线模型文件 SHA-256：`a3507cfeae1d4de5df5c270f19011f0936b88d777fbd500954dd9f2b4beb15ca`（接口版本 `ssa-online-v6-1.1`）。用于接入前核对模型文件。
3. 算法本体以本包 `SSA模型/`（离线）与 `SSA_online/`（在线）为准；两套 `model.npz` 同名但内容不同，接入时**分别放各自目录，不要互相覆盖**。
4. 在线连续入口 `OnlineV6Session.push` 只接收 125 Hz；64/100 Hz 原始采集流需要**有状态的上游重采样**（本包未实现，见 `SSA_online接口约定.md`）。

---

## 四、本次未包含、后续补充的内容

- **64/100 Hz → 125 Hz 有状态上游重采样器**（在线连续入口的前置依赖，需 A 或模型同学另行实现）。
- B4 / B5 真机一致性验证与性能测试结果（需真机环境，完成后补充）。
- B8 中转服务的部署地址（部署完成后提供）。
- B7 提示词真人评审结果（已产出 5 样例机器评审通过，真人评审待补充）。
