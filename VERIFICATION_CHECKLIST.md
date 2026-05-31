# 高德 MCP 服务验收对照清单

本文档详细说明实现如何符合 `amap-mcp-service` skill 的所有规范要求。

## ✅ 验收清单（来自 skill）

### 1. 后端环境能正常 import mcp

**要求：** 后端环境能正常 import `mcp`

**实现位置：**
- `requirements.txt` 第 7 行：`mcp>=1.14.0`
- `amap_mcp_service.py` 第 8 行：`from mcp import ClientSession`
- `amap_mcp_service.py` 第 9 行：`from mcp.client.streamable_http import streamable_http_client`

**验证方法：**
```bash
pip install -r requirements.txt
python test_amap_mcp.py
```

---

### 2. MCP URL 解析正确，Key 不会明文出现在日志和留档里

**要求：** 
- MCP URL 解析正确
- Key 不会明文出现在日志和留档里
- 只记录脱敏值或 URL host

**实现位置：**
- `amap_mcp_service.py` 第 30-38 行：环境变量读取和 URL 拼接逻辑
- `amap_mcp_service.py` 第 44-52 行：`_get_url_host()` 方法实现 URL 脱敏
- `amap_mcp_service.py` 第 153 行：留档时使用 `self._get_url_host(self.mcp_url)`

**脱敏逻辑：**
```python
def _get_url_host(self, url: str) -> str:
    """获取 URL 的 host 部分（脱敏）"""
    if not url:
        return ""
    try:
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    except:
        return "invalid_url"
```

**留档示例：**
```json
{
  "mcp_url_host": "https://mcp.amap.com/mcp",  // 不包含 key 参数
  ...
}
```

---

### 3. initialize() + list_tools() 冒烟通过

**要求：**
- 必须调用 `initialize()`
- 必须调用 `list_tools()`
- 不能跳过，直接假设工具存在

**实现位置：**
- `amap_mcp_service.py` 第 184-192 行：`geocode()` 方法中的 MCP 调用流程
- `amap_mcp_service.py` 第 387-395 行：`calculate_distance()` 方法中的 MCP 调用流程

**规范流程：**
```python
async with streamable_http_client(self.mcp_url) as streams:
    # 规范写法：避免解包错误
    read_stream, write_stream, *_ = streams
    
    async with ClientSession(read_stream, write_stream) as session:
        # Step 1: Initialize
        await session.initialize()
        trace_data["steps"].append({"name": "initialize", ...})
        
        # Step 2: List tools（必须调用）
        tools_result = await session.list_tools()
        available_tools = [tool.name for tool in tools_result.tools]
        trace_data["steps"].append({"name": "list_tools", ...})
        
        # Step 3: 检查工具是否可用
        if "maps_geo" not in available_tools:
            raise ValueError("maps_geo tool not available")
```

**关键点：**
- ✅ 使用 `read_stream, write_stream, *_ = streams` 避免解包错误
- ✅ 先 `initialize()` 再 `list_tools()`
- ✅ 检查工具是否在列表中，不直接调用

---

### 4. 留档中能看到从 list_tools() 到每次 call_tool() 的完整链路

**要求：**
- 从第一次 `list_tools()` 就开始记录
- 每次 `call_tool()` 都要记录工具名、参数摘要、成功状态、返回摘要
- 返回摘要要足够排查问题，但不能泄露完整 Key

**实现位置：**
- `amap_mcp_service.py` 第 73-81 行：`_save_debug_trace()` 方法
- `amap_mcp_service.py` 第 147-159 行：初始化 trace_data 结构
- `amap_mcp_service.py` 第 184-252 行：记录每个步骤

**trace_data 结构：**
```json
{
  "request_id": "20260531_143022_123456",
  "mcp_url_host": "https://mcp.amap.com/mcp",  // 脱敏
  "mcp_enabled": true,
  "started_at": "2026-05-31T14:30:22.123456",
  "steps": [
    {
      "name": "initialize",
      "success": true,
      "error": null
    },
    {
      "name": "list_tools",
      "success": true,
      "tools": ["maps_geo", "maps_distance"],  // 完整工具列表
      "raw_preview": {"tools_count": 9}
    },
    {
      "name": "call_tool",
      "tool": "maps_geo",
      "arguments_preview": {"address": "...", "city": "..."},  // 参数摘要
      "success": true,
      "raw_preview": {"results": [...]}  // 返回摘要
    }
  ],
  "selected_tools": ["maps_geo"],
  "normalized_result": {...},
  "fallback_used": false,
  "fallback_reason": null,
  "finished_at": "2026-05-31T14:30:23.456789"
}
```

**留档位置：**
- `debug/` 目录
- 文件名：`{request_id}_mcp_trace.json`

---

### 5. maps_geo 能处理真实返回体，并能归一化经纬度

