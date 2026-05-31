from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic_settings import BaseSettings
from pydantic import Field, BaseModel
from dotenv import load_dotenv
import uvicorn
import os
from pathlib import Path
from datetime import datetime
from typing import Optional, Any, Dict
from app_log import log_info, log_ok, log_warn, log_error, log_step

# 必须先加载 .env，再 import 各服务模块（高德/DeepSeek/TTS 均读 os.environ）
load_dotenv()


class Settings(BaseSettings):
    """应用配置"""
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8000, alias="PORT")
    storage_path: str = Field(default="Storage", alias="STORAGE_PATH")
    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:3000",
        alias="CORS_ORIGINS"
    )
    max_audio_size: int = Field(default=50, alias="MAX_AUDIO_SIZE")  # MB
    allowed_audio_types: str = Field(
        default="audio/mpeg,audio/wav,audio/ogg,audio/webm,audio/mp4,audio/x-m4a",
        alias="ALLOWED_AUDIO_TYPES"
    )

    # 阿里云百炼配置
    dashscope_api_key: Optional[str] = Field(default=None, alias="DASHSCOPE_API_KEY")
    bailian_asr_model: str = Field(default="qwen3-asr-flash", alias="BAILIAN_ASR_MODEL")
    bailian_asr_endpoint: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        alias="BAILIAN_ASR_ENDPOINT"
    )

    # DeepSeek 配置
    deepseek_api_key: Optional[str] = Field(default=None, alias="DEEPSEEK_API_KEY")
    deepseek_model: str = Field(default="deepseek-v4-flash", alias="DEEPSEEK_MODEL")
    deepseek_endpoint: str = Field(
        default="https://api.deepseek.com/chat/completions",
        alias="DEEPSEEK_ENDPOINT",
    )
    deepseek_enabled: bool = Field(default=True, alias="DEEPSEEK_ENABLED")

    # 百炼 Qwen TTS
    bailian_tts_model: str = Field(default="qwen3-tts-flash", alias="BAILIAN_TTS_MODEL")
    bailian_tts_endpoint: str = Field(
        default=(
            "https://dashscope.aliyuncs.com/api/v1/services/aigc/"
            "multimodal-generation/generation"
        ),
        alias="BAILIAN_TTS_ENDPOINT",
    )
    bailian_tts_voice: str = Field(default="Cherry", alias="BAILIAN_TTS_VOICE")
    bailian_tts_language_type: str = Field(
        default="Chinese", alias="BAILIAN_TTS_LANGUAGE_TYPE"
    )
    bailian_tts_enabled: bool = Field(default=True, alias="BAILIAN_TTS_ENABLED")

    # 高德 MCP
    amap_mcp_enabled: bool = Field(default=True, alias="AMAP_MCP_ENABLED")
    amap_mcp_url: str = Field(default="", alias="AMAP_MCP_URL")
    amap_maps_api_key: str = Field(default="", alias="AMAP_MAPS_API_KEY")
    amap_web_service_key: str = Field(default="", alias="AMAP_WEB_SERVICE_KEY")
    amap_mcp_distance_type: int = Field(default=0, alias="AMAP_MCP_DISTANCE_TYPE")
    amap_http_geocode_fallback: bool = Field(
        default=True, alias="AMAP_HTTP_GEOCODE_FALLBACK"
    )
    amap_geocode_default_city: str = Field(default="", alias="AMAP_GEOCODE_DEFAULT_CITY")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"


# 加载配置
settings = Settings()

# 将 Settings 同步到 os.environ，供 deepseek/amap 模块读取
if settings.deepseek_api_key:
    os.environ.setdefault("DEEPSEEK_API_KEY", settings.deepseek_api_key)
os.environ.setdefault("DEEPSEEK_MODEL", settings.deepseek_model)
os.environ.setdefault("DEEPSEEK_ENDPOINT", settings.deepseek_endpoint)
os.environ.setdefault(
    "DEEPSEEK_ENABLED",
    "true" if settings.deepseek_enabled else "false",
)
os.environ.setdefault("STORAGE_PATH", settings.storage_path)
if settings.dashscope_api_key:
    os.environ.setdefault("DASHSCOPE_API_KEY", settings.dashscope_api_key)
