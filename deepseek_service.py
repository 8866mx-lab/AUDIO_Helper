"""
DeepSeek 地址提取服务

ASR 转写文本 → DeepSeek JSON 模式 → 提取起点/终点地址，供高德 MCP 使用。
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

from app_log import log_error, log_info, log_ok, log_step, log_warn

ADDRESS_EXTRACT_SYSTEM = """你是语音助手里的地址解析模块。用户会用中文描述出行、距离或「在哪见面合适」等问题。

请从用户语句中提取两个地点，并严格只输出一个 JSON 对象，不要输出其它文字。字段说明：
- origin_address（必填）：起点/用户所在城市或地点（如「北京」「百子湾地铁站」）
- destination_address（必填）：终点/对方所在城市或地点（如「杭州」「双合地铁站」）
- 北京地铁站点请写全称「xx地铁站」，不要只写「xx站」
- origin_city（选填）：起点城市，有助于消歧
- destination_city（选填）：终点城市
- intent（必填）：distance_query | route_query | meeting_point | unknown
  - distance_query：问两地距离、多远
  - route_query：问怎么走、路线
  - meeting_point：两人分处两地，问在哪见面合适、中点、相见地点（如「我在北京朋友在杭州在哪见」）
- confidence（选填）：high | medium | low
- note（选填）：无法确定时的简短说明

规则：
- meeting_point 时，origin=用户侧地点，destination=对方侧地点，并尽量填 origin_city / destination_city
- 若只能识别出一个地点，缺失的一方用空字符串 ""
- 完全无法识别时，两地址均为 ""
"""

ROUTE_REPLY_SYSTEM = """你是语音出行助手。根据用户原话、意图、地址提取结果和高德地图查询结果，生成一段适合语音朗读的中文回复。

