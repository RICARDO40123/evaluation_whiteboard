"""
工业界 MOS 打分标准
基于 CloudVC AI 会议摘要待办 MOS 值打分标准
"""
import hashlib
import json
import re

MOS_SCORING_STANDARD = {
    "name": "CloudVC AI 会议摘要待办 MOS 值打分标准",
    "description": "工业界会议摘要质量评价标准，采用1-5分五级评分制",
    "scoring_requirements": {
        "chinese": "中文 MOS > 3.6",
        "english": "英文 MOS > 3"
    },
    "dimensions": {
        "informativeness": {
            "name": "信息性尺度（全不全）",
            "description": "生成内容是否很好的包含了输入的关键信息",
            "scoring_criteria": {
                5: "摘要涵盖了原文中所有的要点",
                4: "摘要涵盖了原文中重要的要点，可能遗漏原文中部分要点，但该部分并不是本次会议中想传达的关键信息。关键信息指包括会议的主题和议程安排、重要的决策和讨论点、相关数据和统计信息、行动计划和责任分配、以及必要的资源和时间安排等。",
                3: "摘要涵盖了会议中大部分要点，可能遗漏了少量的重要内容",
                2: "摘要捕获到了少部分会议要点，可能遗漏了大量的重要内容",
                1: "摘要几乎没有捕捉到原文中任何重要内容"
            }
        },
        "relevance": {
            "name": "相关性尺度（对不对）",
            "description": "生成内容是否和输入内容相关",
            "scoring_criteria": {
                5: "摘要的细节与原文中的内容完全一致",
                4: "摘要的细节与原文中的内容大部分一致，不一致的地方不妨碍理解或导致歧义",
                3: "摘要的细节与原文中的内容大部分一致，少量要点存在细节错误",
                2: "摘要的细节与原文中的内容部分一致，大量要点存在细节错误",
                1: "摘要的细节大部分与原文中的内容不一致"
            }
        },
        "fluency": {
            "name": "流畅性尺度（读起来顺不顺、好不好理解）",
            "description": "生成内容是否流畅，读起来是否容易理解",
            "scoring_criteria": {
                5: "摘要行文流畅，没有语病",
                4: "摘要行文流畅，偶有语病或错字，但整体理解无障碍",
                3: "摘要有少量语病，或总体可读可理解",
                2: "摘要有部分语病或错字，或阅读和理解困难",
                1: "摘要不通畅，几乎无法阅读和理解"
            }
        },
        "coherence": {
            "name": "一致性尺度（章节、句子搭配是否有意义）",
            "description": "生成内容是否结构良好，短语及句子间搭配整体上是否有意义",
            "scoring_criteria": {
                5: "章节划分良好，衔接顺畅，子章节中短语和句子组成一个连贯的内容",
                4: "章节划分良好，衔接顺畅，子章节中短语和句子表达连贯，偶有内容跳跃较大和承接不当的地方，但仍能够表达完整内容",
                3: "章节划分良好，衔接基本连贯，子章节中短语和句子相对连贯，内容承接较为生硬",
                2: "章节划分一般，衔接一般、子章节中短语和句子组合生硬，但句子内部的短语组合顺畅",
                1: "章节无结构，衔接混乱、子章节中短语和句子不连贯，几乎无法组合到一起，难以阅读"
            }
        }
    },
    "focus_areas": [
        "总结/分章摘要/发言人摘要",
        "待办提取准确性"
    ],
    "common_issues": [
        "待办不够精准，偏向议题总结",
        "断句不够精准",
        "对于较短发言但是关键信息无法总结",
        "遗留问题缺少相关人员",
        "总结内容与实际不符",
        "分章摘要存在冗余无用信息",
        "待办提取易提取议题不相关的询问信息",
        "发言人虽短，但是发言内容很重要，发言人纪要内容丢失",
        "有重复待办，待办时间有重复数字错误",
        "待办时间格式不统一",
        "待办中不确定的时间统一为待定，但是存在部分显示空"
    ]
}


# 四个评估维度的标准 key（顺序固定，用于校验和 MOS 计算）
DIMENSION_KEYS = ["informativeness", "relevance", "fluency", "coherence"]