os.environ.setdefault("BAILIAN_TTS_MODEL", settings.bailian_tts_model)
os.environ.setdefault("BAILIAN_TTS_ENDPOINT", settings.bailian_tts_endpoint)
os.environ.setdefault("BAILIAN_TTS_VOICE", settings.bailian_tts_voice)
os.environ.setdefault("BAILIAN_TTS_LANGUAGE_TYPE", settings.bailian_tts_language_type)
os.environ.setdefault(
    "BAILIAN_TTS_ENABLED",
    "true" if settings.bailian_tts_enabled else "false",
)

# 高德 MCP：必须写入 os.environ（AmapMCPService 不读 pydantic，只读环境变量）
os.environ["AMAP_MCP_ENABLED"] = (
    "true" if settings.amap_mcp_enabled else "false"
)
if settings.amap_mcp_url:
    os.environ["AMAP_MCP_URL"] = settings.amap_mcp_url
if settings.amap_maps_api_key:
    os.environ["AMAP_MAPS_API_KEY"] = settings.amap_maps_api_key
if settings.amap_web_service_key:
    os.environ["AMAP_WEB_SERVICE_KEY"] = settings.amap_web_service_key
os.environ["AMAP_MCP_DISTANCE_TYPE"] = str(settings.amap_mcp_distance_type)
os.environ["AMAP_HTTP_GEOCODE_FALLBACK"] = (
    "true" if settings.amap_http_geocode_fallback else "false"
)
if settings.amap_geocode_default_city:
    os.environ["AMAP_GEOCODE_DEFAULT_CITY"] = settings.amap_geocode_default_city

from amap_mcp_service import get_amap_service, reset_amap_service
from deepseek_service import get_deepseek_service, reset_deepseek_service
from bailian_tts_service import get_bailian_tts_service, reset_bailian_tts_service

reset_amap_service()
reset_deepseek_service()
reset_bailian_tts_service()

if settings.amap_maps_api_key or settings.amap_mcp_url:
    log_ok("高德 MCP 配置已加载")
else:
    log_warn("未检测到 AMAP_MAPS_API_KEY，高德查询将失败")

# 创建 FastAPI 应用
app = FastAPI(
    title="语音助手后端服务",
    description="音频文件上传和处理服务",
    version="1.0.0"
)