**要求：**
- 兼容 MCP 和 REST 两种返回体形态
- 不要假设返回体一定等于 REST API
- 归一化为统一的业务结构

**实现位置：**
- `amap_mcp_service.py` 第 275-343 行：`_parse_geocode_result()` 方法

**支持的返回体形态：**

**MCP 形态：**
```json
{
  "results": [
    {
      "location": "116.397128,39.916527",
      "formatted_address": "...",
      "level": "...",
      "city": "..."
    }
  ]
}
```

**REST 形态：**
```json
{
  "status": "1",
  "geocodes": [
    {
      "location": "116.397128,39.916527",
      "formatted_address": "...",
      "level": "...",
      "city": "..."
    }
  ]
}
```

**解析逻辑：**
```python
def _parse_geocode_result(self, raw_content, default_city):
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
```

**归一化结构：**
```python
{
    "success": True,
    "lng": 116.397128,
    "lat": 39.916527,
    "formatted_address": "...",
    "level": "...",
    "city": "...",
    "candidates_count": 1
}
```

---

### 6. 城市、多候选、缺 Key、MCP 失败、REST 回退路径都被测试过

**要求：**
- 处理城市参数和默认城市
- 处理多个候选结果
- 处理缺少 Key 的情况
- 处理 MCP 失败
- 支持 REST 回退

**实现位置：**

#### 6.1 城市与多候选处理
`amap_mcp_service.py` 第 306-323 行：

```python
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
        print(f"⚠️ 多候选兜底: 共 {len(candidates)} 个结果，"
              f"默认城市={default_city}，使用首条")
```

#### 6.2 缺 Key 处理
`amap_mcp_service.py` 第 265-267 行：

```python
# 仅 REST 路径
elif self.web_service_key:
    fallback_result = await self._geocode_rest_fallback(...)
else:
    result["error"] = "No MCP URL or Web Service Key configured"
```

#### 6.3 MCP 失败与 REST 回退
`amap_mcp_service.py` 第 244-261 行：

```python
except Exception as e:
    trace_data["steps"].append({
        "name": "mcp_error",
        "success": False,
        "error": str(e)
    })
    
    # REST 回退
    if self.http_fallback and self.web_service_key:
        fallback_result = await self._geocode_rest_fallback(...)
        result.update(fallback_result)
        result["via_mcp"] = False
        result["fallback_reason"] = f"MCP error: {str(e)}"
        trace_data["fallback_used"] = True
        trace_data["fallback_reason"] = result["fallback_reason"]
```

#### 6.4 REST 回退实现
`amap_mcp_service.py` 第 345-385 行：`_geocode_rest_fallback()` 方法

---

### 7. 业务响应能区分本次结果来自 MCP 还是 REST 回退

**要求：**
- 不要静默回退
- 业务响应、日志或调试留档里至少有一处能看出结果来源

**实现位置：**

#### 7.1 服务层响应
`amap_mcp_service.py` 返回结构：

```python
result = {
    "success": True,
    "via_mcp": True,  # 明确标记是否使用 MCP
    "fallback_reason": None,  # 如果回退，说明原因
    "lng": 116.397128,
    "lat": 39.916527,
    ...
}
```

#### 7.2 API 响应
`main.py` 第 226-236 行：

```python
return JSONResponse(
    status_code=200,
    content={
        "success": True,
        "data": {...},
        "meta": {
            "via_mcp": result["via_mcp"],  # 明确标记
            "fallback_reason": result["fallback_reason"]  # 回退原因
        }
    }
)
```

#### 7.3 留档记录
`debug/{request_id}_mcp_trace.json`：

```json
{
  "fallback_used": true,
  "fallback_reason": "MCP error: ...",
  ...
}
```

---

## 🔒 常见错误规避

### ❌ 错误 1: 跳过 list_tools()

**规范要求：** 不要跳过 `list_tools()`，直接写死工具名

**本实现：** ✅ 每次都调用 `list_tools()` 并检查工具是否存在

```python
tools_result = await session.list_tools()
available_tools = [tool.name for tool in tools_result.tools]

if "maps_geo" not in available_tools:
    raise ValueError("maps_geo tool not available")
```

---

### ❌ 错误 2: 把 MCP 返回体当成 REST 返回体

**规范要求：** 不要认为 MCP 返回体等于 REST 返回体

**本实现：** ✅ 同时支持 `results[]` (MCP) 和 `geocodes[]` (REST) 两种形态

```python
if "results" in raw_content:
    candidates = raw_content.get("results", [])
elif "geocodes" in raw_content:
    candidates = raw_content.get("geocodes", [])
else:
    return {"success": False, "error": f"Unknown format: {list(raw_content.keys())}"}
```

---

### ❌ 错误 3: 地名不传城市

