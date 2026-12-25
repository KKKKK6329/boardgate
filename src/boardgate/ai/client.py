"""模型客户端接口层（不含真实 key；key 经环境变量注入）。
同一组样例多厂商实测材料与记录表模板见 docs/model-compat-test.md（尚未实测）。"""
from __future__ import annotations
import os
from dataclasses import dataclass

@dataclass
class ModelConfig:
    vendor: str            # openai / gemini / deepseek
    model: str
    base_url: str
    api_key_env: str       # 环境变量名，不存明文

VENDORS = {
    "openai": ModelConfig("openai", "", "https://api.openai.com/v1", "OPENAI_API_KEY"),
    "gemini": ModelConfig("gemini", "", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "deepseek": ModelConfig("deepseek", "", "https://api.deepseek.com/v1", "DEEPSEEK_API_KEY"),
}

def available_vendors() -> list[str]:
    return [v for v, c in VENDORS.items() if os.environ.get(c.api_key_env)]