# 配置 CORS
origins = [origin.strip() for origin in settings.cors_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 确保存储目录存在
STORAGE_DIR = Path(settings.storage_path)
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

# 挂载静态文件目录，允许前端播放音频文件
app.mount("/api/storage", StaticFiles(directory=settings.storage_path), name="storage")


def _clear_proxy_env() -> None:
    for var in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        os.environ.pop(var, None)


async def _run_query_pipeline(
    query: str, trace_stem: str, *, enable_tts: bool = True
) -> Dict[str, Any]:
    """
    用户文本 → DeepSeek 提取 → 高德 MCP → DeepSeek 整合 →（可选）百炼 TTS
    """
    pipeline: Dict[str, Any] = {
        "deepseek_extract": None,
        "amap": None,
        "deepseek_reply": None,
        "tts": None,
        "reply_text": None,
        "reply_audio_url": None,
        "reply_audio_filename": None,
        "summary": None,
        # 兼容旧字段名
        "deepseek": None,
    }

    log_step("查询流水线", f"trace_stem={trace_stem}")

    deepseek = get_deepseek_service()
    extract = await deepseek.extract_addresses(query, trace_stem)
    pipeline["deepseek_extract"] = {
        "success": extract.get("success"),
        "origin_address": extract.get("origin_address"),
        "destination_address": extract.get("destination_address"),
        "origin_city": extract.get("origin_city"),
        "destination_city": extract.get("destination_city"),
        "intent": extract.get("intent"),
        "confidence": extract.get("confidence"),
        "saved_path": extract.get("saved_path"),
        "error": extract.get("error"),
    }
    pipeline["deepseek"] = pipeline["deepseek_extract"]

    amap_result: Optional[Dict[str, Any]] = None
    intent = extract.get("intent") or "unknown"

    if extract.get("success"):
        amap = get_amap_service()
        if intent == "meeting_point":
            log_info("意图=见面地点推荐，走中点逆地理链路")
            amap_result = await amap.suggest_meeting_point(
                location_a=extract["origin_address"],
                location_b=extract["destination_address"],
                city_a=extract.get("origin_city"),
                city_b=extract.get("destination_city"),
                trace_stem=trace_stem,
            )
            if amap_result.get("success"):
                mid = amap_result["midpoint"]["formatted_address"]
                dist = amap_result["distance"].get("text") or "未知"
                pipeline["summary"] = (
                    f"您在{extract['origin_address']}，朋友在{extract['destination_address']}，"
                    f"建议在「{mid}」一带见面，两地直线距离约 {dist}"
                )
            else:
                pipeline["summary"] = amap_result.get("error") or "见面地点计算失败"
        else:
            amap_result = await amap.route_from_addresses(
                origin_address=extract["origin_address"],
                destination_address=extract["destination_address"],
                origin_city=extract.get("origin_city"),
                destination_city=extract.get("destination_city"),
                trace_stem=trace_stem,
            )
            if amap_result.get("success"):
                o = amap_result["origin"]["formatted_address"] or extract["origin_address"]
                d = (
                    amap_result["destination"]["formatted_address"]
                    or extract["destination_address"]
                )
                dist = amap_result["distance"]["text"]
                dur = amap_result["distance"].get("duration_text") or ""
                pipeline["summary"] = (
                    f"从「{o}」到「{d}」距离约 {dist}"
                    + (f"，预计 {dur}" if dur else "")
                )
            else:
                pipeline["summary"] = amap_result.get("error") or "高德路线计算失败"
        pipeline["amap"] = amap_result
        if not amap_result.get("success"):
            log_warn(f"高德未完成：{pipeline['summary']}")
    else:
        pipeline["summary"] = extract.get("error") or "未能识别出完整起终点"
        log_warn(f"地址提取未完成：{pipeline['summary']}")

    reply = await deepseek.synthesize_route_reply(
        user_query=query,
        extract=extract,
        amap_route=amap_result,
        trace_stem=trace_stem,
    )
    pipeline["deepseek_reply"] = {
        "success": reply.get("success"),
        "reply_text": reply.get("reply_text"),
        "saved_path": reply.get("saved_path"),
        "error": reply.get("error"),
    }

    if reply.get("success"):
        pipeline["reply_text"] = reply["reply_text"]
        pipeline["summary"] = reply["reply_text"]

        if enable_tts:
            tts = get_bailian_tts_service()
            tts_result = await tts.synthesize(reply["reply_text"], trace_stem)
            pipeline["tts"] = {
                "success": tts_result.get("success"),
                "audio_url": tts_result.get("audio_url"),
                "audio_filename": tts_result.get("audio_filename"),
                "saved_path": tts_result.get("saved_path"),
                "error": tts_result.get("error"),
            }
            if tts_result.get("success"):
                pipeline["reply_audio_url"] = tts_result["audio_url"]
                pipeline["reply_audio_filename"] = tts_result["audio_filename"]
                log_ok("查询流水线全部完成（含 TTS）")
            else:
                log_warn(f"TTS 未生成：{tts_result.get('error')}")
        else:
            log_ok("查询流水线完成（未启用 TTS）")
    else:
        log_warn(f"DeepSeek 整合回复失败：{reply.get('error')}")

    return pipeline


@app.get("/")
async def root():
    """健康检查接口"""
    return {
        "status": "ok",
        "message": "语音助手后端服务正在运行",
        "version": "1.1.0",
        "features": ["upload-audio", "chat", "amap-mcp", "deepseek", "bailian-tts"],
    }


@app.get("/api/health")
async def health():
    """供前端/排查确认当前后端是否为新版本（含文字对话）"""
    amap_ok = bool(settings.amap_maps_api_key or settings.amap_mcp_url)
    return {
        "status": "ok",
        "version": "1.1.0",
        "chat_enabled": True,
        "amap_configured": amap_ok,
        "deepseek_configured": bool(settings.deepseek_api_key),
        "dashscope_configured": bool(settings.dashscope_api_key),
    }


@app.post("/api/upload-audio")
async def upload_audio(file: UploadFile = File(...)):
    """
    上传音频 → 百炼 ASR → DeepSeek 提取起终点 → 高德 MCP 距离
    """
    try:
        content_type = file.content_type.split(";")[0].strip() if file.content_type else ""
        allowed_types = [t.strip() for t in settings.allowed_audio_types.split(",")]
        if content_type not in allowed_types:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的文件类型: {file.content_type}。支持的类型: {', '.join(allowed_types)}"
            )

        contents = await file.read()
        file_size_mb = len(contents) / (1024 * 1024)

        if file_size_mb > settings.max_audio_size:
            raise HTTPException(
                status_code=400,
                detail=f"文件太大: {file_size_mb:.2f}MB。最大允许: {settings.max_audio_size}MB"
            )

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        original_filename = file.filename or "audio"
        unique_filename = f"{timestamp}_{original_filename}"
        trace_stem = Path(unique_filename).stem

        log_step("上传音频", f"{original_filename} ({file_size_mb:.2f}MB)")

        file_path = STORAGE_DIR / unique_filename
        with open(file_path, "wb") as f:
            f.write(contents)
        log_ok(f"音频已保存：{unique_filename}")

        transcription = None
        asr_saved_path = None
        pipeline_result = None

        if settings.dashscope_api_key:
            try:
                import base64
                import httpx
                import json

                _clear_proxy_env()
                log_step("百炼 ASR", f"模型={settings.bailian_asr_model}")

                base64_str = base64.b64encode(contents).decode("utf-8")
                mime_type = content_type if content_type else "audio/webm"
                data_url = f"data:{mime_type};base64,{base64_str}"

                headers = {
                    "Authorization": f"Bearer {settings.dashscope_api_key}",
                    "Content-Type": "application/json"
                }

                payload = {
                    "model": settings.bailian_asr_model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_audio",
                                    "input_audio": {"data": data_url}
                                }
                            ]
                        }
                    ],
                    "extra_body": {
                        "asr_options": {"enable_itn": False}
                    }
                }

                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.post(
                        settings.bailian_asr_endpoint,
                        json=payload,
                        headers=headers
                    )

                    if response.status_code == 200:
                        asr_result = response.json()
                        if "choices" in asr_result and len(asr_result["choices"]) > 0:
                            choice = asr_result["choices"][0]
                            if "message" in choice and "content" in choice["message"]:
                                transcription = choice["message"]["content"]

                        asr_filename = f"{trace_stem}_asr.json"
                        asr_file_path = STORAGE_DIR / asr_filename
                        with open(asr_file_path, "w", encoding="utf-8") as asr_f:
                            json.dump(asr_result, asr_f, ensure_ascii=False, indent=4)
                        asr_saved_path = str(asr_file_path)

                        if transcription:
                            log_ok(f"ASR 识别完成：{transcription}")
                            pipeline_result = await _run_query_pipeline(
                                transcription, trace_stem
                            )
                        else:
                            log_warn("ASR 响应中无 transcription 文本")
                    else:
                        log_error(
                            f"百炼 ASR 失败 HTTP {response.status_code}: "
                            f"{response.text[:200]}"
                        )
            except Exception as asr_error:
                log_error(f"百炼 ASR 异常: {asr_error}")
        else:
            log_warn("未配置 DASHSCOPE_API_KEY，跳过 ASR")

        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "message": "文件上传成功",
                "data": {
                    "filename": unique_filename,
                    "original_filename": original_filename,
                    "file_size": f"{file_size_mb:.2f}MB",
                    "content_type": file.content_type,
                    "saved_path": str(file_path),
                    "upload_time": datetime.now().isoformat(),
                    "transcription": transcription,
                    "asr_saved_path": asr_saved_path,
                    "pipeline": pipeline_result,
                }
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        log_error(f"上传失败: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"文件上传失败: {str(e)}"
        )


