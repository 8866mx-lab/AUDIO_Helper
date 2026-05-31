"""
百炼 Qwen-TTS 语音合成服务

将 DeepSeek 整合后的文本 → 百炼 qwen3-tts-flash → 下载音频到 Storage。
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx

from app_log import log_error, log_info, log_ok, log_step, log_warn


class BailianTTSService:
    def __init__(self):
        self.api_key = os.getenv("DASHSCOPE_API_KEY", "")
        self.model = os.getenv("BAILIAN_TTS_MODEL", "qwen3-tts-flash")
        self.endpoint = os.getenv(
            "BAILIAN_TTS_ENDPOINT",
            "https://dashscope.aliyuncs.com/api/v1/services/aigc/"
            "multimodal-generation/generation",
        )
        self.voice = os.getenv("BAILIAN_TTS_VOICE", "Cherry")
        self.language_type = os.getenv("BAILIAN_TTS_LANGUAGE_TYPE", "Chinese")
        self.enabled = os.getenv("BAILIAN_TTS_ENABLED", "true").lower() == "true"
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

    def _guess_extension(self, url: str, content_type: Optional[str]) -> str:
        path = urlparse(url).path.lower()
        for ext in (".wav", ".mp3", ".ogg", ".m4a"):
            if path.endswith(ext):
                return ext.lstrip(".")
        if content_type:
            if "mpeg" in content_type or "mp3" in content_type:
                return "mp3"
            if "wav" in content_type:
                return "wav"
            if "ogg" in content_type:
                return "ogg"
        return "wav"

    async def synthesize(self, text: str, trace_stem: str) -> Dict[str, Any]:
        """
        非流式 TTS：返回本地保存路径与可访问的静态文件名。
        """
        result: Dict[str, Any] = {
            "success": False,
            "audio_filename": None,
            "audio_path": None,
            "audio_url": None,
            "remote_audio_url": None,
            "error": None,
            "saved_path": None,
        }

        if not self.enabled:
            result["error"] = "百炼 TTS 未启用（BAILIAN_TTS_ENABLED=false）"
            log_warn(result["error"])
            return result
        if not self.api_key:
            result["error"] = "未配置 DASHSCOPE_API_KEY"
            log_warn(result["error"])
            return result
        if not (text or "").strip():
            result["error"] = "TTS 文本为空"
            log_warn(result["error"])
            return result

        # 百炼 Qwen-TTS 文本长度限制，截断过长内容
        speak_text = text.strip()
        if len(speak_text) > 600:
            speak_text = speak_text[:597] + "…"
            log_warn("TTS 文本超过 600 字，已截断")

        log_step("百炼 TTS", f"模型={self.model}，音色={self.voice}，字数={len(speak_text)}")

        payload = {
            "model": self.model,
            "input": {
                "text": speak_text,
                "voice": self.voice,
                "language_type": self.language_type,
            },
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        started = datetime.now().isoformat()
        artifact: Dict[str, Any] = {
            "trace_stem": trace_stem,
            "started_at": started,
            "model": self.model,
            "voice": self.voice,
            "language_type": self.language_type,
            "text_preview": speak_text[:300],
        }

        self._clear_proxies()
        try:
            async with httpx.AsyncClient(timeout=90.0) as client:
                response = await client.post(
                    self.endpoint, json=payload, headers=headers
                )

            artifact["http_status"] = response.status_code
            artifact["finished_at"] = datetime.now().isoformat()

            if response.status_code != 200:
                result["error"] = (
                    f"百炼 TTS HTTP {response.status_code}: {response.text[:300]}"
                )
                artifact["error"] = result["error"]
                result["saved_path"] = self._save_artifact(trace_stem, artifact)
                log_error(result["error"])
                return result

            data = response.json()
            artifact["raw_response"] = data

            if data.get("code"):
                result["error"] = (
                    f"百炼 TTS 业务错误: {data.get('code')} {data.get('message', '')}"
                )
                artifact["error"] = result["error"]
                result["saved_path"] = self._save_artifact(trace_stem, artifact)
                log_error(result["error"])
                return result

            output = data.get("output") or {}
            audio = output.get("audio") or {}
            remote_url = audio.get("url")
            if not remote_url:
                result["error"] = "百炼 TTS 响应中无 audio.url"
                artifact["error"] = result["error"]
                result["saved_path"] = self._save_artifact(trace_stem, artifact)
                log_error(result["error"])
                return result

            result["remote_audio_url"] = remote_url
            log_info("百炼 TTS 合成成功，正在下载音频…")

            async with httpx.AsyncClient(timeout=60.0) as client:
                audio_resp = await client.get(remote_url)
                audio_resp.raise_for_status()
                audio_bytes = audio_resp.content
                content_type = audio_resp.headers.get("content-type")

            ext = self._guess_extension(remote_url, content_type)
            filename = f"{trace_stem}_reply_tts.{ext}"
            local_path = self.storage_dir / filename
            with open(local_path, "wb") as f:
                f.write(audio_bytes)

            artifact["local_audio"] = {
                "filename": filename,
                "size_bytes": len(audio_bytes),
                "content_type": content_type,
            }
            result["saved_path"] = self._save_artifact(trace_stem, artifact)
            result.update(
                {
                    "success": True,
                    "audio_filename": filename,
                    "audio_path": str(local_path),
                    "audio_url": f"/api/storage/{filename}",
                }
            )
            log_ok(f"TTS 音频已保存：{filename}（{len(audio_bytes) / 1024:.1f} KB）")
            return result

        except Exception as e:
            result["error"] = str(e)
            artifact["error"] = str(e)
            artifact["finished_at"] = datetime.now().isoformat()
            result["saved_path"] = self._save_artifact(trace_stem, artifact)
            log_error(f"百炼 TTS 异常: {e}")
            return result

    def _save_artifact(self, stem: str, data: Dict[str, Any]) -> str:
        path = self.storage_dir / f"{stem}_tts.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return str(path)


_tts_service: Optional[BailianTTSService] = None


def reset_bailian_tts_service() -> None:
    global _tts_service
    _tts_service = None


def get_bailian_tts_service() -> BailianTTSService:
    global _tts_service
    if _tts_service is None:
        _tts_service = BailianTTSService()
    return _tts_service
