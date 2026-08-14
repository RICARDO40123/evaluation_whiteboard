"""
eval_config.json 配置校验

在评估开始前对配置文件做"体检"：
- 结构：根节点是数组，每项是对象
- 必填字段：meeting_id / asr_file / minutes_file 为非空字符串
- 类型：whiteboard_frames 必须是数组（拦截字符串当数组的坑）
- 枚举：language / judge_models 取值合法
- 文件存在性：asr/minutes 缺失 → fatal；图片帧缺失 → warning（打印但继续）
"""
import os
from typing import Any, Dict, List

VALID_LANGUAGES = {"auto", "chinese", "english"}
VALID_JUDGE_LABELS = {"primary", "model2", "model3"}
REQUIRED_FIELDS = ("meeting_id", "asr_file", "minutes_file")


def validate_configs(configs: Any) -> Dict[str, Any]:
    """
    校验 eval_config.json 的结构与内容。

    Returns:
        {"valid": bool, "fatal": list[str], "warnings": list[str]}
        fatal 错误必须阻止评估；warnings 只提示、不阻断。
    """
    fatal: List[str] = []
    warnings: List[str] = []

    if not isinstance(configs, list):
        return {
            "valid": False,
            "fatal": [f"配置文件根节点必须是数组（[{...}, ...]），当前是 {type(configs).__name__}"],
            "warnings": warnings,
        }

    if not configs:
        return {"valid": True, "fatal": fatal, "warnings": ["配置为空数组，没有需要评估的会议"]}

    for idx, cfg in enumerate(configs):
        tag = f"会议[{idx}]"
        if isinstance(cfg, dict) and cfg.get("meeting_id"):
            tag += f" '{cfg['meeting_id']}'"

        if not isinstance(cfg, dict):
            fatal.append(f"{tag}: 配置项必须是对象 (dict)，当前是 {type(cfg).__name__}")
            continue

        # 1. 必填字段
        for field in REQUIRED_FIELDS:
            val = cfg.get(field)
            if not isinstance(val, str) or not val.strip():
                fatal.append(f"{tag}: 缺少必填字段 '{field}'（须为非空字符串）")

        # 2. whiteboard_frames 必须是数组（拦截"字符串当数组"）
        wf = cfg.get("whiteboard_frames")
        if wf is not None:
            if not isinstance(wf, list):
                fatal.append(
                    f"{tag}: 字段 'whiteboard_frames' 必须是数组，当前是 {type(wf).__name__}，"
                    f"例如 [\"D:/path/frame.png\"]（字符串会被当成文本描述而不是图片路径）"
                )
            elif not all(isinstance(p, str) for p in wf):
                fatal.append(f"{tag}: 字段 'whiteboard_frames' 数组里的元素必须是字符串路径")

        # 3. language 枚举
        lang = cfg.get("language", "auto")
        if lang not in VALID_LANGUAGES:
            fatal.append(
                f"{tag}: 字段 'language' 取值 '{lang}' 非法，应为 auto / chinese / english 之一"
            )

        # 4. n_samples / sampling_temperature / judge_models（⑤ 的字段）
        ns = cfg.get("n_samples", 1)
        if not isinstance(ns, int) or isinstance(ns, bool) or ns < 1:
            fatal.append(f"{tag}: 字段 'n_samples' 必须是 ≥1 的整数，当前是 {ns!r}")

        st = cfg.get("sampling_temperature")
        if st is not None and (not isinstance(st, (int, float)) or isinstance(st, bool) or not 0 < st <= 2):
            fatal.append(f"{tag}: 字段 'sampling_temperature' 必须是 (0, 2] 之间的数，当前是 {st!r}")

        jm = cfg.get("judge_models")
        if jm is not None:
            if not isinstance(jm, list) or not all(isinstance(m, str) for m in jm):
                fatal.append(f"{tag}: 字段 'judge_models' 必须是数组，元素为字符串 ('primary'/'model2'/'model3')")
            else:
                for m in jm:
                    if m not in VALID_JUDGE_LABELS:
                        warnings.append(f"{tag}: 未知裁判模型 '{m}'，运行时会跳过（可用: {sorted(VALID_JUDGE_LABELS)}）")

        # 5. 文件存在性
        for field in ("asr_file", "minutes_file"):
            path = cfg.get(field)
            if isinstance(path, str) and path.strip() and not os.path.exists(path):
                fatal.append(f"{tag}: 文件不存在：{field} = {path}")

        if wf is not None and isinstance(wf, list):
            for p in wf:
                if isinstance(p, str) and not os.path.exists(p):
                    warnings.append(f"{tag}: 图片帧不存在（将跳过该图）：{p}")

    return {"valid": not fatal, "fatal": fatal, "warnings": warnings}