# 语言显示名
LANGUAGE_LABELS = {
    "chinese": "中文",
    "english": "英文",
}

# 打分 prompt 模板版本：每次改动 get_mos_prompt_template() 必须手动 bump，
# 否则历史结果与新版结果将无法区分、不可比。
PROMPT_VERSION = "v1.0"


def get_mos_prompt_template() -> str:
    """获取基于 MOS 标准的评价 Prompt 模板"""
    return """\
你是一个专业的会议纪要评价专家，请严格按照 CloudVC AI 会议摘要待办 MOS 值打分标准进行评价。

## MOS 打分标准（1-5分）

### 1. 信息性尺度（全不全）
**描述**：生成内容是否很好的包含了输入的关键信息

**评分标准**（允许小数评分，精确到0.1）：

请先对照以下锚点描述确定基础档位，再根据实际问题数量和严重程度进行扣分，最终得到精确分数。

- **5分**：摘要涵盖了原文中所有的要点
- **4分**：摘要涵盖了原文中重要的要点，可能遗漏原文中部分要点，但该部分并不是本次会议中想传达的关键信息。关键信息指包括会议的主题和议程安排、重要的决策和讨论点、相关数据和统计信息、行动计划和责任分配、以及必要的资源和时间安排等。
- **3分**：摘要涵盖了会议中大部分要点，可能遗漏了少量的重要内容
- **2分**：摘要捕获到了少部分会议要点，可能遗漏了大量的重要内容
- **1分**：摘要几乎没有捕捉到原文中任何重要内容

**扣分规则**：
| 扣分 | 含义 | 典型判定 |
|------|------|----------|
| -0.3 | 轻微瑕疵 | 仅有个别细微问题，几乎不影响理解（如错别字1处、少量非核心事实遗漏、措辞欠精炼） |
| -0.5 | 中等偏轻 | 有少量明显问题但整体质量尚可（如遗漏若干非关键要点、个别细节错误） |
| -0.8 | 中等不足 | 有较明显问题，部分影响理解质量（如遗漏少量核心信息、存在无来源的补充信息、多处表述重复） |
| -1.0 | 明显不足 | 达到下一档次的描述 |

每项独立缺陷最多扣 -0.3，同一维度扣分不超过 -1.0。

### 2. 相关性尺度（对不对）
**描述**：生成内容是否和输入内容相关

**评分标准**（允许小数评分，精确到0.1）：

请先对照以下锚点描述确定基础档位，再根据实际问题数量和严重程度进行扣分。

- **5分**：摘要的细节与原文中的内容完全一致
- **4分**：摘要的细节与原文中的内容大部分一致，不一致的地方不妨碍理解或导致歧义
- **3分**：摘要的细节与原文中的内容大部分一致，少量要点存在细节错误
- **2分**：摘要的细节与原文中的内容部分一致，大量要点存在细节错误
- **1分**：摘要的细节大部分与原文中的内容不一致

**扣分规则**：
| 扣分 | 含义 | 典型判定 |
|------|------|----------|
| -0.3 | 轻微瑕疵 | 仅有个别细节偏差，几乎不影响理解（如个别专有名词表述略有出入、不影响理解的微小偏差） |
| -0.5 | 中等偏轻 | 有少量偏差但整体准确（如个别数据略有偏差、少量细节与原文不完全一致） |
| -0.8 | 中等不足 | 有较明显偏差，部分影响准确性（如若干要点细节错误、存在无来源的编造内容） |
| -1.0 | 明显不足 | 达到下一档次的描述 |

每项独立偏差最多扣 -0.3，同一维度扣分不超过 -1.0。

### 3. 流畅性尺度（读起来顺不顺、好不好理解）
**描述**：生成内容是否流畅，读起来是否容易理解

**评分标准**（允许小数评分，精确到0.1）：

请先对照以下锚点描述确定基础档位，再根据实际问题数量和严重程度进行扣分。

- **5分**：摘要行文流畅，没有语病
- **4分**：摘要行文流畅，偶有语病或错字，但整体理解无障碍
- **3分**：摘要有少量语病，或总体可读可理解
- **2分**：摘要有部分语病或错字，或阅读和理解困难
- **1分**：摘要不通畅，几乎无法阅读和理解

**扣分规则**：
| 扣分 | 含义 | 典型判定 |
|------|------|----------|
| -0.3 | 轻微瑕疵 | 个别措辞稍欠精炼或极轻微语病1-2处，几乎不影响阅读 |
| -0.5 | 中等偏轻 | 少量明显语病或错字（2-3处），但整体可读 |
| -0.8 | 中等不足 | 明显语病或表述重复（3-5处），阅读稍有困难 |
| -1.0 | 明显不足 | 达到下一档次的描述 |

每项独立问题最多扣 -0.3，同一维度扣分不超过 -1.0。

### 4. 一致性尺度（章节搭配）
**描述**：生成内容是否结构良好，短语及句子间搭配整体上是否有意义

**评分标准**（允许小数评分，精确到0.1）：

请先对照以下锚点描述确定基础档位，再根据实际问题数量和严重程度进行扣分。

- **5分**：章节划分良好，衔接顺畅，子章节中短语和句子组成一个连贯的内容
- **4分**：章节划分良好，衔接顺畅，子章节中短语和句子表达连贯，偶有内容跳跃较大和承接不当的地方，但仍能够表达完整内容
- **3分**：章节划分良好，衔接基本连贯，子章节中短语和句子相对连贯，内容承接较为生硬
- **2分**：章节划分一般，衔接一般、子章节中短语和句子组合生硬，但句子内部的短语组合顺畅
- **1分**：章节无结构，衔接混乱、子章节中短语和句子不连贯，几乎无法组合到一起，难以阅读

**扣分规则**：
| 扣分 | 含义 | 典型判定 |
|------|------|----------|
| -0.3 | 轻微瑕疵 | 个别章节过渡略生硬或有轻微内容跳跃，但整体结构清晰 |
| -0.5 | 中等偏轻 | 少数过渡衔接不当或章节间逻辑略弱（1-2处） |
| -0.8 | 中等不足 | 多处长短衔接问题，部分内容跳跃较大（3-5处） |
| -1.0 | 明显不足 | 达到下一档次的描述 |

每项独立问题最多扣 -0.3，同一维度扣分不超过 -1.0。

---

## 打分方法示例

以信息性评估为例：

```
第一步：对照锚点确定基础分
  → 摘要涵盖了重要要点，遗漏了些许非关键背景信息 → 基础分：4分

第二步：按扣分规则逐项扣分
  → 遗漏个别非核心背景信息 → 扣 -0.3
  → 无其他问题 → 不扣分
  
第三步：计算最终分
  → 4 - 0.3 = 3.7 分
```

整体 MOS 计算：
```
MOS = (信息性分数 + 相关性分数 + 流畅性分数 + 一致性分数) / 4
```

保留一位小数。

---

## 评价要求

1. **基于实际 ASR 转录文本严格评价**，每个评价对象质量不同，分数必须不同
2. **严格区分质量层级**：高质量给4-5分，中等质量给2.5-3.5分，低质量给1-2分，不要什么都打4分以上
3. **发现任何问题都要扣分**：有编造内容就要在相关性上扣分，有遗漏就要在信息性上扣分，有语病就要在流畅性上扣分，有结构问题就要在一致性上扣分
4. **每个指标独立评估，不要互相影响**，不要四个维度分数接近
5. **先确定基础分，再按扣分规则逐项扣分，最后给出精确分数**
6. **每个指标都要给出具体理由**，说明为什么给这个分数（需包含基础分判定依据和扣分明细）
7. **找出所有 Hallucination（编造内容）**，即与原文不符的内容
8. **指出所有 Missing Information（遗漏信息）**，特别是关键信息的遗漏
9. **给出具体的改进建议**，帮助提升会议纪要质量
10. **关注常见问题**：
    - 待办不够精准，偏向议题总结
    - 断句不够精准
    - 对于较短发言但是关键信息无法总结
    - 遗留问题缺少相关人员
    - 总结内容与实际不符
    - 分章摘要存在冗余无用信息
    - 待办提取易提取议题不相关的询问信息
    - 发言人虽短，但是发言内容很重要，发言人纪要内容丢失
    - 有重复待办，待办时间有重复数字错误
    - 待办时间格式不统一
    - 待办中不确定的时间统一为待定，但是存在部分显示空

## 指标要求

- **中文会议纪要**：MOS > 3.6
- **英文会议纪要**：MOS > 3

## 输出格式

请严格按照以下 JSON 格式输出，不要输出其他内容。
**重要：以下 JSON 示例中的分数（null）和评分理由（"占位符"）都是格式示意值，不是参考答案。你必须根据实际输入材料的真实质量独立打分，每个维度根据实际表现给出不同分数，不要照搬任何占位符分数，每个评价都应不一样。**

```json
{{
  "overall_score": null,
  "metrics": {{
    "informativeness": {{
      "score": null,
      "reason": "占位符"
    }},
    "relevance": {{
      "score": null,
      "reason": "占位符"
    }},
    "fluency": {{
      "score": null,
      "reason": "占位符"
    }},
    "coherence": {{
      "score": null,
      "reason": "占位符"
    }}
  }},
  "hallucinations": [],
  "missing_information": [],
  "suggestions": [],
  "common_issues": []
}}
```

以上 JSON 中所有 null 值和"占位符"都是格式示意，不是真实评分。你必须根据实际内容独立打分。

ASR 转录文本：
{asr_transcript}

白板关键帧信息：
{whiteboard_frames}

生成的会议纪要：
{generated_minutes}

请开始评价："""


