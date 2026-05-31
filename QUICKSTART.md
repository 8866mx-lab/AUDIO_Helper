# 快速开始指南

## 1. 安装依赖

```bash
pip install -r requirements.txt
```

关键依赖：
- `mcp>=1.14.0` - MCP Python SDK
- `httpx>=0.27.0` - HTTP 客户端（用于 REST 回退）
- `fastapi==0.115.0` - Web 框架
- `uvicorn[standard]==0.32.0` - ASGI 服务器

## 2. 配置环境变量

复制模板文件：

```bash
cp .env.example .env
```

编辑 `.env` 文件，至少配置以下之一：

```env
# 方式一：直接配置完整 MCP URL（推荐）
AMAP_MCP_URL=https://mcp.amap.com/mcp?key=YOUR_KEY

# 方式二：配置 MAPS_API_KEY
AMAP_MAPS_API_KEY=your_key_here

# 方式三：配置 Web Service Key
AMAP_WEB_SERVICE_KEY=your_key_here
```

**获取 Key：**
1. 访问 [高德开放平台](https://console.amap.com/)
2. 注册/登录账号
3. 创建应用
4. 申请 Key（建议同时申请 "Web 服务" 和 "Web 端（JS API）"）

## 3. 启动服务

```bash
python main.py
```

服务启动后：
- API 服务：`http://localhost:8000`
- API 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000`

## 4. 测试 API

### 方式一：使用 Swagger UI

访问 `http://localhost:8000/docs`，在交互式文档中测试。

### 方式二：使用 curl

**地理编码：**

```bash
curl -X POST http://localhost:8000/api/amap/geocode \
  -H "Content-Type: application/json" \
  -d '{"address": "天安门", "city": "北京"}'
```

**距离计算：**

```bash
curl -X POST http://localhost:8000/api/amap/distance \
  -H "Content-Type: application/json" \
  -d '{
    "origin_address": "天安门",
    "destination_address": "鸟巢",
    "origin_city": "北京",
    "destination_city": "北京"
  }'
```

### 方式三：使用 Python requests

```python
import requests

# 地理编码
response = requests.post(
    "http://localhost:8000/api/amap/geocode",
    json={"address": "天安门", "city": "北京"}
)
print(response.json())

# 距离计算
response = requests.post(
    "http://localhost:8000/api/amap/distance",
    json={
        "origin_address": "天安门",
        "destination_address": "鸟巢",
        "origin_city": "北京",
        "destination_city": "北京"
    }
)
print(response.json())
```

## 5. 运行验收测试

```bash
python test_amap_mcp.py
```

测试项目：
1. ✅ 导入 MCP 依赖
2. ✅ URL 解析和密钥脱敏
3. ✅ MCP 连接和工具列表
4. ✅ 调用链留档
5. ✅ 地理编码解析归一化
6. ✅ 多场景测试
7. ✅ MCP/REST 区分标记

## 6. 查看调试留档

所有 MCP 调用链都会保存到 `debug/` 目录：

```bash
# 查看最新的留档
ls -lt debug/ | head -n 5

# 查看留档内容
cat debug/20260531_143022_123456_mcp_trace.json | python -m json.tool
```

留档包含：
- 完整的调用步骤（initialize → list_tools → call_tool）
- 工具列表
- 调用参数和返回值预览
- 是否使用 REST 回退
- 错误信息（如果有）

## 📚 更多文档

- [完整使用说明](AMAP_MCP_README.md)
- [验收对照清单](VERIFICATION_CHECKLIST.md)
- [Skill 参考](.cursor/skills/amap-mcp-service/references/amap-mcp-integration-notes.md)

## 🔧 常见问题

### Q: 依赖安装失败？

```bash
# 升级 pip
pip install --upgrade pip

# 重试安装
pip install -r requirements.txt
```

### Q: MCP 连接失败？

1. 检查 Key 是否正确
2. 检查网络连接
3. 查看 `debug/` 目录中的错误信息
4. 如果配置了 REST 回退，会自动使用 Web 服务 API

### Q: 地理编码返回错误的坐标？

可能是地名重名，建议：
1. 在请求中传入 `city` 参数
2. 配置 `AMAP_GEOCODE_DEFAULT_CITY` 环境变量

### Q: 如何知道是否使用了 MCP？

查看 API 响应的 `meta` 字段：

```json
{
  "success": true,
  "data": {...},
  "meta": {
    "via_mcp": true,  // true = MCP, false = REST 回退
    "fallback_reason": null  // 如果回退，会说明原因
  }
}
```

## 🎉 完成

恭喜！您已成功部署符合 `amap-mcp-service` skill 规范的高德 MCP 服务。
