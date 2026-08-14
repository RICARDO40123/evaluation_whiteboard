"""
Main evaluator for meeting minutes based on CloudVC AI 会议摘要待办 MOS 值打分标准
"""

from typing import Dict, Any, Optional, List
from judge_vision import LLMJudge
from dataset import MeetingInput, EvaluationDataset
from mos_standard import (
    DIMENSION_KEYS,
    PROMPT_VERSION,
    aggregate_judge_runs,
    calculate_mos_score,
    check_mos_requirement,
    compute_input_hash,
    detect_language,
    format_mos_result,
)
import json
import os
from dotenv import load_dotenv

# 加载 .env 文件
load_dotenv()


class MeetingEvaluator:
    """Main evaluator for meeting minutes quality assessment using MOS standard"""
    
    def __init__(self,
                 api_key: Optional[str] = None,
                 base_url: Optional[str] = None,
                 model: Optional[str] = None,
                 temperature: Optional[float] = None):
        """
        Initialize Meeting Evaluator
        
        Args:
            api_key: OpenAI API key (or from .env file)
            base_url: Base URL for OpenAI-compatible API (or from .env file)
            model: Model name to use for evaluation (or from .env file)
            temperature: Temperature for LLM (or from .env file)
        """
        # 初始化 LLM Judge（主裁判）
        self.judge = LLMJudge(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature
        )

        # 裁判面板：primary 必在；.env 配置 OPENAI_MODEL_2/3 时启用多裁判
        self.judges = {"primary": self.judge}
        for i in (2, 3):
            model_key = os.getenv(f"OPENAI_MODEL_{i}")
            if model_key:
                self.judges[f"model{i}"] = LLMJudge(
                    api_key=api_key,
                    base_url=base_url,
                    model=model_key,
                    temperature=temperature
                )
    
    def _resolve_panel(self, judge_models: Optional[List[str]] = None) -> List[tuple]:
        """把 judge_models 配置解析为 [(label, judge), ...]，默认只用主模型"""
        if not judge_models:
            return [("primary", self.judge)]
        panel = []
        for label in judge_models:
            if label in self.judges:
                panel.append((label, self.judges[label]))
            else:
                print(f"⚠️  未知裁判模型 '{label}'，跳过（可用: {list(self.judges.keys())}）")
        if not panel:
            print("⚠️  没有可用的裁判模型，回退到主模型")
            panel = [("primary", self.judge)]
        return panel

    def evaluate_sample(self,
                        sample: MeetingInput,
                        language: str = "auto",
                        n_samples: int = 1,
                        sampling_temperature: float = 0.7,
                        judge_models: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Evaluate a single meeting minutes sample

        Args:
            sample: Meeting input containing ASR transcript, generated minutes, and optionally whiteboard frames
            language: 'auto' 自动检测，或 'chinese' / 'english' 手动指定
            n_samples: 每个裁判的采样次数。>1 时启用多采样（提高温度引入方差），并输出 judge_stats
            sampling_temperature: 多采样时覆盖的温度
            judge_models: 裁判面板（'primary'/'model2'/'model3'）。None 或空列表则只用主模型

        Returns:
            Dictionary containing evaluation results
        """
        # 语言解析：'auto' 则根据 ASR 文本自动检测
        if not language or language == "auto":
            language = getattr(sample, 'language', 'auto') or 'auto'
        if language == "auto":
            language = detect_language(sample.asr_transcript or sample.generated_minutes)

        # 裁判面板：多裁判 × 每裁判多采样
        panel = self._resolve_panel(judge_models)
        n_samples = max(1, int(n_samples or 1))

        # 评估 meta（版本 + 指纹），用于结果可追溯
        model_names = [j.model for _, j in panel]
        effective_temp = sampling_temperature if n_samples > 1 else self.judge.temperature
        meta = {
            "prompt_version": PROMPT_VERSION,
            "models": model_names,
            "temperature": effective_temp,
            "input_hash": compute_input_hash(
                asr_transcript=sample.asr_transcript,
                generated_minutes=sample.generated_minutes,
                whiteboard_frames=sample.whiteboard_frames,
                prompt_version=PROMPT_VERSION,
                models=model_names,
                temperature=effective_temp,
                n_samples=n_samples,
                sampling_temperature=sampling_temperature if n_samples > 1 else None,
            ),
        }

        runs = []
        for label, judge in panel:
            for k in range(n_samples):
                r = judge.evaluate(
                    asr_transcript=sample.asr_transcript,
                    generated_minutes=sample.generated_minutes,
                    whiteboard_frames=sample.whiteboard_frames,
                    temperature=sampling_temperature if n_samples > 1 else None
                )
                if r.get("error"):
                    print(f"⚠️  [{label}] 第 {k + 1}/{n_samples} 次调用失败: {r['error']}")
                    continue
                runs.append(r)

        # 全部失败：返回 error 标记，start_eval 检测到会跳过该会议
        if not runs:
            llm_result = {
                "error": "所有裁判/采样调用均失败",
                "overall_score": 0.0,
                "metrics": {key: {"score": 0.0, "reason": "LLM 调用失败"} for key in DIMENSION_KEYS},
                "hallucinations": [],
                "missing_information": [],
                "suggestions": [],
                "common_issues": [],
                "images_processed": 0
            }
            mos_result = calculate_mos_score(llm_result)
            return {
                'meeting_id': sample.meeting_id,
                'language': language,
                'llm_evaluation': llm_result,
                'mos_score': mos_result,
                'requirement_check': check_mos_requirement(mos_result, language),
                'meta': meta,
                'format_result': "评估失败：所有裁判/采样调用均失败"
            }

        # 多次运行则聚合（均值 ± std）；单次运行保持原行为，不附加 judge_stats
        if len(runs) == 1:
            llm_result = runs[0]
        else:
            llm_result = aggregate_judge_runs(
                runs,
                n_judges=len(panel),
                n_samples=n_samples
            )

        # 计算 MOS 分数（与报告、达标判定统一口径）
        mos_result = calculate_mos_score(llm_result)

        # 检查 MOS 要求
        requirement_check = check_mos_requirement(mos_result, language)

        # 合并结果
        result = {
            'meeting_id': sample.meeting_id,
            'language': language,
            'llm_evaluation': llm_result,
            'mos_score': mos_result,
            'requirement_check': requirement_check,
            'meta': meta,
            'format_result': format_mos_result(
                llm_result,
                mos_score=mos_result,
                language=language,
                meta=meta
            )
        }

        return result
    
    def batch_evaluate(self, dataset: EvaluationDataset) -> List[Dict[str, Any]]:
        """
        Evaluate multiple meeting minutes
        
        Args:
            dataset: Evaluation dataset containing multiple meeting inputs
        
        Returns:
            List of evaluation results
        """
        results = []
        for sample in dataset.samples:
            result = self.evaluate_sample(sample)
            results.append(result)
        return results
    
    def evaluate_from_dict(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Evaluate from dictionary input
        
        Args:
            data: Dictionary containing meeting information
        
        Returns:
            Dictionary containing evaluation results
        """
        # 创建 MeetingInput
        sample = MeetingInput(
            meeting_id=data.get('meeting_id', 'unknown'),
            asr_transcript=data.get('asr_transcript', ''),
            generated_minutes=data.get('generated_minutes', ''),
            whiteboard_frames=data.get('whiteboard_frames'),
            language=data.get('language', 'auto')
        )

        # 评价
        return self.evaluate_sample(
            sample,
            n_samples=data.get('n_samples', 1),
            sampling_temperature=data.get('sampling_temperature', 0.7),
            judge_models=data.get('judge_models')
        )
    
    def get_config(self) -> Dict[str, Any]:
        """
        Get current configuration
        
        Returns:
            Dictionary containing current configuration
        """
        return {
            'api_key': self.judge.api_key[:20] + '...' if len(self.judge.api_key) > 20 else self.judge.api_key,
            'base_url': self.judge.base_url,
            'model': self.judge.model,
            'temperature': self.judge.temperature,
            'ssl_verify': self.judge.ssl_verify,
            'judges': {label: j.model for label, j in self.judges.items()}
        }