def detect_language(text: str) -> str:
    """根据文本中 CJK 字符占比自动检测语言（chinese/english）"""
    if not text:
        return "chinese"
    cjk_count = sum(1 for ch in text if '一' <= ch <= '鿿')
    ratio = cjk_count / max(len(text.strip()), 1)
    return "chinese" if ratio >= 0.05 else "english"


def compute_input_hash(asr_transcript: str = "",
                       generated_minutes: str = "",
                       whiteboard_frames=None,
                       prompt_version: str = PROMPT_VERSION,
                       models=None,
                       temperature=None,
                       n_samples: int = 1,
                       sampling_temperature=None) -> str:
    """
    计算本次评估的输入指纹（sha256 前 12 位）。

    把喂给评估的一切（ASR/纪要/图片路径 + 版本 + 模型 + 温度 + 采样配置）拼成一个
    指纹：任一输入变化一个字符，指纹整体改变。相同指纹 = 相同输入+配置，结果可比。
    """
    if models is None:
        models = []
    parts = [
        str(asr_transcript or ""),
        str(generated_minutes or ""),
        str(whiteboard_frames or []),
        str(prompt_version),
        ",".join(str(m) for m in models),
        str(temperature),
        str(n_samples),
        str(sampling_temperature),
    ]
    # 用不可见分隔符拼接，避免边界歧义（如 "ab"+"c" vs "a"+"bc"）
    raw = "\x1f".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def validate_and_normalize_result(result: dict, images_processed: int = 0) -> dict:
    """
    校验并规整 LLM 输出的评价结果：
    1. 确保四个维度都在 metrics 中，分数 clamp 到 [1,5] 并保留一位小数
    2. 用四维平均重算 overall_score（统一 MOS 口径）
    3. 列表字段必须是 list
    """
    metrics = result.get("metrics")
    if not isinstance(metrics, dict):
        metrics = {}

    for key in DIMENSION_KEYS:
        dim = metrics.get(key)
        if not isinstance(dim, dict):
            dim = {"score": None, "reason": "LLM 未返回该维度评分"}
            metrics[key] = dim
        try:
            score = float(dim.get("score"))
        except (TypeError, ValueError):
            score = 0.0
        dim["score"] = round(min(max(score, 1.0), 5.0), 1)
        dim["reason"] = str(dim.get("reason") or "无")

    result["metrics"] = metrics

    # 统一口径：overall = 四维平均
    result["overall_score"] = calculate_mos_score(result)

    for field in ("hallucinations", "missing_information", "suggestions", "common_issues"):
        if not isinstance(result.get(field), list):
            result[field] = []

    result["images_processed"] = int(images_processed)
    return result


