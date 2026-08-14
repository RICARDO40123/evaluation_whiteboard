# 会议纪要 MOS 评估系统 — 迭代计划

> 维护人：evaluation_whiteboard 项目
> 更新日期：2026-08-13
> 用途：记录已完成的修复与待做的改进项，作为后续开发的任务清单和设计依据。

## 1. 状态总览

| 档 | 事项 | 状态 | 工作量 |
|----|------|------|--------|
| 立刻 | ① MOS 一致性（报告/判定统一用四维平均） | ✅ 已完成 | — |
| 立刻 | ② 语言可配置 / 自动检测 | ✅ 已完成 | — |
| 立刻 | ③ 输出 clamp + 结构校验 | ✅ 已完成 | — |
| 立刻 | ④ LLM 失败自动重试 2-3 次 | ✅ 已完成 | — |
| 清理 | 删除 `mos_metrics.py` 空壳（Metric 抽象未实装，避免死代码误导评审） | ✅ 已完成 | — |
| 近期 | ⑤ 多裁判/多采样取均值 + 报 std | ✅ 已完成（A 多采样实跑通过；B 多裁判已接线，需 `.env` 配 OPENAI_MODEL_2/3） | 2-4 小时 |
| 近期 | ⑥ 结果存 prompt 版本 + 输入 hash | ✅ 已完成（`PROMPT_VERSION` + `compute_input_hash`，结果带 `meta`，报告含评估配置段） | 1-2 小时 |
| 近期 | ⑦ config schema 校验 | ✅ 已完成（utils/config_validation.py，启动时 fatal 退出 / warning 提示） | 约 1 小时 |
| 中期 | ⑧ 待办提取准确率指标 + 人工一致性 Kappa | ⏳ 待做（⑧.1 第一版规格已定稿，见 §3） | 指标 1 天 / 校验 0.5 天 |

### 已完成项（①-④）验证摘要

- ① `format_mos_result` 增加 `mos_score` / `language` 参数，报告与 `check_mos_requirement` 共用 `calculate_mos_score` 的计算值。实测：`mos_score == llm.overall_score == 四维平均`。
- ② `mos_standard.detect_language`（CJK 占比 ≥5% 判中文）+ `eval_config` 支持 `language: auto/chinese/english`（`MeetingInput` 已加字段）。
- ③ `validate_and_normalize_result`：四维补齐、分数 clamp 到 [1,5] 保留 1 位小数、重算 overall、列表字段强制 list。**注意行为**：缺失/非法维度按 1.0 处理（比之前"静默忽略"更保守，会拉低 MOS 暴露问题）。
- ④ `judge_vision.evaluate` 加 `max_retries=3` + 指数退避；重试耗尽返回 `error` 标记，`start_eval` 检测到即跳过该会议，不再产出 0.0 分假报告。

### 全局约定

- 所有新逻辑必须在 `tests/` 下补离线测试（pytest），**不能依赖真实 LLM**（mock 掉 judge）。
- 结果文件向后兼容：只新增字段，不改现有 `output/*.json` 的既有结构。
- 凡改动 `mos_standard` 的 prompt 模板，必须同步 bump `PROMPT_VERSION`（见 ⑥），保持结果可比。

---

## 2. 近期档

### ⑤ 多裁判 / 多采样取均值 + 报 std

**目标**：量化单次 LLM 打分的方差，避免"一次运气分"直接当结论。

**两种模式（可配置，先做 A）**：

- **A. 多采样（同模型，推荐先做）**：同一 judge 跑 K 次，`temperature` 提高（如 0.7）以引入方差，各维度取均值 ± 标准差。零额外配置。
- **B. 多裁判（不同模型）**：`.env` 增加 `OPENAI_MODEL_2` / `OPENAI_MODEL_3`，不同模型各跑一次再平均。更抗模型偏差，成本 ×N 且需多套 key 可用。

**设计**：

- `evaluator.evaluate_sample(sample, n_samples=1, sampling_temperature=0.7)`：`n_samples > 1` 时循环调用 `self.judge.evaluate`，丢弃带 `error` 的样本，至少保留 1 个有效样本。
- `judge_vision.evaluate` 支持按调用覆盖 temperature（`client.chat.completions.create` 已按调用传温度，加一个入参即可）。
- 聚合逻辑：
  - 每维度：`mean ± std`（1 位小数）。
  - `mos = 各维度均值再平均`；`mos_std = 各维度 std 的均值`。
  - 置信标记：任一维度 `std > 0.5` → `confidence='low'`，否则 `'high'`。