要求：
- 1～3 句话，总长度不超过 280 字
- 口语化、简洁、信息准确
- distance_query / route_query：说明起点、终点、距离；有预计时长则提及
- meeting_point：说明双方城市、推荐相见区域（中点逆地理结果）、两地直线距离，并给 1 条务实建议（如优先高铁枢纽城市）
- 失败时礼貌说明原因并给简短建议
- 只输出回复正文，不要 JSON、不要 markdown、不要列表符号
"""


class DeepSeekService:
    def __init__(self):
        self.api_key = os.getenv("DEEPSEEK_API_KEY", "")
        self.model = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
        self.endpoint = os.getenv(
            "DEEPSEEK_ENDPOINT",
            "https://api.deepseek.com/chat/completions",
        )
        self.enabled = os.getenv("DEEPSEEK_ENABLED", "true").lower() == "true"
        self.storage_dir = Path(os.getenv("STORAGE_PATH", "Storage"))
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def _clear_proxies(self) -> None:
        for var in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "all_proxy",
        ):
            os.environ.pop(var, None)

    def _save_artifact(
        self, stem: str, data: Dict[str, Any], suffix: str = "deepseek"
    ) -> str:
        filename = f"{stem}_{suffix}.json"
        path = self.storage_dir / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return str(path)

    async def _chat_completion(
        self,
        messages: list,
        *,
        json_mode: bool = False,
        max_tokens: int = 512,
        temperature: float = 0.3,
    ) -> Dict[str, Any]:
        """通用 DeepSeek 对话请求"""
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "thinking": {"type": "disabled"},
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        self._clear_proxies()
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                self.endpoint, json=payload, headers=headers
            )
        return {
            "http_status": response.status_code,
            "body": response.json() if response.status_code == 200 else None,
            "text": response.text[:500] if response.status_code != 200 else None,
        }

    def _parse_message_content(self, raw: Optional[Dict]) -> str:
        if not raw or not raw.get("choices"):
            return ""
        msg = raw["choices"][0].get("message") or {}
        return (msg.get("content") or "").strip()

    async def extract_addresses(
        self, query: str, trace_stem: str
    ) -> Dict[str, Any]:
        """
        从用户 Query（通常为 ASR 文本）提取起终点地址。

        Returns:
            success, origin_address, destination_address, origin_city,
            destination_city, intent, confidence, error, saved_path, raw
        """
        result: Dict[str, Any] = {
            "success": False,
            "origin_address": "",
            "destination_address": "",
            "origin_city": None,
            "destination_city": None,
            "intent": "unknown",
            "confidence": "low",
            "error": None,
            "saved_path": None,
            "raw": None,
        }

        if not self.enabled:
            result["error"] = "DeepSeek 未启用（DEEPSEEK_ENABLED=false）"
            log_warn(result["error"])
            return result

        if not self.api_key:
            result["error"] = "未配置 DEEPSEEK_API_KEY"
            log_warn(result["error"])
            return result

        if not (query or "").strip():
            result["error"] = "Query 为空，跳过地址提取"
            log_warn(result["error"])
            return result

        log_step("DeepSeek 地址提取", f"模型={self.model}，文本长度={len(query)}")

        started = datetime.now().isoformat()

        try:
            chat = await self._chat_completion(
                [
                    {"role": "system", "content": ADDRESS_EXTRACT_SYSTEM},
                    {"role": "user", "content": query.strip()},
                ],
                json_mode=True,
                max_tokens=512,
                temperature=0.1,
            )

            artifact: Dict[str, Any] = {
                "trace_stem": trace_stem,
                "operation": "extract_addresses",
                "started_at": started,
                "finished_at": datetime.now().isoformat(),
                "model": self.model,
                "endpoint": self.endpoint.split("?")[0],
                "query_preview": query[:500],
                "http_status": chat["http_status"],
            }

            if chat["http_status"] != 200:
                result["error"] = (
                    f"DeepSeek HTTP {chat['http_status']}: {chat.get('text', '')}"
                )
                artifact["error"] = result["error"]
                result["saved_path"] = self._save_artifact(
                    trace_stem, artifact, suffix="deepseek_extract"
                )
                log_error(result["error"])
                return result

            raw = chat["body"]
            artifact["raw_response"] = raw
            result["raw"] = raw

            content = self._parse_message_content(raw)

            if not content:
                result["error"] = "DeepSeek 返回空 content"
                artifact["parse_error"] = result["error"]
                result["saved_path"] = self._save_artifact(
                    trace_stem, artifact, suffix="deepseek_extract"
                )
                log_error(result["error"])
                return result

            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as e:
                result["error"] = f"JSON 解析失败: {e}"
                artifact["parse_error"] = result["error"]
                artifact["content_preview"] = content[:500]
                result["saved_path"] = self._save_artifact(
                    trace_stem, artifact, suffix="deepseek_extract"
                )
                log_error(result["error"])
                return result

            artifact["parsed"] = parsed
            result["saved_path"] = self._save_artifact(
                trace_stem, artifact, suffix="deepseek_extract"
            )

            origin = (parsed.get("origin_address") or "").strip()
            dest = (parsed.get("destination_address") or "").strip()
            intent = (parsed.get("intent") or "unknown").strip()
            result.update(
                {
                    "success": bool(origin and dest),
                    "origin_address": origin,
                    "destination_address": dest,
                    "origin_city": parsed.get("origin_city") or None,
                    "destination_city": parsed.get("destination_city") or None,
                    "intent": intent,
                    "confidence": parsed.get("confidence") or "medium",
                }
            )

            if result["success"]:
                log_ok(
                    f"起终点提取成功：起点「{origin}」→ 终点「{dest}」"
                    f"（置信度={result['confidence']}）"
                )
            else:
                result["error"] = parsed.get("note") or "未能提取完整起终点地址"
                log_warn(f"地址提取不完整：{result['error']}")

            log_info(f"DeepSeek 留档已保存：{result['saved_path']}")
            return result

        except Exception as e:
            result["error"] = str(e)
            log_error(f"DeepSeek 调用异常: {e}")
            return result

    async def synthesize_route_reply(
        self,
        user_query: str,
        extract: Dict[str, Any],
        amap_route: Optional[Dict[str, Any]],
        trace_stem: str,
    ) -> Dict[str, Any]:
        """
        将高德 MCP 结果整合为适合 TTS 朗读的自然语言回复。
        """
        result: Dict[str, Any] = {
            "success": False,
            "reply_text": "",
            "error": None,
            "saved_path": None,
        }

        if not self.enabled:
            result["error"] = "DeepSeek 未启用"
            log_warn(result["error"])
            return result
        if not self.api_key:
            result["error"] = "未配置 DEEPSEEK_API_KEY"
            log_warn(result["error"])
            return result

        log_step("DeepSeek 整合回复", f"模型={self.model}")

        context = {
            "user_query": user_query,
            "extract": {
                "origin": extract.get("origin_address"),
                "destination": extract.get("destination_address"),
                "origin_city": extract.get("origin_city"),
                "destination_city": extract.get("destination_city"),
                "confidence": extract.get("confidence"),
            },
            "amap": amap_route or {},
        }
        user_content = (
            "请根据以下 JSON 数据生成语音回复：\n"
            + json.dumps(context, ensure_ascii=False, indent=2)
        )

        started = datetime.now().isoformat()
        try:
            chat = await self._chat_completion(
                [
                    {"role": "system", "content": ROUTE_REPLY_SYSTEM},
                    {"role": "user", "content": user_content},
                ],
                json_mode=False,
                max_tokens=400,
                temperature=0.5,
            )

            artifact: Dict[str, Any] = {
                "trace_stem": trace_stem,
                "operation": "synthesize_reply",
                "started_at": started,
                "finished_at": datetime.now().isoformat(),
                "model": self.model,
                "context_preview": context,
                "http_status": chat["http_status"],
            }

            if chat["http_status"] != 200:
                result["error"] = (
                    f"DeepSeek HTTP {chat['http_status']}: {chat.get('text', '')}"
                )
                artifact["error"] = result["error"]
                result["saved_path"] = self._save_artifact(
                    trace_stem, artifact, suffix="deepseek_reply"
                )
                log_error(result["error"])
                return result

            raw = chat["body"]
            artifact["raw_response"] = raw
            reply = self._parse_message_content(raw)

            if not reply:
                result["error"] = "DeepSeek 回复为空"
                artifact["error"] = result["error"]
                result["saved_path"] = self._save_artifact(
                    trace_stem, artifact, suffix="deepseek_reply"
                )
                log_error(result["error"])
                return result

            artifact["reply_text"] = reply
            result["saved_path"] = self._save_artifact(
                trace_stem, artifact, suffix="deepseek_reply"
            )
            result.update({"success": True, "reply_text": reply})
            preview = reply[:80] + ("…" if len(reply) > 80 else "")
            log_ok(f"整合回复完成（{len(reply)} 字）：{preview}")
            return result

        except Exception as e:
            result["error"] = str(e)
            log_error(f"DeepSeek 整合回复异常: {e}")
            return result


_deepseek_service: Optional[DeepSeekService] = None


def reset_deepseek_service() -> None:
    global _deepseek_service
    _deepseek_service = None


def get_deepseek_service() -> DeepSeekService:
    global _deepseek_service
    if _deepseek_service is None:
        _deepseek_service = DeepSeekService()
    return _deepseek_service
