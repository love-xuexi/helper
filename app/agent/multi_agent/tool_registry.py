"""Server-side allowlist. Child agents cannot write or spawn more agents."""

from app.config import config
from app.tools.knowledge_tool import agent_kbs

READ_ONLY = frozenset(
    [
        "analyze_log_pattern",
        "get_alert_detail",
        "get_alert_rules",
        "get_alert_summary",
        "get_current_time",
        "get_log_statistics",
        "get_runbook",
        "get_service_info",
        "get_service_instances",
        "get_service_topology",
        "list_active_alerts",
        "list_all_services",
        "query_alert_history",
        "query_cache_metrics",
        "query_cpu_metrics",
        "query_database_metrics",
        "query_disk_metrics",
        "query_error_rate_metrics",
        "query_gc_metrics",
        "query_memory_metrics",
        "query_network_metrics",
        "query_process_list",
        "query_qps_metrics",
        "query_response_time_metrics",
        "query_service_health",
        "query_slow_sql",
        "retrieve_knowledge",
        "search_log",
        "search_service_logs",
        "search_system_events",
        "web_search",
        "web_search_suggest",
    ]
)


def scope():
    ids = agent_kbs.get(None)
    return set(ids if ids is not None else config.kb_default_ids.split(","))


def permitted():
    return READ_ONLY if scope() else READ_ONLY - {"retrieve_knowledge"}
