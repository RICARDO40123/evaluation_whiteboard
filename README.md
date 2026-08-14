# evaluation_whiteboard — 白板 Agent 会议纪要评估系统

基于 CloudVC AI 会议摘要待办 MOS 值打分标准的 LLM 评价系统，针对白板 Agent 生成的会议纪要进行多维度自动化评估。

## 🚀 快速开始

### 1. 环境准备

```bash
cd D:\ywc\Eval
.venv\Scripts\activate
pip install -r evaluation_whiteboard\requirements.txt
```

### 2. 配置模型

编辑 `.env` 文件（与项目同目录）：

```env
OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
OPENAI_MODEL=doubao-seed-2-0-lite-260428
OPENAI_TEMPERATURE=0.3
OPENAI_SSL_VERIFY=false     # 内网环境设为 false
```

### 3. 配置评估路径

#### 方式 A：使用 JSON 配置文件（推荐，支持批量评估）

编辑 `eval_config.json`，每个会议独立配置路径和可选的图片帧：

```json
[
  {
    "meeting_id": "高效工作技巧",
    "asr_file": "D:/path/会议1_asr.txt",
    "minutes_file": "D:/path/会议1_minutes.md",
    "whiteboard_frames": [
      "D:/path/frame1.png",
      "D:/path/frame2.png"
    ],
    "language": "auto",
    "n_samples": 3,
    "sampling_temperature": 0.7,
    "judge_models": ["primary", "model2"]
  },
  {
    "meeting_id": "项目评审",
    "asr_file": "D:/path/会议2_asr.txt",
    "minutes_file": "D:/path/会议2_minutes.md",
    "whiteboard_frames": [],
    "language": "auto"
  }
]
```

- `whiteboard_frames`：**选填**。有图片帧就传入数组，不配图传空数组 `[]` 或省略该字段。注意必须是**数组**，写成字符串会被当成文本描述而不是图片路径。
- `language`：**选填**。`auto`（默认，按 ASR 文本自动检测中英文）/ `chinese` / `english`。决定达标阈值（中文 > 3.6，英文 > 3.0）。
- `n_samples`：**选填**。每个裁判的采样次数，>1 开启**多采样**（提高温度引入方差，报告输出均值 ± 标准差）。默认 1。
- `sampling_temperature`：**选填**。多采样时的温度，默认 0.7。
- `judge_models`：**选填**。裁判面板（**多裁判**），值为 `"primary"` / `"model2"` / `"model3"`，对应 `.env` 的 `OPENAI_MODEL` / `OPENAI_MODEL_2` / `OPENAI_MODEL_3`。缺省只用主模型。多裁判 + 多采样可叠加（每裁判采样 `n_samples` 次）。
- 每加一个会议，多写一个对象即可。

> **启动自动校验**：`start_eval.py` 运行时会先检查 `eval_config.json`（必填字段、字段类型、`language` 枚举、文件是否存在）。写错会在**启动时直接报错并指出位置**，而不是跑到一半才崩或静默出错；图片帧缺失只警告、不阻断。

#### 两种多评估模式

默认是**单裁判单次打分**。为了降低单次 LLM 打分的偶然性，系统支持两种模式，可单独使用也可叠加：

**模式 A：多采样（同模型跑 K 次）** — 配置 `n_samples > 1`

- 同一个裁判模型跑 K 次，温度提高到 `sampling_temperature`（默认 0.7）引入方差。
- 各维度取**均值 ± 标准差**，结果里附 `judge_stats`（`n_runs` / `dim_std` / `confidence`），报告显示 `MOS 4.17 ± 0.30`。
- ✅ 优点：零额外配置，一个 API key 就能用。❌ 局限：同一模型若有系统性偏差，多次采样也消除不了。
- 适用：快速确认单次打分稳不稳，任何会议都可默认开 2-3 次。

**模式 B：多裁判（不同模型各评一次）** — 配置 `judge_models`

- 用多个**不同模型**各评一次（每个裁判再按 `n_samples` 采样），最后取平均。
- 需先在 `.env` 配置 `OPENAI_MODEL_2` / `OPENAI_MODEL_3`；未配置的裁判会被跳过并回退到主模型。
- ✅ 优点：抗单一模型的系统性偏差，分数更可信。❌ 局限：成本 ×模型数，需要多个可用模型。
- 适用：重要会议、要给线上纪要质量背书时，用多裁判取更可信的分数。

