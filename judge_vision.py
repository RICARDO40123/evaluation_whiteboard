import ssl
import time
import urllib3
"""
LLM Judge for evaluating meeting minutes based on CloudVC AI 会议摘要待办 MOS 值打分标准
支持多模态输入（文本+图片）
"""

import re

from typing import Dict, Any, Optional, List, Union
from openai import OpenAI
import httpx
import json
import os
import base64
from dotenv import load_dotenv
from mos_standard import get_mos_prompt_template, validate_and_normalize_result, DIMENSION_KEYS

# 加载 .env 文件
load_dotenv()


class LLMJudge:
    """LLM-based judge for evaluating meeting minutes using MOS standard"""
    
    def __init__(self, 
                 api_key: Optional[str] = None,
                 base_url: Optional[str] = None,
                 model: Optional[str] = None,
                 temperature: Optional[float] = None):
        """
        Initialize LLM Judge
        
        Args:
            api_key: OpenAI API key (or from .env file)
            base_url: Base URL for OpenAI-compatible API (or from .env file)
            model: Model name to use for evaluation (or from .env file)
            temperature: Temperature for LLM (or from .env file)
        """
        # 从 .env 文件读取配置，如果提供了参数则使用参数
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self.model = model or os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")
        
        # 温度参数，从 .env 读取或使用默认值
        temp_str = os.getenv("OPENAI_TEMPERATURE", "0.3")
        try:
            self.temperature = float(temperature) if temperature is not None else float(temp_str)
        except ValueError:
            self.temperature = 0.3
        
        # SSL 证书验证，从 .env 读取或使用默认值
        ssl_verify_str = os.getenv("OPENAI_SSL_VERIFY", "false").lower()
        self.ssl_verify = ssl_verify_str == "true"
        
        # 创建 HTTP 客户端，使用成功验证的配置
        # 关闭 SSL 证书验证（解决内网自签名证书问题）
        import warnings
        
        # 禁用所有SSL警告
        warnings.filterwarnings('ignore')
        urllib3.disable_warnings()
        
        # 创建完全自定义的SSL上下文，完全禁用SSL验证
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        
        # 设置安全级别为0（最不安全）
        try:
            ssl_context.set_ciphers('DEFAULT@SECLEVEL=0')
        except Exception:
            pass
        
        # 创建HTTP客户端，使用成功验证的配置
        http_client = httpx.Client(
            verify=ssl_context,
            timeout=1200.0,  # 20分钟
            trust_env=True   # 使用环境变量中的代理
        )
        
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            http_client=http_client
        )
        
        # 使用 MOS 标准的 Prompt 模板
        self.prompt_template = get_mos_prompt_template()
    
    def model_supports_images(self) -> bool:
        """检查当前模型是否支持图片输入"""
        # 支持图片的模型列表
        vision_models = [
            "gpt-4o", "gpt-4-turbo", "gpt-4-vision-preview",
            "claude-3-5-sonnet-20241022", "claude-3-opus-20240229",
            "doubao-seed-2-0-lite-260428",  # 豆包支持多模态
            "qwen-vl-max", "qwen-vl-plus",  # 通义千问VL模型
            "gemini-pro-vision"  # Gemini视觉模型
        ]
        
        return any(model in self.model.lower() for model in vision_models)
    
    def encode_image_to_base64(self, image_path: str) -> Optional[str]:
        """将图片文件编码为base64"""
        try:
            with open(image_path, 'rb') as image_file:
                return base64.b64encode(image_file.read()).decode('utf-8')
        except Exception as e:
            print(f"⚠️  无法读取图片 {image_path}: {e}")
            return None
    
    def get_image_mime_type(self, image_path: str) -> str:
        """根据文件扩展名获取图片MIME类型"""
        ext = os.path.splitext(image_path)[1].lower()
        mime_types = {
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png': 'image/png',
            '.gif': 'image/gif',
            '.bmp': 'image/bmp',
            '.webp': 'image/webp'
        }
        return mime_types.get(ext, 'image/jpeg')  # 默认使用jpeg
    
    def process_whiteboard_frames(self, whiteboard_frames: Union[str, List[str], None]) -> tuple:
        """
        处理白板关键帧，返回图片信息和文本描述
        
        Returns:
            tuple: (图片列表, 文本描述)
        """
        images = []
        frames_info = ""
        
        if not whiteboard_frames:
            return images, "无白板关键帧信息"
        
        if isinstance(whiteboard_frames, list) and len(whiteboard_frames) > 0:
            # 如果是文件路径列表
            frames_info = f"白板关键帧数量: {len(whiteboard_frames)}，关键帧包含白板内容的关键信息"
            
            # 如果模型支持图片，尝试添加图片
            if self.model_supports_images():
                for frame_path in whiteboard_frames:
                    if os.path.exists(frame_path):
                        base64_image = self.encode_image_to_base64(frame_path)
                        if base64_image:
                            mime_type = self.get_image_mime_type(frame_path)
                            images.append({
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{base64_image}"
                                }
                            })
            else:
                # 如果模型不支持图片，添加文件名信息
                frame_names = [os.path.basename(f) for f in whiteboard_frames if os.path.exists(f)]
                frames_info += f"\n关键帧文件: {', '.join(frame_names)}"
        else:
            # 如果是文本描述
            frames_info = str(whiteboard_frames)
        
        return images, frames_info
    
    def evaluate(self,
                 asr_transcript: str,
                 generated_minutes: str,
                 whiteboard_frames: Union[str, List[str], None] = None,
                 context: Optional[Dict[str, Any]] = None,
                 max_retries: int = 3,
                 temperature: Optional[float] = None) -> Dict[str, Any]:
        """
        Evaluate meeting minutes using LLM judge with MOS standard

        Args:
            asr_transcript: ASR transcript text
            generated_minutes: Generated meeting minutes
            whiteboard_frames: Whiteboard frame information (optional) - can be text description or list of image file paths
            context: Additional context (optional)
            max_retries: LLM 调用失败/解析失败时的最大重试次数
            temperature: 覆盖本次调用的温度；None 时使用初始化时的 self.temperature（多采样场景传入更高温度引入方差）

        Returns:
            Dictionary containing evaluation results
        """
        # 处理白板关键帧
        images, frames_info = self.process_whiteboard_frames(whiteboard_frames)

        # 构建消息内容
        messages = []

        # 系统消息
        messages.append({
            "role": "system",
            "content": "你是一个专业的会议纪要评价专家，请严格按照 CloudVC AI 会议摘要待办 MOS 值打分标准进行评价，并严格按照 JSON 格式输出评价结果。如果提供了白板关键帧图片，请结合图片内容进行综合评价。"
        })

        # 构建用户消息内容
        user_content = []

        # 添加图片（如果有）
        if images:
            user_content.extend(images)

        # 添加文本内容
        prompt_text = self.prompt_template.format(
            asr_transcript=asr_transcript,
            whiteboard_frames=frames_info,
            generated_minutes=generated_minutes
        )

        user_content.append({
            "type": "text",
            "text": prompt_text
        })

        messages.append({
            "role": "user",
            "content": user_content
        })

        last_error = None
        for attempt in range(max_retries):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=(self.temperature if temperature is None else temperature),
                    response_format={"type": "json_object"}
                )

                content = response.choices[0].message.content
                if content is None:
                    raise ValueError("LLM 返回空内容 (content is None)")

                # 调试：打印 LLM 原始响应，方便排查解析问题
                print(f"⚖️  [DEBUG] LLM 原始响应 (前500字符): {repr(content[:500])}")

                # 清洗内容：去掉 Markdown 代码块标记
                cleaned = content.strip()
                if cleaned.startswith("```"):
                    cleaned = re.sub(r'^```json\s*', '', cleaned, flags=re.MULTILINE)
                    cleaned = re.sub(r'```\s*$', '', cleaned)
                    print(f"⚖️  [DEBUG] 清洗后 (前500字符): {repr(cleaned[:500])}")
                    content = cleaned

                result = json.loads(content)
                if not isinstance(result, dict):
                    raise ValueError("LLM 输出不是合法的 JSON 对象")

                # 校验并规整：clamp 分数、补齐维度、统一 overall 口径
                return validate_and_normalize_result(result, images_processed=len(images))

            except Exception as e:
                last_error = e
                print(f"❌ [WARN] 第 {attempt + 1}/{max_retries} 次调用失败: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)

        # 重试耗尽
        print(f"❌ [ERROR] 评价失败，已重试 {max_retries} 次: {last_error}")
        return {
            "error": str(last_error),
            "overall_score": 0.0,
            "metrics": {key: {"score": 0.0, "reason": "LLM 调用失败"} for key in DIMENSION_KEYS},
            "hallucinations": [],
            "missing_information": [],
            "suggestions": [],
            "common_issues": [],
            "images_processed": len(images) if images else 0
        }
    
    def batch_evaluate(self, 
                      samples: List[Dict[str, str]],
                      context: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Evaluate multiple meeting minutes
        
        Args:
            samples: List of samples with 'asr_transcript', 'generated_minutes', and optionally 'whiteboard_frames'
            context: Additional context (optional)
        
        Returns:
            List of evaluation results
        """
        results = []
        for sample in samples:
            result = self.evaluate(
                asr_transcript=sample.get('asr_transcript', ''),
                generated_minutes=sample.get('generated_minutes', ''),
                whiteboard_frames=sample.get('whiteboard_frames'),
                context=context
            )
            results.append(result)
        return results