def aggregate_judge_runs(runs: list, n_judges: int = 1, n_samples: int = 1) -> dict:
    """
    多裁判/多采样聚合：每个维度取各次运行分数的均值 ± 标准差，overall 取四维均值。

    Args:
        runs: 已校验的 judge 结果 dict 列表（len > 1）
        n_judges: 面板中的裁判模型数
        n_samples: 每个裁判的采样次数

    Returns:
        聚合后的 judge 结果 dict，附加 judge_stats
    """
    n = len(runs)
    raw_means = {}
    dim_stds = {}
    for key in DIMENSION_KEYS:
        scores = [r.get("metrics", {}).get(key, {}).get("score", 0.0) for r in runs]
        mean = sum(scores) / n
        var = sum((s - mean) ** 2 for s in scores) / n
        raw_means[key] = mean
        dim_stds[key] = round(var ** 0.5, 1)

    # 以第一次运行为基底，替换聚合后的维度分数（reason 保留首次运行的说明）
    agg = dict(runs[0])
    metrics = dict(agg.get("metrics", {}))
    for key in DIMENSION_KEYS:
        d = dict(metrics.get(key, {}))
        d["score"] = round(raw_means[key], 1)
        metrics[key] = d
    agg["metrics"] = metrics

    # overall 统一用四维平均（与 calculate_mos_score 口径一致）
    agg["overall_score"] = calculate_mos_score(agg)
    mos_mean = agg["overall_score"]
    mos_std = round(sum(dim_stds.values()) / len(DIMENSION_KEYS), 1)

    agg["judge_stats"] = {
        "n_judges": int(n_judges),
        "n_samples_per_judge": int(n_samples),
        "n_runs": n,
        "mos_mean": mos_mean,
        "mos_std": mos_std,
        "dim_mean": {k: round(v, 1) for k, v in raw_means.items()},
        "dim_std": dim_stds,
        "confidence": "low" if any(s > 0.5 for s in dim_stds.values()) else "high",
    }
    return agg


