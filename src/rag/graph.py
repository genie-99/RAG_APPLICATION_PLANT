"""F2007: START → retrieve → generate → END의 두 노드 그래프."""
from functools import partial
from src.rag.nodes import generate, retrieve, load_skill
from src.rag.state import RAGState
from src.services.runtime import Runtime


def build_graph(*, context=None, progress=None, template="answer_generation.txt"):
    from langgraph.graph import END, START, StateGraph

    context = context if context is not None else Runtime()
    graph = StateGraph(RAGState)
    graph.add_node("retrieve", partial(retrieve, context=context, progress=progress))
    graph.add_node("generate", partial(generate, context=context, progress=progress, template=template))
    graph.add_node("load_skill",load_skill)
    graph.add_edge(START, "load_skill")
    graph.add_edge("load_skill", "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    return graph.compile()