class ChatRequest(BaseModel):
    message: str


@app.post("/api/chat")
async def chat(request: ChatRequest):
    """
    文字对话：与语音上传共用同一套查询流水线。
    """
    query = (request.message or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="消息不能为空")

    trace_stem = f"chat_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
    log_step("文字对话", query[:80] + ("…" if len(query) > 80 else ""))

    try:
        pipeline_result = await _run_query_pipeline(query, trace_stem)
        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "response": pipeline_result.get("reply_text")
                or pipeline_result.get("summary")
                or "暂时无法回答，请换个说法试试。",
                "data": {
                    "query": query,
                    "reply_text": pipeline_result.get("reply_text"),
                    "reply_audio_url": pipeline_result.get("reply_audio_url"),
                    "reply_audio_filename": pipeline_result.get(
                        "reply_audio_filename"
                    ),
                    "pipeline": pipeline_result,
                },
            },
        )
    except Exception as e:
        log_error(f"对话处理失败: {e}")
        raise HTTPException(status_code=500, detail=f"对话处理失败: {str(e)}")


@app.get("/api/files")
async def list_files():
    """列出 Storage 中的文件"""
    try:
        files = []
        for file_path in STORAGE_DIR.iterdir():
            if file_path.is_file():
                stat = file_path.stat()
                files.append({
                    "filename": file_path.name,
                    "size": f"{stat.st_size / (1024 * 1024):.2f}MB",
                    "created_time": datetime.fromtimestamp(stat.st_ctime).isoformat()
                })

        return {
            "success": True,
            "count": len(files),
            "files": files
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"获取文件列表失败: {str(e)}"
        )


