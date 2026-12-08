"""Shared OpenAI-compatible client and context formatting."""
import os
from typing import List

from openai import AsyncOpenAI

LLM_API_KEY = os.getenv("OPENAI_API_KEY", "")
LLM_API_BASE = os.getenv("OPENAI_API_BASE") or "https://api.openai.com/v1"
LLM_MODEL = os.getenv("OPENAI_VISION_MODEL") or "gpt-4.1-mini"


class LLMService:
    """大语言模型服务"""

    def __init__(self):
        self.client = AsyncOpenAI(api_key=LLM_API_KEY, base_url=LLM_API_BASE)
        self.model = LLM_MODEL

    def _build_context(self, search_results: List[dict]) -> str:
        """构建上下文"""
        context_parts = []
        for i, r in enumerate(search_results[:5], 1):
            doc_name = r.get('doc', '未知文档')
            page = r.get('page', 0)
            text = r.get('text', '')
            
            # 如果有表格结构，优先使用表格结构
            table_headers = r.get('table_headers', [])
            table_rows = r.get('table_rows', [])
            table_title = r.get('table_title', '')
            
            if table_headers and table_rows:
                # 构建表格文本，明确告知 LLM 使用原始列名
                table_text = f"【表格"
                if table_title:
                    table_text += f"：{table_title}"
                table_text += f"】（{doc_name} · 第{page}页）\n"
                table_text += "【重要】下表列名必须原样使用，不得修改：\n"
                table_text += " | ".join(str(h) for h in table_headers) + "\n"
                table_text += " | ".join(["---"] * len(table_headers)) + "\n"
                for row in table_rows:
                    table_text += " | ".join(str(cell) for cell in row) + "\n"
                context_parts.append(f"[来源{i}] {table_text}")
            elif r.get('source'):
                # 图片结果
                context_parts.append(f"[来源{i}]（{doc_name} · 第{page}页）\n[图片] {r.get('text', '')}\n图片链接: {r['source']}")
            else:
                context_parts.append(f"[来源{i}]（{doc_name} · 第{page}页）\n{text}")
        return "\n\n".join(context_parts)

    async def summarize_memory(self, previous: str, transcript: str) -> str:
        prompt = f"""请把以下对话压缩成供后续对话使用的长期记忆。
保留：用户目标、已确认事实、产品型号和参数、未解决问题、用户偏好。
删除：寒暄、重复内容、无关细节。使用简洁中文，不要提及“摘要”或“文档”。
已有记忆：{previous or '无'}
新增对话：{transcript}
只输出记忆内容。"""
        try:
            response = await self.client.chat.completions.create(model=self.model, messages=[{"role":"user","content":prompt}], temperature=0.1, max_tokens=700, timeout=60.0)
            return (response.choices[0].message.content or previous).strip()
        except Exception:
            return previous


llm_service = LLMService()
