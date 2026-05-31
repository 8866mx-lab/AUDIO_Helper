"""快速测试：高德结果 → DeepSeek 整合 → 百炼 TTS"""
import asyncio
from dotenv import load_dotenv

load_dotenv()

from deepseek_service import get_deepseek_service
from bailian_tts_service import get_bailian_tts_service


async def main():
    user_query = "从天安门到北京西站有多远"
    extract = {
        "success": True,
        "origin_address": "天安门",
        "destination_address": "北京西站",
        "origin_city": "北京",
        "destination_city": "北京",
        "confidence": "high",
    }
    amap_route = {
        "success": True,
        "origin": {
            "query_address": "天安门",
            "formatted_address": "天安门",
            "lng": 116.397463,
            "lat": 39.909187,
            "via_mcp": True,
        },
        "destination": {
            "query_address": "北京西站",
            "formatted_address": "北京西站",
            "lng": 116.322033,
            "lat": 39.894912,
            "via_mcp": True,
        },
        "distance": {
            "meters": 6634,
            "text": "6.63公里",
            "duration_seconds": None,
            "duration_text": None,
            "via_mcp": True,
        },
    }

    ds = get_deepseek_service()
    reply = await ds.synthesize_route_reply(
        user_query, extract, amap_route, "test_pipeline"
    )
    print("reply success:", reply.get("success"))
    if not reply.get("success"):
        print("reply error:", reply.get("error"))
        return
    print("reply text:", reply.get("reply_text"))

    tts = get_bailian_tts_service()
    tts_result = await tts.synthesize(reply["reply_text"], "test_pipeline")
    print("tts success:", tts_result.get("success"))
    if tts_result.get("success"):
        print("audio:", tts_result.get("audio_path"))
    else:
        print("tts error:", tts_result.get("error"))


if __name__ == "__main__":
    asyncio.run(main())