# ========== 高德 MCP API 端点 ==========

class GeocodeRequest(BaseModel):
    address: str
    city: Optional[str] = None


class DistanceRequest(BaseModel):
    origin_address: str
    destination_address: str
    origin_city: Optional[str] = None
    destination_city: Optional[str] = None
    distance_type: Optional[int] = None


@app.post("/api/amap/geocode")
async def geocode(request: GeocodeRequest):
    try:
        amap_service = get_amap_service()
        result = await amap_service.geocode(
            address=request.address,
            city=request.city
        )

        if result["success"]:
            return JSONResponse(
                status_code=200,
                content={
                    "success": True,
                    "data": {
                        "lng": result["lng"],
                        "lat": result["lat"],
                        "formatted_address": result["formatted_address"],
                        "level": result["level"],
                        "city": result["city"],
                        "candidates_count": result["candidates_count"],
                        "used_default_city": result["used_default_city"]
                    },
                    "meta": {
                        "via_mcp": result["via_mcp"],
                        "fallback_reason": result["fallback_reason"],
                        "mcp_trace_path": result.get("mcp_trace_path"),
                    }
                }
            )
        raise HTTPException(
            status_code=400,
            detail=f"地理编码失败: {result.get('error', 'Unknown error')}"
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"服务器错误: {str(e)}")


@app.post("/api/amap/distance")
async def calculate_distance(request: DistanceRequest):
    try:
        amap_service = get_amap_service()
        route = await amap_service.route_from_addresses(
            origin_address=request.origin_address,
            destination_address=request.destination_address,
            origin_city=request.origin_city,
            destination_city=request.destination_city,
            distance_type=request.distance_type,
        )

        if route["success"]:
            return JSONResponse(
                status_code=200,
                content={
                    "success": True,
                    "data": {
                        "origin": route["origin"],
                        "destination": route["destination"],
                        "distance": route["distance"],
                    },
                    "meta": {
                        "mcp_trace_paths": route.get("mcp_trace_paths", []),
                    }
                }
            )
        raise HTTPException(
            status_code=400,
            detail=route.get("error", "距离计算失败")
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"服务器错误: {str(e)}")


if __name__ == "__main__":
    log_info(f"服务启动：http://{settings.host}:{settings.port}")
    log_info(f"存储目录：{STORAGE_DIR.absolute()}")
    log_info(f"API 文档：http://localhost:{settings.port}/docs")

    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info"
    )
