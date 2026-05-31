"""
高德 MCP 服务模块

按照 amap-mcp-service skill 规范实现：
- 完整的 MCP 调用链记录
- 规范的环境变量处理
- REST 回退支持
- 城市与多候选处理
- 密钥脱敏
"""

import os
import re
import json
import httpx
from datetime import datetime
from typing import Optional, Dict, Any, List
from pathlib import Path
from urllib.parse import urlparse
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app_log import log_error, log_info, log_ok, log_step, log_warn


class AmapMCPService:
    """高德 MCP 服务"""
    
    def __init__(self):
        self.mcp_enabled = os.getenv("AMAP_MCP_ENABLED", "true").lower() == "true"
        self.mcp_url = os.getenv("AMAP_MCP_URL", "")
        self.maps_api_key = os.getenv("AMAP_MAPS_API_KEY", "")
        self.web_service_key = os.getenv("AMAP_WEB_SERVICE_KEY", "")
        self.distance_type = int(os.getenv("AMAP_MCP_DISTANCE_TYPE", "0"))
        self.http_fallback = os.getenv("AMAP_HTTP_GEOCODE_FALLBACK", "true").lower() == "true"
        self.default_city = os.getenv("AMAP_GEOCODE_DEFAULT_CITY", "")
        
        # 拼接 MCP URL
        if not self.mcp_url and self.maps_api_key:
            self.mcp_url = f"https://mcp.amap.com/mcp?key={self.maps_api_key}"
        elif not self.mcp_url and self.web_service_key:
            self.mcp_url = f"https://mcp.amap.com/mcp?key={self.web_service_key}"
        
        # MCP 完整调用链留档目录（与音频/ASR 等同目录，便于对照查看）
        self.storage_dir = Path(os.getenv("STORAGE_PATH", "Storage"))
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
    def _get_url_host(self, url: str) -> str:
        """获取 URL 的 host 部分（脱敏）"""
        if not url:
            return ""
        try:
            parsed = urlparse(url)
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        except:
            return "invalid_url"
    
    def _preview_dict(self, data: Any, max_items: int = 5) -> Any:
        """生成数据预览（用于留档，避免过大）"""
        if isinstance(data, dict):
            if len(data) <= max_items:
                return {k: self._preview_dict(v, max_items) for k, v in data.items()}
            else:
                preview = {k: self._preview_dict(v, max_items) 
                          for k, v in list(data.items())[:max_items]}
                preview["__truncated__"] = f"...{len(data) - max_items} more items"
                return preview
        elif isinstance(data, list):
            if len(data) <= max_items:
                return [self._preview_dict(item, max_items) for item in data]
            else:
                preview = [self._preview_dict(item, max_items) for item in data[:max_items]]
                preview.append({"__truncated__": f"...{len(data) - max_items} more items"})
                return preview
        elif isinstance(data, str) and len(data) > 200:
            return data[:200] + "..."
        else:
            return data

    def _mcp_text_to_json(self, text: str) -> tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        MCP 工具 content.text 可能是 JSON，也可能是高德错误文案（如 ENGINE_RESPONSE_DATA_ERROR）。
        返回 (data, error_message)，成功时 error 为 None。
        """
        text = (text or "").strip()
        if not text:
            return None, "MCP 返回为空"
        if text.startswith("{") or text.startswith("["):
            try:
                return json.loads(text), None
            except json.JSONDecodeError as e:
                return None, f"JSON 解析失败: {e}"
        return None, text

    def _geocode_address_candidates(
        self, address: str, city: Optional[str]
    ) -> List[str]:
        """地铁站短名容易触发高德引擎错误，自动补充更完整的查询名"""
        candidates = [address]
        if address.endswith("站") and "地铁" not in address:
            candidates.append(f"{address}地铁站")
            if city:
                candidates.append(f"{city}{address}地铁站")
                candidates.append(f"{city}{address}")
        seen: set[str] = set()
        ordered: List[str] = []
        for c in candidates:
            if c and c not in seen:
                seen.add(c)
                ordered.append(c)
        return ordered
    
    def _allocate_mcp_trace_filename(self) -> str:
        """分配下一个 MCP 留档文件名：MCP01.json、MCP02.json …"""
        pattern = re.compile(r"^MCP(\d+)\.json$", re.IGNORECASE)
        max_n = 0
        for path in self.storage_dir.glob("MCP*.json"):
            match = pattern.match(path.name)
            if match:
                max_n = max(max_n, int(match.group(1)))
        return f"MCP{max_n + 1:02d}.json"

    def _save_mcp_trace(
        self,
        trace_stem: str,
        trace_data: Dict[str, Any],
        suffix: str = "geo",
    ) -> Optional[str]:
        """将 MCP Client ↔ 远端 Server 的完整收发链路保存到 Storage（MCP01.json 系列）"""
        try:
            trace_name = self._allocate_mcp_trace_filename()
            trace_file = self.storage_dir / trace_name
            trace_data.setdefault("trace_stem", trace_stem)
            trace_data.setdefault("trace_suffix", suffix)
            trace_data["mcp_trace_file"] = trace_name
            with open(trace_file, "w", encoding="utf-8") as f:
                json.dump(trace_data, f, ensure_ascii=False, indent=2)
            log_info(f"MCP 留档已写入：{trace_name}")
            return str(trace_file)
        except Exception as e:
            log_warn(f"保存 MCP 留档失败: {e}")
            return None

    async def geocode(
        self,
        address: str,
        city: Optional[str] = None,
        trace_stem: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        地理编码：地址 → 经纬度
        
        Args:
            address: 地址
            city: 城市（可选，建议传入以避免重名）
        
        Returns:
            {
                "success": bool,
                "via_mcp": bool,
                "fallback_reason": str | None,
                "lng": float,
                "lat": float,
                "formatted_address": str,
                "level": str,
                "city": str,
                "candidates_count": int,
                "used_default_city": bool,
                "error": str | None
            }
        """
        request_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        file_stem = trace_stem or request_id

        log_step(
            "高德 MCP 地理编码",
            f"地址={address[:60]}{'…' if len(address) > 60 else ''}"
            + (f"，城市={city}" if city else ""),
        )

        # 使用默认城市
        if not city and self.default_city:
            city = self.default_city
        
        trace_data = {
            "request_id": request_id,
            "trace_stem": file_stem,
            "operation": "geocode",
            "mcp_url_host": self._get_url_host(self.mcp_url),
            "mcp_enabled": self.mcp_enabled,
            "started_at": datetime.now().isoformat(),
            "steps": [],
            "selected_tools": [],
            "normalized_result": {},
            "fallback_used": False,
            "fallback_reason": None,
            "finished_at": None
        }
        
        result = {
            "success": False,
            "via_mcp": False,
            "fallback_reason": None,
            "lng": None,
            "lat": None,
            "formatted_address": None,
            "level": None,
            "city": city,
            "candidates_count": 0,
            "used_default_city": bool(city and city == self.default_city),
            "error": None
        }
        
        # 本地 MCP Client → 远端 Streamable HTTP MCP Server
        if self.mcp_enabled and self.mcp_url:
            try:
                log_info(
                    f"建立 MCP 连接（地理编码）→ {self._get_url_host(self.mcp_url)}"
                )
                async with streamable_http_client(self.mcp_url) as streams:
                    # 规范写法：避免解包错误
                    read_stream, write_stream, *_ = streams
                    
                    async with ClientSession(read_stream, write_stream) as session:
                        # Step 1: Initialize
                        await session.initialize()
                        log_ok("MCP initialize 完成")
                        trace_data["steps"].append({
                            "name": "initialize",
                            "success": True,
                            "error": None
                        })
                        
                        # Step 2: List tools（必须调用，不能跳过）
                        tools_result = await session.list_tools()
                        log_info(
                            f"MCP list_tools：共 {len(tools_result.tools)} 个工具"
                        )
                        available_tools = [tool.name for tool in tools_result.tools]
                        trace_data["steps"].append({
                            "name": "list_tools",
                            "success": True,
                            "tools": available_tools,
                            "raw_preview": self._preview_dict(
                                {"tools_count": len(available_tools)}
                            )
                        })
                        
                        # Step 3: 检查工具是否可用
                        if "maps_geo" not in available_tools:
                            raise ValueError("maps_geo tool not available")
                        
                        trace_data["selected_tools"].append("maps_geo")

                        # Step 4: Call tool（短站名可能失败，自动用「xx地铁站」重试）
                        geo_city = city or self.default_city
                        last_mcp_err: Optional[str] = None
                        parsed_ok = False

                        for try_addr in self._geocode_address_candidates(
                            address, geo_city
                        ):
                            call_args: Dict[str, Any] = {"address": try_addr}
                            if geo_city:
                                call_args["city"] = geo_city

                            log_info(f"MCP call_tool maps_geo 参数={call_args}")
                            geo_result = await session.call_tool(
                                "maps_geo",
                                arguments=call_args,
                            )

                            raw_text = ""
                            if (
                                hasattr(geo_result, "content")
                                and len(geo_result.content) > 0
                            ):
                                item = geo_result.content[0]
                                if hasattr(item, "text"):
                                    raw_text = item.text or ""

                            raw_content, mcp_err = self._mcp_text_to_json(raw_text)
                            if mcp_err:
                                last_mcp_err = mcp_err
                                log_warn(
                                    f"maps_geo「{try_addr}」非坐标结果: {mcp_err[:120]}"
                                )
                                trace_data["steps"].append({
                                    "name": "call_tool_attempt",
                                    "tool": "maps_geo",
                                    "arguments_preview": self._preview_dict(call_args),
                                    "success": False,
                                    "raw_preview": raw_text[:200],
                                    "error": mcp_err,
                                })
                                continue

                            parsed = self._parse_geocode_result(
                                raw_content, geo_city
                            )
                            trace_data["steps"].append({
                                "name": "call_tool",
                                "tool": "maps_geo",
                                "arguments_preview": self._preview_dict(call_args),
                                "success": parsed["success"],
                                "raw_preview": self._preview_dict(raw_content or {}),
                                "retried_from": (
                                    address if try_addr != address else None
                                ),
                            })

                            if parsed["success"]:
                                # 地铁站查询若落到省/市级，多为歧义结果，继续尝试下一候选
                                if address.endswith("站") and parsed.get("level") in (
                                    "省",
                                    "市",
                                ):
                                    last_mcp_err = (
                                        f"「{try_addr}」歧义过大(level="
                                        f"{parsed.get('level')})"
                                    )
                                    log_warn(last_mcp_err)
                                    continue
                                parsed_ok = True
                                result.update({
                                    "success": True,
                                    "via_mcp": True,
                                    "lng": parsed["lng"],
                                    "lat": parsed["lat"],
                                    "formatted_address": parsed["formatted_address"],
                                    "level": parsed["level"],
                                    "city": parsed.get("city", geo_city),
                                    "candidates_count": parsed["candidates_count"],
                                    "used_default_city": result["used_default_city"],
                                })
                                trace_data["normalized_result"] = result
                                if try_addr != address:
                                    log_warn(
                                        f"「{address}」已用「{try_addr}」重试编码成功"
                                    )
                                log_ok(
                                    f"地理编码成功：{result['formatted_address']} "
                                    f"({result['lng']},{result['lat']}) via_mcp=True"
                                )
                                break
                            last_mcp_err = parsed.get("error", "解析失败")

                        if not parsed_ok:
                            raise ValueError(
                                last_mcp_err or "maps_geo 全部候选地址均失败"
                            )
                        
            except Exception as e:
                log_error(f"MCP 地理编码失败: {e}")
                trace_data["steps"].append({
                    "name": "mcp_error",
                    "success": False,
                    "error": str(e)
                })
                
                # REST 回退
                if self.http_fallback and self.web_service_key:
                    log_warn("启用 REST 地理编码回退")
                    fallback_result = await self._geocode_rest_fallback(
                        address, city, request_id
                    )
                    result.update(fallback_result)
                    result["via_mcp"] = False
                    result["fallback_reason"] = f"MCP error: {str(e)}"
                    trace_data["fallback_used"] = True
                    trace_data["fallback_reason"] = result["fallback_reason"]
                    trace_data["normalized_result"] = result
                else:
                    result["error"] = f"MCP failed and no fallback: {str(e)}"
        
        # 仅 REST 路径
        elif self.web_service_key:
            fallback_result = await self._geocode_rest_fallback(
                address, city, request_id
            )
            result.update(fallback_result)
            result["via_mcp"] = False
            result["fallback_reason"] = "MCP not enabled"
            trace_data["fallback_used"] = True
            trace_data["fallback_reason"] = result["fallback_reason"]
            trace_data["normalized_result"] = result
        else:
            result["error"] = "No MCP URL or Web Service Key configured"
        
        trace_data["finished_at"] = datetime.now().isoformat()
        trace_path = self._save_mcp_trace(file_stem, trace_data, suffix="geo")
        result["mcp_trace_path"] = trace_path
        
        return result
    
    def _parse_geocode_result(
        self, 
        raw_content: Optional[Dict], 
        default_city: Optional[str]
    ) -> Dict[str, Any]:
        """
        解析地理编码结果（兼容 MCP 和 REST 两种形态）
        
        MCP 形态：顶层 results[]，元素里包含 location
        REST 形态：status + geocodes[]，元素里包含 location
        """
        if not raw_content:
            return {"success": False, "error": "Empty response"}
        
        candidates = []
        
        # 尝试 MCP 形态
        if "results" in raw_content:
            candidates = raw_content.get("results", [])
        # 尝试 REST 形态
        elif "geocodes" in raw_content:
            candidates = raw_content.get("geocodes", [])
        # 其他未知形态
        else:
            return {
                "success": False,
                "error": f"Unknown response format, top keys: {list(raw_content.keys())}"
            }
        
        if not candidates:
            return {"success": False, "error": "No geocode results"}
        
        # 多候选处理：优先匹配默认城市
        selected = None
        if default_city and len(candidates) > 1:
            for candidate in candidates:
                if default_city in candidate.get("formatted_address", ""):
                    selected = candidate
                    break
        
        # 兜底：使用首条
        if not selected:
            selected = candidates[0]
            if len(candidates) > 1:
                log_warn(
                    f"多候选兜底: 共 {len(candidates)} 条，"
                    f"默认城市={default_city}，使用首条"
                )
        
        # 解析 location
        location = selected.get("location", "")
        if isinstance(location, str):
            lng, lat = location.split(",")
            lng, lat = float(lng), float(lat)
        else:
            return {"success": False, "error": "Invalid location format"}
        
        return {
            "success": True,
            "lng": lng,
            "lat": lat,
            "formatted_address": selected.get("formatted_address", ""),
            "level": selected.get("level", ""),
            "city": selected.get("city", ""),
            "candidates_count": len(candidates)
        }
    
    async def _geocode_rest_fallback(
        self, 
        address: str, 
        city: Optional[str],
        request_id: str
    ) -> Dict[str, Any]:
        """REST API 回退"""
        try:
            url = "https://restapi.amap.com/v3/geocode/geo"
            params = {
                "key": self.web_service_key,
                "address": address
            }
            if city:
                params["city"] = city
            
            async with httpx.AsyncClient() as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
            
            parsed = self._parse_geocode_result(data, city)
            
            if parsed["success"]:
                return {
                    "success": True,
                    "lng": parsed["lng"],
                    "lat": parsed["lat"],
                    "formatted_address": parsed["formatted_address"],
                    "level": parsed["level"],
                    "city": parsed.get("city", city),
                    "candidates_count": parsed["candidates_count"]
                }
            else:
                return {
                    "success": False,
                    "error": f"REST fallback parse error: {parsed['error']}"
                }
        
        except Exception as e:
            return {
                "success": False,
                "error": f"REST fallback failed: {str(e)}"
            }
    
    async def _distance_rest_fallback(
        self,
        origin_lng: float,
        origin_lat: float,
        dest_lng: float,
        dest_lat: float,
        distance_type: int,
        request_id: str
    ) -> Dict[str, Any]:
        """REST API 距离计算回退"""
        try:
            url = "https://restapi.amap.com/v3/distance"
            params = {
                "key": self.web_service_key,
                "origins": f"{origin_lng},{origin_lat}",
                "destination": f"{dest_lng},{dest_lat}",
                "type": distance_type
            }
            
            async with httpx.AsyncClient() as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
            
            if data.get("status") == "1" and "results" in data:
                results = data["results"]
                if results and len(results) > 0:
                    first_result = results[0]
                    if "error" in first_result or "errcode" in first_result:
                        return {
                            "success": False,
                            "error": f"REST fallback distance error: {first_result.get('error')}"
                        }
                    
                    distance = float(first_result.get("distance", 0))
                    duration = first_result.get("duration")
                    
                    return {
                        "success": True,
                        "distance": distance,
                        "distance_text": self._format_distance(distance),
                        "duration": float(duration) if duration else None,
                        "duration_text": self._format_duration(float(duration)) if duration else None
                    }
                else:
                    return {
                        "success": False,
                        "error": "REST fallback distance empty results"
                    }
            else:
                return {
                    "success": False,
                    "error": f"REST fallback distance error status: {data.get('info', 'Unknown')}"
                }
        except Exception as e:
            return {
                "success": False,
                "error": f"REST fallback distance failed: {str(e)}"
            }

    async def calculate_distance(
        self, 
        origin_lng: float, 
        origin_lat: float,
        dest_lng: float,
        dest_lat: float,
        distance_type: Optional[int] = None,
        trace_stem: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        计算距离
        
        Args:
            origin_lng: 起点经度
            origin_lat: 起点纬度
            dest_lng: 终点经度
            dest_lat: 终点纬度
            distance_type: 距离类型 (0=直线, 1=驾车, 3=步行)
        
        Returns:
            {
                "success": bool,
                "via_mcp": bool,
                "distance": float,  # 米
                "distance_text": str,
                "duration": float | None,  # 秒（仅驾车/步行）
                "duration_text": str | None,
                "error": str | None
            }
        """
        request_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        file_stem = trace_stem or request_id

        if distance_type is None:
            distance_type = self.distance_type

        log_step(
            "高德 MCP 距离计算",
            f"类型={distance_type}，起点=({origin_lng},{origin_lat})，"
            f"终点=({dest_lng},{dest_lat})",
        )
        
        trace_data = {
            "request_id": request_id,
            "trace_stem": file_stem,
            "operation": "distance",
            "mcp_url_host": self._get_url_host(self.mcp_url),
            "mcp_enabled": self.mcp_enabled,
            "started_at": datetime.now().isoformat(),
            "steps": [],
            "selected_tools": [],
            "normalized_result": {},
            "fallback_used": False,
            "fallback_reason": None,
            "finished_at": None
        }
        
        result = {
            "success": False,
            "via_mcp": False,
            "distance": None,
            "distance_text": None,
            "duration": None,
            "duration_text": None,
            "error": None
        }
        
        origin = f"{origin_lng},{origin_lat}"
        destination = f"{dest_lng},{dest_lat}"
        
        # 尝试 MCP 路径
        if self.mcp_enabled and self.mcp_url:
            try:
                log_info(
                    f"建立 MCP 连接（距离）→ {self._get_url_host(self.mcp_url)}"
                )
                async with streamable_http_client(self.mcp_url) as streams:
                    read_stream, write_stream, *_ = streams
                    
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        log_ok("MCP initialize 完成（距离）")
                        trace_data["steps"].append({
                            "name": "initialize",
                            "success": True,
                            "error": None
                        })
                        
                        tools_result = await session.list_tools()
                        log_info(
                            f"MCP list_tools：共 {len(tools_result.tools)} 个工具"
                        )
                        available_tools = [tool.name for tool in tools_result.tools]
                        trace_data["steps"].append({
                            "name": "list_tools",
                            "success": True,
                            "tools": available_tools,
                            "raw_preview": self._preview_dict(
                                {"tools_count": len(available_tools)}
                            )
                        })
                        
                        if "maps_distance" not in available_tools:
                            raise ValueError("maps_distance tool not available")
                        
                        trace_data["selected_tools"].append("maps_distance")
                        
                        call_args = {
                            "origins": origin,
                            "destination": destination,
                            "type": str(distance_type),
                        }
                        
                        log_info(f"MCP call_tool maps_distance 参数={call_args}")
                        distance_result = await session.call_tool(
                            "maps_distance",
                            arguments=call_args
                        )
                        log_ok("MCP maps_distance 调用成功")
                        
                        raw_content = None
                        if hasattr(distance_result, 'content') and len(distance_result.content) > 0:
                            content_item = distance_result.content[0]
                            if hasattr(content_item, 'text'):
                                raw_text = content_item.text.strip()
                                raw_content, mcp_err = self._mcp_text_to_json(raw_text)
                                if mcp_err:
                                    raise ValueError(
                                        f"maps_distance: {mcp_err[:200]}"
                                    )
                        
                        trace_data["steps"].append({
                            "name": "call_tool",
                            "tool": "maps_distance",
                            "arguments_preview": self._preview_dict(call_args),
                            "success": True,
                            "raw_preview": self._preview_dict(raw_content or {})
                        })
                        
                        # 解析结果
                        if raw_content and "results" in raw_content:
                            results = raw_content["results"]
                            if results and len(results) > 0:
                                first_result = results[0]
                                distance = float(first_result.get("distance", 0))
                                raw_duration = first_result.get("duration")
                                duration_sec = None
                                if raw_duration not in (None, "", "0"):
                                    duration_sec = float(raw_duration)
                                
                                result.update({
                                    "success": True,
                                    "via_mcp": True,
                                    "distance": distance,
                                    "distance_text": self._format_distance(distance),
                                    "duration": duration_sec,
                                    "duration_text": (
                                        self._format_duration(duration_sec)
                                        if duration_sec
                                        else None
                                    ),
                                })
                                trace_data["normalized_result"] = result
                                log_ok(
                                    f"距离计算成功：{result['distance_text']}"
                                    + (
                                        f"，耗时 {result['duration_text']}"
                                        if result.get("duration_text")
                                        else ""
                                    )
                                )
                            else:
                                raise ValueError("Empty results in response")
                        else:
                            raise ValueError(f"Invalid response format: {list((raw_content or {}).keys())}")
                
            except Exception as e:
                log_error(f"MCP 距离计算失败: {e}")
                trace_data["steps"].append({
                    "name": "mcp_error",
                    "success": False,
                    "error": str(e)
                })
                
                # REST 回退
                if self.http_fallback and self.web_service_key:
                    log_warn("启用 REST 距离计算回退")
                    fallback_result = await self._distance_rest_fallback(
                        origin_lng, origin_lat, dest_lng, dest_lat, distance_type, request_id
                    )
                    result.update(fallback_result)
                    result["via_mcp"] = False
                    result["fallback_reason"] = f"MCP error: {str(e)}"
                    trace_data["fallback_used"] = True
                    trace_data["fallback_reason"] = result["fallback_reason"]
                    trace_data["normalized_result"] = result
                else:
                    result["error"] = f"MCP failed and no fallback: {str(e)}"
                    result["via_mcp"] = False
        
        # 仅 REST 路径
        elif self.web_service_key:
            fallback_result = await self._distance_rest_fallback(
                origin_lng, origin_lat, dest_lng, dest_lat, distance_type, request_id
            )
            result.update(fallback_result)
            result["via_mcp"] = False
            result["fallback_reason"] = "MCP not enabled"
            trace_data["fallback_used"] = True
            trace_data["fallback_reason"] = result["fallback_reason"]
            trace_data["normalized_result"] = result
        else:
            result["error"] = "No MCP URL or Web Service Key configured"
            result["via_mcp"] = False
        
        trace_data["finished_at"] = datetime.now().isoformat()
        trace_path = self._save_mcp_trace(file_stem, trace_data, suffix="distance")
        result["mcp_trace_path"] = trace_path
        
        return result

    async def regeocode(
        self,
        lng: float,
        lat: float,
        trace_stem: Optional[str] = None,
    ) -> Dict[str, Any]:
        """逆地理编码：经纬度 → 地址（maps_regeocode）"""
        request_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        file_stem = trace_stem or request_id
        location = f"{lng},{lat}"

        log_step("高德 MCP 逆地理编码", f"location={location}")

        trace_data = {
            "request_id": request_id,
            "trace_stem": file_stem,
            "operation": "regeocode",
            "mcp_url_host": self._get_url_host(self.mcp_url),
            "mcp_enabled": self.mcp_enabled,
            "started_at": datetime.now().isoformat(),
            "steps": [],
            "selected_tools": [],
            "normalized_result": {},
            "fallback_used": False,
            "fallback_reason": None,
            "finished_at": None,
        }

        result: Dict[str, Any] = {
            "success": False,
            "via_mcp": False,
            "lng": lng,
            "lat": lat,
            "formatted_address": None,
            "province": None,
            "city": None,
            "district": None,
            "error": None,
        }

        if self.mcp_enabled and self.mcp_url:
            try:
                log_info(
                    f"建立 MCP 连接（逆地理）→ {self._get_url_host(self.mcp_url)}"
                )
                async with streamable_http_client(self.mcp_url) as streams:
                    read_stream, write_stream, *_ = streams
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        trace_data["steps"].append(
                            {"name": "initialize", "success": True, "error": None}
                        )
                        tools_result = await session.list_tools()
                        available_tools = [t.name for t in tools_result.tools]
                        trace_data["steps"].append({
                            "name": "list_tools",
                            "success": True,
                            "tools": available_tools,
                            "raw_preview": {"tools_count": len(available_tools)},
                        })
                        if "maps_regeocode" not in available_tools:
                            raise ValueError("maps_regeocode tool not available")
                        trace_data["selected_tools"].append("maps_regeocode")
                        call_args = {"location": location}
                        regeo_result = await session.call_tool(
                            "maps_regeocode", arguments=call_args
                        )
                        raw_text = ""
                        if (
                            hasattr(regeo_result, "content")
                            and len(regeo_result.content) > 0
                        ):
                            item = regeo_result.content[0]
                            if hasattr(item, "text"):
                                raw_text = item.text or ""
                        raw_content, mcp_err = self._mcp_text_to_json(raw_text)
                        if mcp_err:
                            raise ValueError(f"maps_regeocode: {mcp_err}")
                        trace_data["steps"].append({
                            "name": "call_tool",
                            "tool": "maps_regeocode",
                            "arguments_preview": call_args,
                            "success": True,
                            "raw_preview": self._preview_dict(raw_content or {}),
                        })
                        parsed = self._parse_regeocode_result(raw_content)
                        if parsed["success"]:
                            result.update({
                                "success": True,
                                "via_mcp": True,
                                "formatted_address": parsed["formatted_address"],
                                "province": parsed.get("province"),
                                "city": parsed.get("city"),
                                "district": parsed.get("district"),
                            })
                            trace_data["normalized_result"] = result
                            log_ok(
                                f"逆地理编码成功：{result['formatted_address']}"
                            )
                        else:
                            raise ValueError(parsed.get("error", "解析失败"))
            except Exception as e:
                log_error(f"MCP 逆地理编码失败: {e}")
                trace_data["steps"].append({
                    "name": "mcp_error",
                    "success": False,
                    "error": str(e),
                })
                result["error"] = str(e)
        else:
            result["error"] = "MCP 未启用或未配置 URL"

        trace_data["finished_at"] = datetime.now().isoformat()
        result["mcp_trace_path"] = self._save_mcp_trace(
            file_stem, trace_data, suffix="regeo"
        )
        return result

    def _parse_regeocode_result(
        self, raw_content: Optional[Dict]
    ) -> Dict[str, Any]:
        if not raw_content:
            return {"success": False, "error": "Empty response"}

        # MCP 扁平形态：顶层 province / city / district
        if any(k in raw_content for k in ("province", "city", "district")):
            province = raw_content.get("province") or ""
            city = raw_content.get("city") or ""
            district = raw_content.get("district") or ""
            formatted = "".join(x for x in (province, city, district) if x)
            return {
                "success": bool(formatted),
                "formatted_address": formatted or city,
                "province": province or None,
                "city": city or None,
                "district": district or None,
            }

        # MCP results[] 或 REST regeocode
        item = None
        if "results" in raw_content and raw_content["results"]:
            item = raw_content["results"][0]
        elif "regeocode" in raw_content:
            item = raw_content["regeocode"]
        else:
            return {
                "success": False,
                "error": f"Unknown format, keys: {list(raw_content.keys())}",
            }

        addr = item.get("formatted_address") or item.get("address", "")
        comp = item.get("addressComponent") or item.get("address_component") or {}
        if not addr and comp:
            addr = "".join(
                x for x in (
                    comp.get("province"),
                    comp.get("city"),
                    comp.get("district"),
                )
                if x
            )
        return {
            "success": bool(addr),
            "formatted_address": addr,
            "province": comp.get("province"),
            "city": comp.get("city"),
            "district": comp.get("district"),
        }

    async def suggest_meeting_point(
        self,
        location_a: str,
        location_b: str,
        city_a: Optional[str] = None,
        city_b: Optional[str] = None,
        trace_stem: Optional[str] = None,
    ) -> Dict[str, Any]:
        """两地见面推荐：双点编码 → 地理中点逆地理 → 距离"""
        stem = trace_stem or datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        out: Dict[str, Any] = {
            "success": False,
            "intent": "meeting_point",
            "party_a": None,
            "party_b": None,
            "midpoint": None,
            "distance": None,
            "error": None,
            "mcp_trace_paths": [],
        }

        geo_a = await self.geocode(location_a, city=city_a, trace_stem=f"{stem}_a")
        if geo_a.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(geo_a["mcp_trace_path"])
        if not geo_a["success"]:
            out["error"] = f"地点A编码失败: {geo_a.get('error')}"
            return out

        geo_b = await self.geocode(location_b, city=city_b, trace_stem=f"{stem}_b")
        if geo_b.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(geo_b["mcp_trace_path"])
        if not geo_b["success"]:
            out["error"] = f"地点B编码失败: {geo_b.get('error')}"
            return out

        mid_lng = (geo_a["lng"] + geo_b["lng"]) / 2
        mid_lat = (geo_a["lat"] + geo_b["lat"]) / 2
        regeo = await self.regeocode(mid_lng, mid_lat, trace_stem=f"{stem}_mid")
        if regeo.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(regeo["mcp_trace_path"])

        dist = await self.calculate_distance(
            geo_a["lng"],
            geo_a["lat"],
            geo_b["lng"],
            geo_b["lat"],
            trace_stem=f"{stem}_meet_dist",
        )
        if dist.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(dist["mcp_trace_path"])

        out.update({
            "success": True,
            "party_a": {
                "query": location_a,
                "city": city_a,
                "lng": geo_a["lng"],
                "lat": geo_a["lat"],
                "formatted_address": geo_a.get("formatted_address") or location_a,
            },
            "party_b": {
                "query": location_b,
                "city": city_b,
                "lng": geo_b["lng"],
                "lat": geo_b["lat"],
                "formatted_address": geo_b.get("formatted_address") or location_b,
            },
            "midpoint": {
                "lng": mid_lng,
                "lat": mid_lat,
                "formatted_address": (
                    regeo.get("formatted_address")
                    if regeo.get("success")
                    else f"经纬度中点({mid_lng:.4f},{mid_lat:.4f})"
                ),
                "city": regeo.get("city"),
                "district": regeo.get("district"),
                "regeocode_ok": regeo.get("success", False),
            },
            "distance": {
                "text": dist.get("distance_text") if dist.get("success") else None,
                "meters": dist.get("distance"),
                "via_mcp": dist.get("via_mcp"),
            },
        })
        if not regeo.get("success"):
            log_warn(f"中点逆地理未成功，使用坐标中点: {regeo.get('error')}")
        log_ok(
            f"见面推荐：{location_a} - {location_b}，"
            f"建议区域约 {out['midpoint']['formatted_address']}"
        )
        return out

    async def route_from_addresses(
        self,
        origin_address: str,
        destination_address: str,
        origin_city: Optional[str] = None,
        destination_city: Optional[str] = None,
        distance_type: Optional[int] = None,
        trace_stem: Optional[str] = None,
    ) -> Dict[str, Any]:
        """起终点地址 → 双点地理编码 → 距离（完整 MCP 链路留档）"""
        stem = trace_stem or datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        out: Dict[str, Any] = {
            "success": False,
            "origin": None,
            "destination": None,
            "distance": None,
            "error": None,
            "mcp_trace_paths": [],
        }

        origin_geo = await self.geocode(
            origin_address, city=origin_city, trace_stem=f"{stem}_origin"
        )
        if origin_geo.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(origin_geo["mcp_trace_path"])
        if not origin_geo["success"]:
            out["error"] = f"起点编码失败: {origin_geo.get('error')}"
            return out

        dest_geo = await self.geocode(
            destination_address,
            city=destination_city,
            trace_stem=f"{stem}_dest",
        )
        if dest_geo.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(dest_geo["mcp_trace_path"])
        if not dest_geo["success"]:
            out["error"] = f"终点编码失败: {dest_geo.get('error')}"
            return out

        dist = await self.calculate_distance(
            origin_geo["lng"],
            origin_geo["lat"],
            dest_geo["lng"],
            dest_geo["lat"],
            distance_type=distance_type,
            trace_stem=f"{stem}_route",
        )
        if dist.get("mcp_trace_path"):
            out["mcp_trace_paths"].append(dist["mcp_trace_path"])

        if not dist["success"]:
            out["error"] = f"距离计算失败: {dist.get('error')}"
            return out

        out.update(
            {
                "success": True,
                "origin": {
                    "query_address": origin_address,
                    "formatted_address": origin_geo["formatted_address"],
                    "lng": origin_geo["lng"],
                    "lat": origin_geo["lat"],
                    "via_mcp": origin_geo["via_mcp"],
                },
                "destination": {
                    "query_address": destination_address,
                    "formatted_address": dest_geo["formatted_address"],
                    "lng": dest_geo["lng"],
                    "lat": dest_geo["lat"],
                    "via_mcp": dest_geo["via_mcp"],
                },
                "distance": {
                    "meters": dist["distance"],
                    "text": dist["distance_text"],
                    "duration_seconds": dist["duration"],
                    "duration_text": dist["duration_text"],
                    "via_mcp": dist["via_mcp"],
                },
            }
        )
        return out
    
    def _format_distance(self, meters: float) -> str:
        """格式化距离"""
        if meters < 1000:
            return f"{meters:.0f}米"
        else:
            return f"{meters / 1000:.2f}公里"
    
    def _format_duration(self, seconds: float) -> str:
        """格式化时长"""
        if seconds < 60:
            return f"{seconds:.0f}秒"
        elif seconds < 3600:
            return f"{seconds / 60:.0f}分钟"
        else:
            hours = int(seconds / 3600)
            minutes = int((seconds % 3600) / 60)
            return f"{hours}小时{minutes}分钟"


# 全局实例
_amap_service: Optional[AmapMCPService] = None


def reset_amap_service() -> None:
    """配置注入 os.environ 后重置单例，避免读到空 Key"""
    global _amap_service
    _amap_service = None


def get_amap_service() -> AmapMCPService:
    """获取高德 MCP 服务实例（单例）"""
    global _amap_service
    if _amap_service is None:
        _amap_service = AmapMCPService()
    return _amap_service