**置信度判定**：任一维度 `std > 0.5` 时报告标记 `confidence: low`（⚠️ 分数波动大，建议复核），否则 `high`。

#### 方式 B：Python API 调用

```python
from dataset import MeetingInput
from evaluator import MeetingEvaluator

evaluator = MeetingEvaluator()

# 构造评估样本（whiteboard_frames 可选）
sample = MeetingInput(
    meeting_id='meeting_001',
    asr_transcript='主持人：今天的议题是产品发布计划...',
    generated_minutes='# 会议纪要\n\n## 议题\n产品发布计划...',
    whiteboard_frames=['frame1.png', 'frame2.png']  # 可选，留空就走纯文本
)
result = evaluator.evaluate_sample(sample)  # 默认单裁判单次

# 多采样：同一裁判跑 3 次，输出均值 ± 标准差和置信度
result = evaluator.evaluate_sample(sample, n_samples=3, sampling_temperature=0.7)

# 多裁判：primary + model2 各 1 次（需在 .env 配置 OPENAI_MODEL_2）
result = evaluator.evaluate_sample(sample, judge_models=['primary', 'model2'])

print(f"MOS: {result['mos_score']}")
print(f"达标: {result['requirement_check']['passed']}")
print(result['format_result'])  # Markdown 报告
```

### 4. 运行评估

```bash
cd evaluation_whiteboard
python start_eval.py
```

## 📊 功能说明

| 功能 | 说明 |
|------|------|
| **多维度评估** | 信息性（全不全）、相关性（对不对）、流畅性（顺不顺）、一致性（章节搭配）四个维度 |
| **LLM-as-a-Judge** | 使用豆包多模态 LLM 自动生成评分和详细评价理由 |
| **问题检测** | 自动检测编造内容（Hallucination）和遗漏信息（Missing Information） |
| **改进建议** | LLM 根据具体问题生成优化建议 |
| **白板多模态** | 支持 ASR 文本 + 白板关键帧图片联合评判（图片为选传） |
| **多裁判/多采样** | 同一会议多次打分取均值 ± 标准差，量化分数波动与置信度（`n_samples` / `judge_models` 配置，默认单次） |
| **达标检查** | 自动判断 MOS 分数是否达标（中文 > 3.6，英文 > 3.0，语言自动检测） |
| **结果可追溯** | 每个结果附带 prompt 版本 + 输入指纹（`meta`），改动 prompt/模型/输入后能识别新旧结果不可比 |
| **批量评估** | 通过 `eval_config.json` 配置多个会议一次跑完 |

## 📋 输出结果

每次评估输出两个文件到 `output/` 目录：

| 文件 | 格式 | 内容 |
|------|------|------|
| `result_{meeting}.json` | JSON | 结构化原始数据，包含 MOS 分数、四维度评分、幻觉检测、遗漏信息、改进建议等 |
| `report_{meeting}.md` | Markdown | 可读报告，表格展示各维度分数和理由，列出问题和建议 |

### 输出示例

```
MOS 分数:     4.05/5.0     ✅ 达标 (阈值 3.6)
信息性:       3.1/5.0      遗漏竞品对比细节、热词识别差距等
相关性:       3.4/5.0      无来源补充了负责方和时间节点
流畅性:       5.0/5.0      行文流畅，无需扣分
一致性:       4.7/5.0      个别内容轻微重复
```

多采样模式（`n_samples > 1`）下，报告头部会多出几行：

```
MOS 分数:     4.30/5.0 ± 0.20    ← 均值 ± 标准差
裁判面板:     1 模型 × 3 采样 = 3 次
置信度:       ✅ 高
```

- **`±0.20` 是标准差（std）**：`4.30` 是多次打分的均值，`±0.20` 表示各次打分围绕均值的波动程度。**± 越小越稳定**——再跑一次，分数大概率落在 `4.10 ~ 4.50` 之间（均值 ± 一个 std）。若看到 `±0.5` 以上，说明多次打分互相打架，单次分不可信。
- **置信度规则**：任一维度标准差 > 0.5 判为 `low`（报告显示 `⚠️ 低（分数波动大，建议复核）`），否则 `high`。