- 结果新增字段：`judge_stats: {n_samples, mos_mean, mos_std, dim_std: {维度: std}, confidence}`。
- 报告头部加一行：`MOS 4.38 ± 0.21（3 次采样）`；low 置信时追加 `⚠️ 分数波动大，建议复核`。
- 注意：⑥ 的输入 hash / meta 需包含 `n_samples` 与 `sampling_temperature`。

**涉及文件**：`evaluator.py`（聚合）、`judge_vision.py`（温度入参）、`mos_standard.py`（`format_mos_result` 展示统计）、`start_eval.py`（读 config `n_samples`）。

**验收标准**：同会议 `n_samples=3` 产出含 std 与 confidence 的报告；构造 std 大的样本能触发 low 提示；单次模式（默认）行为与现在完全一致。

### ⑥ 结果存 prompt 版本 + 输入 hash

**目标**：历史结果可复现、可比；改 prompt/模型后能一眼看出"这批次结果来自哪个版本"。

**设计**：

- `mos_standard.py` 顶部加 `PROMPT_VERSION = "v1.0"`（改 prompt 模板必须手动 bump）。
- 输入指纹：`sha256(asr + minutes + frames路径列表 + prompt_version + model + temperature [+ n_samples + sampling_temperature])` 取前 12 位。
- `evaluator.evaluate_sample` 在 result 写入 `meta: {prompt_version, model, temperature, input_hash}`（`judge_vision.get_config()` 已有，可拿 model/temperature）。
- `format_mos_result` 报告头部加一行"版本与指纹"。

**涉及文件**：`mos_standard.py`、`evaluator.py`、`mos_standard.py::format_mos_result`。

**验收标准**：改任一输入（文本/路径/模型/温度/版本）hash 必变；相同输入 hash 稳定不变。

### ⑦ config schema 校验

**目标**：启动即拦截"`whiteboard_frames` 写成字符串"这类类型错误（历史事故），缺文件时给出明确提示。

**设计**（零依赖，不引入 pydantic）：

- 新建 `utils/config_validation.py`（`utils/` 目录现为空，README 已引用 `utils/helpers.py`，借此落地）：`validate_configs(configs) -> list[dict]`，逐项校验并收集错误。
- 校验项：
  1. `configs` 是 list，每个元素是 dict。
  2. 必填 `meeting_id` / `asr_file` / `minutes_file` 为非空字符串。
  3. `whiteboard_frames`：若存在则必须是 `list[str]`（类型错误 → **fatal**，报出下标与修复提示）。
  4. `language` ∈ `{auto, chinese, english}`。
  5. 文件存在性：`asr_file`/`minutes_file` 缺失 → **fatal**；图片帧缺失 → **warning**（打印但继续）。
- `start_eval.py` 在 `load_config` 后立即调用，存在 fatal 则打印可读错误并退出。

**涉及文件**：`utils/config_validation.py`（新）、`start_eval.py`、`README.md`。

**验收标准**：用"字符串版 `whiteboard_frames`"的配置启动即报错并指出问题项；缺 asr 文件同样被拦。

---

## 3. 中期档

### ⑧.1 待办提取准确率（独立指标，不进四维 MOS）

**目标**：把工业标准 `focus_areas` 里的"待办提取准确性"变成可量化指标。

**背景**：`MOS_SCORING_STANDARD.common_issues` 11 条里有 6 条直接与待办相关，但当前系统只在 prompt 里让 LLM"关注"待办，不打分、不单独检测。

**已定决策**：独立模块实现（**不**做进 `mos_metrics.py`——该空壳文件已于 ① 删除），不碰四维 MOS 口径。

#### 第一版规格

**1. ActionItem 结构（schema 校验，复用 ③/④ 的校验+重试模式）**

```json
{ "action": "跟进某方确认预算", "owner": "张三", "deadline": "本周五" }
```

| 字段 | 必填 | 说明 |
|------|------|------|
| `action` | ✅ | 待办动作描述，非空字符串 |
| `owner` | ❌ | 负责人，可空 |
| `deadline` | ❌ | 截止时间，可空（"待定"也算一个合法值） |

非法元素（action 为空）直接丢弃并记录数量。

**2. 数据流（每会议 2~3 次 LLM 调用）**