def calculate_mos_score(scores: dict) -> float:
    """
    计算 MOS 平均分
    
    Args:
        scores: 评价结果字典（来自 LLMJudge.evaluate 的原始 JSON 结果）
    
    Returns:
        MOS 平均分
    """
    if not scores:
        return 0.0
    
    metrics = scores.get("metrics", {})
    valid_scores = [
        s.get('score', 0) for s in metrics.values()
        if isinstance(s, dict) and s.get('score') is not None
    ]
    if not valid_scores:
        return scores.get("overall_score", 0.0)
    
    return sum(valid_scores) / len(valid_scores)


def check_mos_requirement(mos_score: float, language: str = "chinese") -> dict:
    """
    检查 MOS 分数是否达标
    
    Args:
        mos_score: MOS 分数
        language: 语言类型 (chinese/english)
    
    Returns:
        检查结果字典
    """
    requirements = {
        "chinese": 3.6,
        "english": 3.0
    }
    
    threshold = requirements.get(language, 3.6)
    passed = mos_score >= threshold
    
    return {
        "mos_score": mos_score,
        "threshold": threshold,
        "passed": passed,
        "language": language,
        "gap": max(0, threshold - mos_score) if not passed else 0
    }


def format_mos_result(result: dict,
                      mos_score: float = None,
                      language: str = "chinese",
                      meta: dict = None) -> str:
    """
    格式化 MOS 评价结果为 Markdown 格式，包含完整详情

    Args:
        result: 评价结果字典（来自 LLMJudge.evaluate 的原始 JSON 结果）
        mos_score: MOS 分数。None 时用 calculate_mos_score 从四维平均计算，保证与达标判定口径一致
        language: 语言类型 (chinese/english)，决定达标阈值与展示文案
        meta: 评估配置（prompt 版本 / 模型 / 温度 / 输入指纹），用于结果可追溯

    Returns:
        格式化后的完整 Markdown 字符串
    """
    metrics = result.get("metrics", {})
    if mos_score is None:
        mos_score = calculate_mos_score(result)
    mos = float(mos_score)

    threshold = 3.6 if language == "chinese" else 3.0
    lang_label = LANGUAGE_LABELS.get(language, language)
    passed = mos >= threshold

    lines = []
    lines.append("# 会议纪要 MOS 评价结果\n")
    lines.append("---\n")

    # 评估配置（版本 + 指纹），用于结果可追溯
    if meta:
        models_text = ", ".join(meta.get("models") or []) or meta.get("model") or "?"
        lines.append("## 评估配置\n")
        lines.append(f"- **Prompt 版本**: {meta.get('prompt_version', '?')}")
        lines.append(f"- **模型**: {models_text}")
        lines.append(f"- **温度**: {meta.get('temperature', '?')}")
        lines.append(f"- **输入指纹**: `{meta.get('input_hash', '?')}`")
        lines.append("")

    # 整体评分
    lines.append("## 整体评分\n")
    judge_stats = result.get("judge_stats")
    is_panel = judge_stats and judge_stats.get("n_runs", 1) > 1
    if is_panel:
        lines.append(f"- **MOS 分数**: {mos:.2f}/5.0 ± {judge_stats.get('mos_std', 0):.2f}")
    else:
        lines.append(f"- **MOS 分数**: {mos:.2f}/5.0")
    lines.append(f"- **达标情况**: {'✅ 达标' if passed else '❌ 未达标'} (要求: {lang_label} MOS > {threshold})")
    if is_panel:
        lines.append(f"- **裁判面板**: {judge_stats.get('n_judges', 1)} 模型 × {judge_stats.get('n_samples_per_judge', 1)} 采样 = {judge_stats.get('n_runs')} 次")
        confidence = judge_stats.get('confidence', 'high')
        conf_text = "✅ 高" if confidence == "high" else "⚠️ 低（分数波动大，建议复核）"
        lines.append(f"- **置信度**: {conf_text}")
    lines.append("")
    
    # 各维度评分（含理由）
    lines.append("## 维度评分\n")
    lines.append("| 维度 | 分数 | 评分理由 |")
    lines.append("|------|------|----------|")
    
    dim_labels = {
        "informativeness": "信息性尺度（全不全）",
        "relevance": "相关性尺度（对不对）",
        "fluency": "流畅性尺度（读起来顺不顺）",
        "coherence": "一致性尺度（章节搭配）"
    }
    
    for dim_key, dim_label in dim_labels.items():
        dim_data = metrics.get(dim_key, {})
        score = dim_data.get("score", 0)
        reason = dim_data.get("reason", "无")
        lines.append(f"| {dim_label} | {score}/5.0 | {reason} |")
    
    lines.append("")
    
    # 编造内容
    hallucinations = result.get("hallucinations", [])
    if hallucinations:
        lines.append("## 编造内容（Hallucination）\n")
        for h in hallucinations:
            lines.append(f"- {h}")
        lines.append("")
    
    # 遗漏信息
    missing_info = result.get("missing_information", [])
    if missing_info:
        lines.append("## 遗漏信息（Missing Information）\n")
        for m in missing_info:
            lines.append(f"- {m}")
        lines.append("")
    
    # 常见问题
    common_issues = result.get("common_issues", [])
    if common_issues:
        lines.append("## 常见问题\n")
        for issue in common_issues:
            lines.append(f"- {issue}")
        lines.append("")
    
    # 改进建议
    suggestions = result.get("suggestions", [])
    if suggestions:
        lines.append("## 改进建议\n")
        for s in suggestions:
            lines.append(f"- {s}")
        lines.append("")
    
    # 完整 JSON（原始数据）
    lines.append("---\n")
    lines.append("## 完整原始数据\n")
    lines.append("```json\n")
    lines.append(json.dumps(result, ensure_ascii=False, indent=2))
    lines.append("\n```\n")
    
    # 时间戳
    from datetime import datetime
    lines.append(f"*评价生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*\n")
    
    return "\n".join(lines)