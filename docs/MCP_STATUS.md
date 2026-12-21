# 项目工具与 MCP 运行快照

本机检查时间 2026-12-18 14:35（服务日志）。FastAPI 9983 健康，paper 218 片段、aiops 104 片段，两库均 ready。

当前 [A4 动态委派](DYNAMIC_AGENTS.md)按任务申请只读工具，旧角色分配表仅作历史对照。实际权限以 [tool_registry.py](../app/agent/multi_agent/tool_registry.py) 为准。

5 个 MCP 均成功握手，列出 41 项。只读抽测成功，未执行写操作，也未验证模型逐一调用。CLS、Monitor、Alert、Ops 使用演示数据，非生产监控。原 DDG 快照已过期，见下方更新。

## 8107 搜索服务更新

保留 ddg 作为兼容名称。Tavily 使用 HTTPS 搜索 API，Exa 与 Parallel 使用远程 MCP。项目客户端实测缺 Key 时跳到 Exa，返回 python.org 和 docs.python.org 的真实链接。Parallel 独立调用也返回真实文档。填写 Key 后通过 8107 的 web_search 实测 Tavily 成功，返回 2 条结果，包含 docs.python.org，未触发备用搜索。web_search_suggest 提取结果标题，全部失败时不提供模拟建议。

## 工具与分配

|服务|工具|A4 前可见角色|
|---|---|---|
|local |get_current_time|researcher|
|local |retrieve_knowledge|researcher、writer|
|cls 8103|get_current_timestamp|未分配|
|cls 8103|get_region_code_by_name|未分配|
|cls 8103|get_topic_info_by_name|未分配|
|cls 8103|search_topic_by_service_name|未分配|
|cls 8103|search_log|researcher|
|cls 8103|search_service_logs|researcher|
|cls 8103|analyze_log_pattern|analyst|
|cls 8103|query_slow_sql|analyst|
|cls 8103|search_system_events|researcher|
|cls 8103|get_log_statistics|researcher|
|monitor 8104|query_cpu_metrics|analyst|
|monitor 8104|query_memory_metrics|analyst|
|monitor 8104|query_disk_metrics|analyst|
|monitor 8104|query_network_metrics|analyst|
|monitor 8104|query_process_list|analyst|
|monitor 8104|query_gc_metrics|analyst|
|monitor 8104|query_response_time_metrics|analyst|
|monitor 8104|query_error_rate_metrics|analyst|
|monitor 8104|query_qps_metrics|analyst|
|monitor 8104|query_database_metrics|analyst|
|monitor 8104|query_cache_metrics|analyst|
|monitor 8104|list_all_services|researcher|
|monitor 8104|get_service_info|researcher|
|monitor 8104|query_service_health|researcher|
|monitor 8104|get_service_instances|researcher|
|monitor 8104|get_service_topology|researcher|
|alert 8105|list_active_alerts|researcher|
|alert 8105|get_alert_detail|researcher|
|alert 8105|query_alert_history|researcher|
|alert 8105|get_alert_rules|analyst|
|alert 8105|acknowledge_alert|executor|
|alert 8105|get_alert_summary|researcher|
|ops 8106|list_recent_deployments|未分配|
|ops 8106|get_deployment_detail|未分配|
|ops 8106|rollback_deployment|executor|
|ops 8106|restart_service|executor|
|ops 8106|scale_service|executor|
|ops 8106|search_historical_tickets|未分配|
|ops 8106|get_runbook|executor, writer|
|ddg 8107|web_search|researcher|
|ddg 8107|web_search_suggest|researcher|

本地时间默认 Asia/Shanghai，A2 后知识工具继承请求范围，默认双库。抽测 get_current_timestamp 返回时间戳，list_all_services 返回 7 项，list_active_alerts 返回 5 项，list_recent_deployments 返回 8 项。

复查时通过 app/agent/mcp_client.py 的 get_mcp_client() 对每个连接调用 get_tools(server_name=...)，并检查只读工具的实际返回值及 logs/mcp 日志。/api/health 不检测 MCP。
