"""F2007: START → retrieve → generate → END의 두 노드 그래프."""

from src.rag.nodes import generate, retrieve
from src.rag.state import RAGState


def build_graph():
    """그래프 연결만 제공한다. 실제 노드 구현 전에는 invoke할 수 없다."""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(RAGState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    return graph.compile()
