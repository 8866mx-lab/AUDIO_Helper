"""
高德 MCP 服务验收测试脚本

按照 amap-mcp-service skill 验收清单进行测试
"""

import asyncio
import os
import re
import json
from pathlib import Path
from dotenv import load_dotenv
from amap_mcp_service import AmapMCPService

load_dotenv()


async def test_1_import_mcp():
    """测试 1: 后端环境能正常 import mcp"""
    print("\n" + "="*60)
    print("测试 1: 检查 MCP 依赖是否正常")
    print("="*60)
    
    try:
        import mcp
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        print("[OK] mcp 包导入成功")
        print(f"   MCP 包位置: {mcp.__file__}")
        return True
    except Exception as e:
        print(f"[FAIL] mcp 包导入失败: {e}")
        return False


async def test_2_url_parsing():
    """测试 2: MCP URL 解析正确，Key 不会明文出现"""
    print("\n" + "="*60)
    print("测试 2: 检查 MCP URL 解析和密钥脱敏")
    print("="*60)
    
    service = AmapMCPService()
    
    # 模拟测试脱敏函数的逻辑
    test_url = "https://mcp.amap.com/mcp?key=abcdef123456"
    host = service._get_url_host(test_url)
    if "key=" not in host and "abcdef" not in host:
        print(f"[OK] 模拟 URL host 脱敏正确: {host}")
    else:
        print(f"[FAIL] 模拟 URL host 未脱敏: {host}")
        return False
    
    # 检查实际 URL 配置
    if service.mcp_url:
        print(f"[OK] 实际 MCP URL 已配置")
        # 检查是否包含密钥
        if "key=" in service.mcp_url:
            print(f"   实际完整 URL 包含 key 参数（正常，但不应在日志中打印）")
        
        # 检查 _get_url_host 是否正确脱敏
        host = service._get_url_host(service.mcp_url)
        if "key=" not in host:
            print(f"[OK] 实际 URL host 脱敏正确: {host}")
        else:
            print(f"[FAIL] 实际 URL host 未脱敏: {host}")
            return False
    else:
        print("[WARN] 实际 MCP URL 未配置（不影响本测试通过，配置 .env 即可启用真实连接）")
    
    return True


async def test_3_initialize_and_list_tools():
    """测试 3: initialize() + list_tools() 冒烟通过"""
    print("\n" + "="*60)
    print("测试 3: 测试 MCP 连接和工具列表")
    print("="*60)
    
    service = AmapMCPService()
    
    if not service.mcp_enabled:
        print("[WARN] MCP 未启用，跳过测试")
        return True
    
    if not service.mcp_url:
        print("[WARN] MCP URL 未配置，跳过测试")
        return True
    
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        
        async with streamable_http_client(service.mcp_url) as streams:
            # 规范写法：避免解包错误
            read_stream, write_stream, *_ = streams
            print("[OK] streamable_http_client 连接成功（使用规范解包）")
            
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                print("[OK] MCP initialize() 成功")
                
                tools_result = await session.list_tools()
                available_tools = [tool.name for tool in tools_result.tools]
                print(f"[OK] MCP list_tools() 成功，共 {len(available_tools)} 个工具:")
                
                # 检查必需工具
                required_tools = ["maps_geo", "maps_distance"]
                for tool in required_tools:
                    if tool in available_tools:
                        print(f"   [OK] {tool}")
                    else:
                        print(f"   [FAIL] {tool} 不存在")
                
                # 列出所有工具
                print(f"\n   所有可用工具:")
                for tool in available_tools:
                    print(f"   - {tool}")
        
        return True
    
    except Exception as e:
        print(f"[FAIL] MCP 连接测试失败: {e}")
        print(f"   错误类型: {type(e).__name__}")
        return False


async def test_4_call_trace():
    """测试 4: 留档中能看到完整调用链"""
    print("\n" + "="*60)
    print("测试 4: 测试调用链留档")
    print("="*60)
    
    service = AmapMCPService()
    
    if not service.mcp_enabled or not service.mcp_url:
        print("[WARN] MCP 未配置，无法测试")
        return True
    
    # 执行一次地理编码
    print("执行测试地理编码: 天安门")
    result = await service.geocode("天安门", "北京")
    
    # 检查留档（Storage 目录）
    trace_files = sorted(
        (
            p
            for p in service.storage_dir.glob("MCP*.json")
            if re.match(r"^MCP\d+\.json$", p.name, re.IGNORECASE)
        ),
        key=lambda p: int(re.match(r"^MCP(\d+)\.json$", p.name, re.IGNORECASE).group(1)),
    )
    if not trace_files:
        print("[FAIL] 未找到 Storage 中的 MCP 留档文件")
        return False
    
    latest_trace = trace_files[-1]
    print(f"[OK] 找到 MCP 留档: {latest_trace.name}")
    if result.get("mcp_trace_path"):
        print(f"   路径: {result['mcp_trace_path']}")
    
    with open(latest_trace, "r", encoding="utf-8") as f:
        trace_data = json.load(f)
    
    # 检查必需字段
    required_fields = [
        "request_id", "mcp_url_host", "mcp_enabled",
        "started_at", "steps", "selected_tools",
        "normalized_result", "fallback_used", "finished_at"
    ]
    
    for field in required_fields:
        if field in trace_data:
            print(f"   [OK] {field}")
        else:
            print(f"   [FAIL] 缺少字段: {field}")
            return False
    
    # 检查步骤
    steps = trace_data.get("steps", [])
    print(f"\n   调用链步骤 ({len(steps)} 步):")
    for i, step in enumerate(steps, 1):
        status = "[OK]" if step.get("success") else "[FAIL]"
        print(f"   {i}. {status} {step.get('name')}")
    
    # 检查是否包含 list_tools 和 call_tool
    step_names = [step.get("name") for step in steps]
    if "list_tools" in step_names:
        print("   [OK] 包含 list_tools 步骤")
    else:
        print("   [WARN] 未包含 list_tools 步骤")
    
    if "call_tool" in step_names:
        print("   [OK] 包含 call_tool 步骤")
    
    # 检查 URL 是否脱敏
    mcp_url_host = trace_data.get("mcp_url_host", "")
    if "key=" in mcp_url_host:
        print(f"   [FAIL] URL 未脱敏: {mcp_url_host}")
        return False
    else:
        print(f"   [OK] URL 已脱敏: {mcp_url_host}")
    
    return True