```
① 判定开关：config 里 `check_action_items: true` 或提供了 `gold_action_items` 才跑，否则跳过（默认不开，控制成本）

② 抽取：LLM 从「生成的纪要」抽待办列表（1 次调用）
        → 结构化 JSON 数组 + schema 校验 + 失败重试

③ 参考集（二选一）：
   - 有 gold_action_items → 用它（人工标注，强参考）
   - 没有 → 从 ASR 抽取（弱参考，标记 reference_source: "asr_weak"，诚实标注自洽偏差）

④ 匹配：抽取集 vs 参考集，LLM 判两两是否"同一待办"
        → 用【批量 prompt 一次返回匹配矩阵】，避免 O(n²) 次调用（固定 1 次）
        → 容忍同义措辞（"跟进A方" 与 "联系A方确认" 判同一）

⑤ 指标：precision / recall / f1（二值匹配，partial credit 留到第二版）
   precision = 匹配上的抽取待办数 / 抽取待办总数
   recall    = 匹配上的参考待办数 / 参考待办总数
   f1        = 2PR / (P+R)
```

**3. 结果字段**：`action_item_accuracy: {enabled, precision, recall, f1, extracted: [...], reference: [...], reference_source, unmatched_extracted, unmatched_reference}`

**4. 报告**：新增一节「待办提取准确率」，表格展示 P/R/F1 和未匹配的待办。

**5. 失败处理**：
- 抽取调用全部失败 → `enabled: true, error: "抽取失败"`，不输出指标
- 参考集为空（gold 无 + ASR 也没抽到）→ `error: "无法建立参考集"`

**6. 明确不做（第一版）**：不进四维 MOS；不做 embedding 相似度 / 去重模糊逻辑；不做 partial credit；不默认每次评估都跑。

**验收标准**：
1. 用 2 个含 `gold_action_items` 的样例，P/R/F1 数值可手算核对
2. 无 gold 时走弱参考并明确标记 `reference_source: "asr_weak"`
3. 匹配能容忍同义措辞差异
4. 不开开关时不产生任何额外 LLM 调用

**涉及文件**：`action_item_metric.py`（新）、`mos_standard.py`（抽取/匹配 prompt + schema）、`evaluator.py`（MOS 评估后调用）、`start_eval.py`（读开关/gold）、`dataset.py`（`gold_action_items` 字段）、`tests/test_action_item_metric.py`

**工作量**：约 1 天

### ⑧.2 人工一致性校验（Kappa）

**目标**：用人工评分证明"LLM 裁判的分数可信"——这是拿它背书线上纪要质量的必要条件。

**设计**：

- 抽样 ≥10 个会议；人工对每份纪要打 4 维分 + 整体分（1-5），存 CSV：`human_labels.csv`（`meeting_id, informativeness, relevance, fluency, coherence, overall`）。
- 新脚本 `human_agreement.py`：
  - 分数粗分桶（如 `[1,2] [2,3] [3,4] [4,5]`）→ **Cohen's Kappa**（每维度 + 整体）。
  - 连续分 → **Spearman** 相关系数。
  - 输出表格：`维度 | Kappa | Spearman | n`。
- 结论写入 README，作为裁判可信度证据。

**涉及文件**：`human_agreement.py`（新）、`requirements.txt`（可能引入 `scipy` 用于相关性检验；`pandas`/`openpyxl` 现未被使用，可在此复用）。

---

## 4. 实施顺序建议

```
⑦ config 校验（15 分钟量级，零风险）
   ↓
⑥ prompt 版本 + 输入 hash（为后续结果可比打底）
   ↓
⑤ 多采样 + std（依赖 ⑥ 的 meta，需把 n_samples 计入 hash）
   ↓
⑧.1 待办准确率指标（最大块）
   ↓
⑧.2 人工一致性 Kappa（需人工标注，可与 ⑧.1 并行准备标注模板）
```

- ⑦⑥ 很小且独立，先做，建立"启动即校验、结果可复现"的基线。
- ⑤ 排在 ⑥ 后，因为 `judge_stats` 与 `n_samples` 需要进 meta/hash。
- ⑧.2 依赖人工产出标注，周期不可控，建议尽早把标注模板发出去，与 ⑧.1 开发并行。

## 5. 测试约定

- 新增 `tests/` 目录，使用 pytest；所有 judge 调用 mock 掉，离线可跑。
- ⑤ 至少覆盖：聚合正确性、std/confidence 计算、单次模式兼容。
- ⑥ 至少覆盖：hash 敏感性（任一输入变化 hash 必变）、meta 写入。
- ⑦ 至少覆盖：类型错误、缺字段、缺文件三种场景。
- ⑧.1 至少覆盖：schema 校验、匹配判定、P/R/F1 数值正确（用固定样例）。
