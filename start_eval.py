"""
CLI 工具 - 会议纪要 MOS 评价
支持批量评估（多会议、可选图片帧）
"""
import json
import os
import sys
from datetime import datetime
from dotenv import load_dotenv

# 加载 .env 文件（API 配置）
load_dotenv()

# 添加当前目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ============================================================
# 路径配置 - 在这里修改评估配置文件路径
# ============================================================
CONFIG_FILE = "eval_config.json"
OUTPUT_DIR = "D:/ywc/Eval/evaluation_whiteboard/output"
# ============================================================


def read_file(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        return f.read()


def load_config(config_path):
    if not os.path.exists(config_path):
        print(f"❌ 配置文件不存在: {config_path}")
        sys.exit(1)
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def main():
    print("=" * 60)
    print("  会议纪要 MOS 评价工具 (CLI - 批量模式)")
    print("=" * 60)
    print()

    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_FILE)
    configs = load_config(config_path)

    # 校验配置（结构/必填/类型/文件存在性），fatal 则提示修复并退出
    from utils.config_validation import validate_configs
    report = validate_configs(configs)
    if report["fatal"]:
        print("❌ eval_config.json 校验失败：")
        for err in report["fatal"]:
            print(f"  - {err}")
        print("请修复后重新运行。")
        sys.exit(1)
    for warn in report["warnings"]:
        print(f"⚠️  {warn}")

    print(f"📋 加载 {len(configs)} 个会议配置")
    print()

    # 初始化评价器
    print("⚙️  初始化评价器...")
    from evaluator import MeetingEvaluator
    evaluator = MeetingEvaluator()
    print("✅ 评价器初始化成功")
    print()

    # 确保输出目录存在
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 批量处理每个会议
    for idx, config in enumerate(configs):
        print("-" * 60)
        print(f"\n🔹 [{idx + 1}/{len(configs)}] 评估会议: {config.get('meeting_id', 'unknown')}")

        meeting_id = config.get('meeting_id', '')
        asr_file = config['asr_file']
        minutes_file = config['minutes_file']
        whiteboard_frames = config.get('whiteboard_frames', [])
        language = config.get('language', 'auto')
        n_samples = config.get('n_samples', 1)
        sampling_temperature = config.get('sampling_temperature', 0.7)
        judge_models = config.get('judge_models')

        # 读取输入文件
        print(f"📄 读取 ASR 文件: {asr_file}")
        asr_text = read_file(asr_file)
        print(f"   ASR 长度: {len(asr_text)} 字符")

        print(f"📄 读取会议纪要文件: {minutes_file}")
        minutes_text = read_file(minutes_file)
        print(f"   会议纪要长度: {len(minutes_text)} 字符")

        # 解析图片帧（选传）
        if whiteboard_frames:
            print(f"🖼️  白板关键帧: {len(whiteboard_frames)} 张")
        else:
            print("🖼️  白板关键帧: 无（纯文本评估）")

        # 裁判面板（多裁判/多采样）
        if n_samples > 1 or judge_models:
            models = judge_models or ['primary']
            print(f"⚖️  裁判面板: {len(models)} 模型 × {n_samples} 采样（温度 {sampling_temperature}）")

        # 构造评估样本
        from dataset import MeetingInput
        sample = MeetingInput(
            asr_transcript=asr_text,
            generated_minutes=minutes_text,
            meeting_id=meeting_id,
            whiteboard_frames=whiteboard_frames if whiteboard_frames else None,
            language=language
        )

        # 执行评估
        result = evaluator.evaluate_sample(
            sample,
            n_samples=n_samples,
            sampling_temperature=sampling_temperature,
            judge_models=judge_models
        )

        # LLM 重试耗尽仍失败：跳过该会议，不产出无效报告
        llm_eval = result.get('llm_evaluation', {})
        if llm_eval.get('error'):
            print(f"❌ 会议 {meeting_id} 评估失败（已重试）：{llm_eval['error']}")
            print("   跳过该会议，继续下一个。\n")
            continue

        # 添加来源信息
        result.setdefault("asr_source_file", asr_file)
        result.setdefault("minutes_source_file", minutes_file)
        result.setdefault("whiteboard_frames", whiteboard_frames)

        # 打印结果
        print()
        print(result.get("format_result", ""))

        # 生成时间戳（每个会议独立的时间戳）
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        minutes_stem = os.path.splitext(os.path.basename(minutes_file))[0]

        # 保存 Markdown 报告
        md_path = os.path.join(OUTPUT_DIR, f"report_{minutes_stem}_{timestamp}.md")
        lang_label = "中文" if result.get('language', 'chinese') == 'chinese' else "英文"
        threshold = result.get('requirement_check', {}).get('threshold', 3.6)
        header = f"""# 会议纪要 MOS 评价结果

---

## 文件来源

- **会议 ID**: {meeting_id}
- **ASR 转录文件**: {asr_file}
- **会议纪要文件**: {minutes_file}
- **白板关键帧**: {len(whiteboard_frames) if whiteboard_frames else 0} 张
- **评价语言**: {lang_label} (达标阈值 {threshold})
- **评价时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---

"""
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(header)
            f.write(result.get("format_result", ""))
        print(f"📁 Markdown 报告已保存: {md_path}")

        # 保存原始 JSON
        json_path = os.path.join(OUTPUT_DIR, f"result_{minutes_stem}_{timestamp}.json")
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"📁 JSON 原始数据已保存: {json_path}")

    print()
    print("=" * 60)
    print(f"✅ 全部 {len(configs)} 个会议评估完成!")
    print("=" * 60)


if __name__ == "__main__":
    main()