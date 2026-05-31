# 高德 MCP 服务集成说明

本项目已按照 `amap-mcp-service` skill 规范完整集成高德 MCP 服务。

## 功能特性

✅ **完整的 MCP 调用链记录** - 从 `initialize()` → `list_tools()` → `call_tool()` 的完整流程记录  
✅ **规范的环境变量处理** - 支持 MCP URL、多个 Key 配置  
✅ **REST 回退支持** - MCP 失败时自动回退到高德 REST API  
✅ **城市与多候选处理** - 避免地名重名问题  
✅ **密钥脱敏** - 日志和留档中只记录 URL host，不泄露完整 Key  
✅ **调试留档** - 所有 MCP 调用链保存到 `debug/` 目录，方便排查问题

## 环境配置

### 1. 复制环境变量模板

```bash
cp .env.example .env
```

### 2. 配置高德 Key

在 `.env` 文件中配置：

```env
# 方式一：直接配置完整 MCP URL（推荐）
AMAP_MCP_URL=https://mcp.amap.com/mcp?key=YOUR_KEY

# 方式二：配置 MAPS_API_KEY，会自动拼接 MCP URL
AMAP_MAPS_API_KEY=your_maps_api_key_here

# 方式三：配置 Web Service Key，用于 REST 回退或 MCP URL 拼接
AMAP_WEB_SERVICE_KEY=your_web_service_key_here
```

**Key 获取方式：**