报告开头还有一段**评估配置**（Prompt 版本 / 模型 / 温度 / 输入指纹），对应 JSON 里的 `meta` 字段。**任何输入变化**（ASR 或纪要内容、图片路径、模型、温度、prompt 版本、采样配置）都会导致 `input_hash` 改变——两个结果的指纹不同就说明不能直接对比；指纹相同则可复现、可比。

## ⚙️ 评价标准

基于 CloudVC AI 会议摘要待办 MOS 值打分标准：

| 维度 | 含义 | 评分方法 |
|------|------|---------|
| 信息性 | 纪要是否涵盖原文关键信息 | 锚点定档 → 按问题扣分 |
| 相关性 | 纪要是否与原文一致 | 锚点定档 → 按偏差扣分 |
| 流畅性 | 行文是否通顺 | 锚点定档 → 按语病扣分 |
| 一致性 | 章节结构是否清晰 | 锚点定档 → 按结构问题扣分 |

**1-5 分制**，精确到 0.1。每个维度独立打分，MOS = 四个维度平均分。

**达标阈值**：中文 MOS > 3.6，英文 MOS > 3.0。

**扣分规则**：-0.3（轻微）/ -0.5（中等偏轻）/ -0.8（中等不足）/ -1.0（明显不足），每项最多扣 0.3，每维度最多扣 1.0。

## 🏗️ 项目结构

```
evaluation_whiteboard/
├── start_eval.py             # CLI 入口 — 命令行评估脚本（批量模式）
├── eval_config.json          # 评估路径配置文件（支持多会议 + 图片帧）
├── evaluator.py              # MeetingEvaluator — 评估编排器
├── judge_vision.py           # LLMJudge — 评判引擎（文本 + 多模态图片）
├── mos_standard.py           # 评分标准 + Prompt 模板 + 分数计算 + 报告生成
├── dataset.py                # MeetingInput / EvaluationDataset 数据类
├── utils/config_validation.py  # eval_config.json 启动校验（必填/类型/枚举/文件存在性）
├── requirements.txt          # Python 依赖
├── .env                      # API 配置
├── output/                   # 评估结果输出目录
└── README.md                 # 本文件
```

## 🛠️ Python API 用法

```python
from evaluation_whiteboard.evaluator import MeetingEvaluator

evaluator = MeetingEvaluator()

# 单次评估
result = evaluator.evaluate_from_dict({
    'meeting_id': 'meeting_001',
    'asr_transcript': '主持人：今天的议题是产品发布计划...',
    'generated_minutes': '# 会议纪要\n\n## 议题\n产品发布计划...',
    'whiteboard_frames': ['frame1.png', 'frame2.png']  # 可选
})

print(f"MOS: {result['mos_score']}")
print(f"达标: {result['requirement_check']['passed']}")
print(result['format_result'])  # Markdown 报告
```

## 📚 参考项目

本系统基于两大开源 LLM 评估框架设计：

| 来源 | 借鉴内容 |
|------|---------|
| **DeepEval** (Confident AI) | Dataset 数据模型、Evaluator 编排、LLM-as-a-Judge 方法论（命名与分层为设计借鉴；打分实际采用单次多维度 LLM 评判） |
| **OpenAI Evals** (OpenAI) | Prompt Template 分层、结构化评估流程、评估结果记录机制 |

参见项目根目录 `evaluation_whiteboard_INTRO.md` 获取详细对比和架构说明。

## ⚠️ 注意事项

- 内网环境请将 `.env` 中 `OPENAI_SSL_VERIFY` 设为 `false`
- 白板块图片自动 base64 编码注入，不限制数量
- 多个会议评估时，每个会议的图片帧独立传递，互不影响
- LLM 调用超时设置为 20 分钟，大文件可能需要等待
- 图片帧（白板块）为选传，传数组则多模态评估，省略则纯文本评估
- 多采样/多裁判会成倍增加 API 调用次数（`n_samples` × 裁判数），成本与耗时相应上升
- 多裁判需在 `.env` 配置 `OPENAI_MODEL_2` / `OPENAI_MODEL_3`，未配置会自动跳过并在面板中回退到主模型
- 输出结果按时间戳命名，不会覆盖历史结果

## 📄 许可证

Internal Use Only