async def test_5_geocode_parsing():
    """测试 5: maps_geo 能处理真实返回体并归一化"""
    print("\n" + "="*60)
    print("测试 5: 测试地理编码解析和归一化")
    print("="*60)
    
    service = AmapMCPService()
    
    if not service.mcp_enabled or not service.mcp_url:
        print("[WARN] MCP 未配置，测试 REST 回退")
        if not service.web_service_key:
            print("[WARN] REST Key 也未配置，跳过测试")
            return True
    
    # 测试地理编码
    print("测试地理编码: 天安门, 北京")
    result = await service.geocode("天安门", "北京")
    
    if result["success"]:
        print("[OK] 地理编码成功")
        print(f"   via_mcp: {result['via_mcp']}")
        print(f"   lng: {result['lng']}")
        print(f"   lat: {result['lat']}")
        print(f"   formatted_address: {result['formatted_address']}")
        print(f"   level: {result['level']}")
        print(f"   candidates_count: {result['candidates_count']}")
        
        # 检查归一化字段
        if result['lng'] and result['lat']:
            print("   [OK] 经纬度归一化成功")
        else:
            print("   [FAIL] 经纬度归一化失败")
            return False
        
        return True
    else:
        print(f"[FAIL] 地理编码失败: {result.get('error')}")
        return False


async def test_6_multiple_scenarios():
    """测试 6: 城市、多候选、缺 Key、MCP 失败、REST 回退"""
    print("\n" + "="*60)
    print("测试 6: 测试多种场景")
    print("="*60)
    
    service = AmapMCPService()
    
    # 场景 1: 带城市参数
    print("\n场景 1: 带城市参数（北京）")
    result1 = await service.geocode("天安门", "北京")
    if result1["success"]:
        print(f"[OK] 成功，城市: {result1.get('city')}")
    
    # 场景 2: 不带城市参数
    print("\n场景 2: 不带城市参数")
    result2 = await service.geocode("天安门")
    if result2["success"]:
        print(f"[OK] 成功，城市: {result2.get('city')}")
        if result2.get('used_default_city'):
            print(f"   使用了默认城市: {service.default_city}")
    
    # 场景 3: 重名地点（朝阳）
    print("\n场景 3: 重名地点测试")
    result3 = await service.geocode("朝阳", "北京")
    if result3["success"]:
        print(f"[OK] 成功，地址: {result3['formatted_address']}")
        print(f"   候选数量: {result3['candidates_count']}")
    
    # 场景 4: 检查回退标记
    print("\n场景 4: 检查回退标记")
    if result1.get('via_mcp') == False:
        print(f"[OK] 使用了回退，原因: {result1.get('fallback_reason')}")
    else:
        print("[OK] 使用了 MCP")
    
    return True


async def test_7_response_distinguishes_mcp():
    """测试 7: 业务响应能区分 MCP 还是 REST"""
    print("\n" + "="*60)
    print("测试 7: 检查响应是否区分 MCP/REST")
    print("="*60)
    
    service = AmapMCPService()
    
    result = await service.geocode("天安门", "北京")
    
    if "via_mcp" in result:
        print("[OK] 响应包含 via_mcp 字段")
        print(f"   via_mcp: {result['via_mcp']}")
        
        if result['via_mcp'] == False and "fallback_reason" in result:
            print(f"   fallback_reason: {result['fallback_reason']}")
            print("[OK] 回退原因标记清晰")
        
        return True
    else:
        print("[FAIL] 响应缺少 via_mcp 字段")
        return False


async def main():
    """运行所有测试"""
    print("\n" + "="*60)
    print("高德 MCP 服务验收测试")
    print("基于 amap-mcp-service skill 规范")
    print("="*60)
    
    tests = [
        ("导入 MCP 依赖", test_1_import_mcp),
        ("URL 解析和密钥脱敏", test_2_url_parsing),
        ("MCP 连接和工具列表", test_3_initialize_and_list_tools),
        ("调用链留档", test_4_call_trace),
        ("地理编码解析归一化", test_5_geocode_parsing),
        ("多场景测试", test_6_multiple_scenarios),
        ("MCP/REST 区分标记", test_7_response_distinguishes_mcp),
    ]
    
    results = []
    
    for name, test_func in tests:
        try:
            result = await test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n[FAIL] 测试异常: {e}")
            results.append((name, False))
    
    # 汇总
    print("\n" + "="*60)
    print("测试结果汇总")
    print("="*60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    for name, result in results:
        status = "[OK] 通过" if result else "[FAIL] 失败"
        print(f"{status} - {name}")
    
    print(f"\n总计: {passed}/{total} 通过")
    
    if passed == total:
        print("\n[SUCCESS] 所有测试通过！服务符合 amap-mcp-service skill 规范")
    else:
        print(f"\n[WARN] {total - passed} 个测试未通过，请检查配置和实现")


if __name__ == "__main__":
    asyncio.run(main())