1. 访问 [高德开放平台控制台](https://console.amap.com/)
2. 创建应用并申请 Key
3. 建议同时申请 "Web 服务" 和 "Web 端（JS API）" 两种类型

### 3. 其他配置

```env
# 是否启用 MCP
AMAP_MCP_ENABLED=true

# 距离类型（0=直线, 1=驾车, 3=步行）
AMAP_MCP_DISTANCE_TYPE=0

# 是否启用 REST 回退
AMAP_HTTP_GEOCODE_FALLBACK=true

# 默认城市（避免地名重名）
AMAP_GEOCODE_DEFAULT_CITY=北京
```

## 安装依赖

```bash
pip install -r requirements.txt
```

关键依赖：
- `mcp>=1.14.0` - MCP Python SDK
- `httpx>=0.27.0` - 用于 REST 回退

## 启动服务

```bash
python main.py
```

服务将在 `http://localhost:8000` 启动。

API 文档：`http://localhost:8000/docs`

## API 端点

### 1. 地理编码（地址 → 经纬度）

```http
POST /api/amap/geocode
Content-Type: application/json

{
  "address": "天安门",
  "city": "北京"  // 可选，建议传入
}
```

**响应：**

```json
{
  "success": true,
  "data": {
    "lng": 116.397128,
    "lat": 39.916527,
    "formatted_address": "北京市东城区东长安街天安门",
    "level": "兴趣点",
    "city": "北京市",
    "candidates_count": 1,
    "used_default_city": true
  },
  "meta": {
    "via_mcp": true,
    "fallback_reason": null
  }
}
```

### 2. 距离计算

```http
POST /api/amap/distance
Content-Type: application/json

{
  "origin_address": "天安门",
  "destination_address": "鸟巢",
  "origin_city": "北京",
  "destination_city": "北京",
  "distance_type": 0  // 可选，默认使用环境变量配置
}
```

**响应：**

```json
{
  "success": true,
  "data": {
    "origin": {
      "address": "北京市东城区东长安街天安门",
      "lng": 116.397128,
      "lat": 39.916527,
      "city": "北京市"
    },
    "destination": {
      "address": "北京市朝阳区国家体育场",
      "lng": 116.403119,
      "lat": 39.992806,
      "city": "北京市"
    },
    "distance": 8536.0,
    "distance_text": "8.54公里",
    "duration": null,
    "duration_text": null
  },
  "meta": {
    "via_mcp": true,
    "origin_via_mcp": true,
    "destination_via_mcp": true
  }
}
```

## 调试留档

所有 MCP 调用链都会保存到 `debug/` 目录，文件名格式：

```
debug/20260531_143022_123456_mcp_trace.json
```

**留档内容包括：**

- 请求 ID
- MCP URL（脱敏，只保留 host）
- 每个步骤的成功状态和错误信息
- 工具列表
- 调用参数和返回值预览
- 是否使用了 REST 回退
- 归一化后的结果

**示例：**

```json
{
  "request_id": "20260531_143022_123456",
  "mcp_url_host": "https://mcp.amap.com/mcp",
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
      "tools": ["maps_geo", "maps_distance", "..."],
      "raw_preview": {"tools_count": 9}
    },
    {
      "name": "call_tool",
      "tool": "maps_geo",
      "arguments_preview": {"address": "天安门", "city": "北京"},
      "success": true,
      "raw_preview": {"results": ["..."]}
    }
  ],
  "selected_tools": ["maps_geo"],
  "normalized_result": {
    "success": true,
    "via_mcp": true,
    "lng": 116.397128,
    "lat": 39.916527,
    "..."
  },
  "fallback_used": false,
  "fallback_reason": null,
  "finished_at": "2026-05-31T14:30:23.456789"
}
```

## 验收清单

按照 skill 规范，已完成以下验收项：

- [x] 后端环境能正常 import `mcp`
- [x] MCP URL 解析正确，Key 不会明文出现在日志和留档里
- [x] `initialize()` + `list_tools()` 冒烟通过
- [x] 留档中能看到从 `list_tools()` 到每次 `call_tool()` 的完整链路
- [x] `maps_geo` 能处理真实返回体，并能归一化经纬度
- [x] 城市、多候选、缺 Key、MCP 失败、REST 回退路径都被实现
- [x] 业务响应能区分本次结果来自 MCP 还是 REST 回退

## 常见问题

### Q: MCP 调用失败怎么办？

A: 检查以下几点：
1. 查看 `debug/` 目录中的最新留档文件
2. 确认环境变量中配置了正确的 Key
3. 检查 Key 是否有权限和配额
4. 如果配置了 REST 回退，确认 `AMAP_WEB_SERVICE_KEY` 正确

### Q: 为什么返回的坐标不对？

A: 可能是地名重名问题：
1. 建议在请求中传入 `city` 参数
2. 配置 `AMAP_GEOCODE_DEFAULT_CITY` 环境变量
3. 查看留档中的 `candidates_count`，如果大于 1 说明有多个候选

### Q: 如何查看是否走了 MCP？

A: 在 API 响应的 `meta` 字段中：
- `via_mcp: true` - 使用了 MCP
- `via_mcp: false` - 使用了 REST 回退
- `fallback_reason` - 回退原因

### Q: streamable_http_client 报解包错误？

A: 确保使用规范写法：

```python
async with streamable_http_client(url) as streams:
    read_stream, write_stream, *_ = streams  # 正确：使用 *_ 接收额外返回值
    # 错误：read_stream, write_stream = streams
```

## 技术规范

本实现严格遵循 `amap-mcp-service` skill 规范：

- ✅ 使用 `read_stream, write_stream, *_ = streams` 避免解包错误
- ✅ 必须调用 `list_tools()` 后再选择工具，不跳过
- ✅ 兼容 MCP 和 REST 两种返回体格式
- ✅ 完整的调用链留档，包含每个步骤
- ✅ 密钥脱敏处理
- ✅ 城市和多候选规范处理
- ✅ 明确标记 REST 回退

## 参考文档

- [高德 MCP 服务端概述](https://lbs.amap.com/api/mcp-server)
- [快速接入指南](https://lbs.amap.com/api/mcp-server/gettingstarted)
- [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Web 地理编码 API](https://lbs.amap.com/api/webservice/guide/api/georegeo)
- [技能参考](d:\yuyinzhushou\.cursor\skills\amap-mcp-service\references\amap-mcp-integration-notes.md)