**规范要求：** 短词、重名地必须传 `city`

**本实现：** ✅ 支持默认城市，优先匹配城市候选

```python
# 使用默认城市
if not city and self.default_city:
    city = self.default_city

# 多候选处理：优先匹配默认城市
if default_city and len(candidates) > 1:
    for candidate in candidates:
        if default_city in candidate.get("formatted_address", ""):
            selected = candidate
            break
```

---

### ❌ 错误 4: 调用失败后没有记录原始响应

**规范要求：** 解析失败时，必须记录实际返回的顶层 key 和响应摘要

**本实现：** ✅ 记录完整的原始响应预览和错误信息

```python
trace_data["steps"].append({
    "name": "call_tool",
    "tool": "maps_geo",
    "arguments_preview": self._preview_dict(call_args),
    "success": True,
    "raw_preview": self._preview_dict(raw_content or {})  // 保留原始响应
})

# 解析失败时记录顶层 key
return {
    "success": False,
    "error": f"Unknown response format, top keys: {list(raw_content.keys())}"
}
```

---

### ❌ 错误 5: 日志里打印完整 Key

**规范要求：** 日志和留档中禁止写入完整 Key

**本实现：** ✅ 使用 `_get_url_host()` 脱敏，只记录 host

```python
trace_data = {
    "mcp_url_host": self._get_url_host(self.mcp_url),  // 脱敏
    ...
}
```

---

### ❌ 错误 6: streamable_http_client 解包错误

**规范要求：** 必须用 `read_stream, write_stream, *_ = streams`

**本实现：** ✅ 使用规范解包方式

```python
async with streamable_http_client(self.mcp_url) as streams:
    # 规范写法：避免解包错误
    read_stream, write_stream, *_ = streams
```

---

## 📋 环境变量规范

### 优先级

1. `AMAP_MCP_URL` - 完整 URL（优先级最高）
2. `AMAP_MAPS_API_KEY` - 用于拼接 MCP URL
3. `AMAP_WEB_SERVICE_KEY` - 用于 REST 回退或 MCP URL 拼接

### 必需配置

至少配置以下之一：
- `AMAP_MCP_URL` 或
- `AMAP_MAPS_API_KEY` 或
- `AMAP_WEB_SERVICE_KEY`

### 推荐配置

```env
AMAP_MCP_ENABLED=true
AMAP_MAPS_API_KEY=your_key
AMAP_WEB_SERVICE_KEY=your_key  # 建议配置，用于回退
AMAP_HTTP_GEOCODE_FALLBACK=true
AMAP_GEOCODE_DEFAULT_CITY=北京
```

---

## 🧪 测试方法

### 运行完整验收测试

```bash
python test_amap_mcp.py
```

### 测试项目

1. ✅ 导入 MCP 依赖
2. ✅ URL 解析和密钥脱敏
3. ✅ MCP 连接和工具列表
4. ✅ 调用链留档
5. ✅ 地理编码解析归一化
6. ✅ 多场景测试（城市、多候选、回退）
7. ✅ MCP/REST 区分标记

### 启动服务测试

```bash
# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env，填入 Key

# 启动服务
python main.py

# 访问 API 文档
# http://localhost:8000/docs
```

### API 测试

```bash
# 地理编码
curl -X POST http://localhost:8000/api/amap/geocode \
  -H "Content-Type: application/json" \
  -d '{"address": "天安门", "city": "北京"}'

# 距离计算
curl -X POST http://localhost:8000/api/amap/distance \
  -H "Content-Type: application/json" \
  -d '{
    "origin_address": "天安门",
    "destination_address": "鸟巢",
    "origin_city": "北京",
    "destination_city": "北京"
  }'
```

---

## 📁 文件清单

| 文件 | 说明 |
| --- | --- |
| `amap_mcp_service.py` | 高德 MCP 服务核心实现 |
| `main.py` | FastAPI 服务和 API 端点 |
| `.env` | 环境变量配置（需自行配置） |
| `.env.example` | 环境变量模板 |
| `requirements.txt` | Python 依赖 |
| `test_amap_mcp.py` | 验收测试脚本 |
| `AMAP_MCP_README.md` | 使用说明 |
| `VERIFICATION_CHECKLIST.md` | 本验收对照清单 |
| `debug/` | 调试留档目录（自动创建） |

---

## ✅ 总结

本实现严格遵循 `amap-mcp-service` skill 的所有规范要求：

1. ✅ 规范的 MCP 调用流程
2. ✅ 完整的调用链留档
3. ✅ 密钥脱敏处理
4. ✅ 兼容多种返回体格式
5. ✅ 城市和多候选处理
6. ✅ REST 回退支持
7. ✅ 明确的 MCP/REST 标记
8. ✅ 规避所有常见错误

**验收状态：** 🎉 完全符合 skill 规范
