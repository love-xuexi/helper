"""The graph alternates between the main agent and bounded batches."""

from langgraph.graph import END, START, StateGraph

from .state import MultiAgentState
from .supervisor import supervisor
from .workers import execute_batch


def build_multi_agent_graph(checkpointer=None):
    graph = StateGraph(MultiAgentState)
    graph.add_node("supervisor", supervisor)
    graph.add_node("batch", execute_batch)
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor", lambda state: state["next"], {"batch": "batch", "FINISH": END}
    )
    graph.add_edge("batch", "supervisor")
    return graph.compile(checkpointer=checkpointer)
