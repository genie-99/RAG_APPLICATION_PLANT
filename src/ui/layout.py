"""식물별 채팅, 조건 탐색, 관리 가이드를 제공하는 Streamlit 화면."""
import json

from src.config import load_domain, load_settings
from src.services.chat import answer_question
from src.services.discovery import discover_items
from src.services.domain_feature import run_domain_feature
from src.services.errors import public_error
from src.services.runtime import Runtime
from src.ui.components import render_response
from src.ui.session import append_turn, clear_history, get_history, select_item
from src.vectorstore.indexing import index_items


def render_app() -> None:
    import streamlit as st

    st.set_page_config(page_title="식물 지식 도우미", page_icon="🌱", layout="wide")
    st.title("식물 지식 도우미")
    st.caption("식물을 선택하고 질문하면 준비된 문서에서 근거를 찾아 답합니다.")
    try:
        settings, domain = load_settings(), load_domain()
    except Exception as error:
        st.error(public_error(error))
        return

    with st.sidebar:
        st.subheader("검색 설정")
        backends = ("api", "bge-m3", "e5-base")
        settings["embedding_backend"] = st.selectbox(
            "색인에 사용한 임베딩", backends,
            index=backends.index(settings.get("embedding_backend", "api")))
        modes = ("similarity", "mmr")
        settings["retrieval"]["search_type"] = st.selectbox(
            "검색 방법", modes, index=modes.index(settings["retrieval"]["search_type"]),
            format_func=lambda value: "유사도 우선" if value == "similarity" else "유사도와 다양성")
        settings["retrieval"]["top_k"] = st.slider("외부 근거 최대 개수", 0, 10, settings["retrieval"]["top_k"])
        sources = {"local": "준비된 PDF·문서", "wikipedia": "위키백과", "both": "두 출처 모두", "none": "이미 색인한 문서만"}
        ingestion = settings.setdefault("ingestion", {})
        ingestion["source"] = st.selectbox("문서 출처", list(sources),
                                           index=list(sources).index(ingestion.get("source", "local")),
                                           format_func=sources.get)

    @st.cache_resource(show_spinner=False)
    def resources(settings_text, domain_text):
        return Runtime(settings=json.loads(settings_text), domain=json.loads(domain_text))

    context = resources(json.dumps(settings, sort_keys=True), json.dumps(domain, sort_keys=True))
    try:
        items = context.items
        if not items:
            st.info("표시할 식물 정보가 없습니다.")
            return
    except Exception as error:
        st.error(public_error(error))
        return
    by_id = {item.item_id: item for item in items}
    if st.session_state.get("selected_item_id") not in by_id:
        st.session_state["selected_item_id"] = items[0].item_id
    selected = st.sidebar.selectbox("식물 선택", list(by_id), key="selected_item_id",
                                    format_func=lambda key: by_id[key].title)
    item = by_id[selected]
    with st.sidebar:
        st.caption(f"식물 {len(items)}종")
        with st.expander("데이터 준비"):
            st.write("식물 정보를 처음 저장하거나 변경했을 때 실행하세요.")
            if st.button("식물 기본 정보 색인"):
                try:
                    with st.spinner("식물 정보를 저장하고 있습니다."):
                        with context.lock:
                            count = index_items(items, context.stores[0], domain)
                    st.success(f"{count}건의 저장을 확인했습니다.")
                except Exception as error:
                    st.error(public_error(error))
        st.button("이 식물의 대화 지우기", on_click=clear_history, args=(st.session_state, selected))

    st.subheader(item.title)
    if item.summary:
        st.write(item.summary)
    with st.expander("기본 정보"):
        st.json(item.attributes)
    if domain.get("requires_disclaimer") and domain.get("disclaimer"):
        st.caption(domain["disclaimer"])

    chat_tab, discovery_tab, feature_tab = st.tabs(["질문하기", "조건으로 찾기", domain["feature_name"]])
    with chat_tab:
        history = get_history(st.session_state, selected)
        for message in history:
            with st.chat_message(message["role"]):
                if message.get("response") is not None:
                    render_response(message["response"])
                else:
                    st.markdown(message["content"])
        question = st.chat_input(f"{item.title}에 대해 질문하세요", key="chat_question")
        if question:
            with st.chat_message("user"):
                st.markdown(question)
            with st.chat_message("assistant"):
                try:
                    with st.status("답변을 준비하고 있습니다.", expanded=True) as status:
                        response = answer_question(selected, question, history, context=context, progress=status.write)
                        status.update(label="답변 준비 완료", state="complete", expanded=False)
                    render_response(response)
                    append_turn(st.session_state, selected, question, response)
                except Exception as error:
                    st.error(public_error(error))

    with discovery_tab:
        with st.form("discovery"):
            conditions = st.text_area("원하는 식물의 조건", placeholder="예: 간접광에서 기를 수 있는 식물")
            submitted = st.form_submit_button("조건에 맞는 식물 찾기")
        if submitted:
            try:
                with st.spinner("저장된 속성과 조건을 대조하고 있습니다."):
                    matches = discover_items(conditions, context=context)
                st.session_state["discovery_results"] = [match.item_id for match in matches]
                if not matches:
                    st.info("저장된 정보로 조건 충족을 확인할 수 있는 식물이 없습니다.")
            except Exception as error:
                st.session_state["discovery_results"] = []
                st.error(public_error(error))
        for key in st.session_state.get("discovery_results", []):
            if key in by_id:
                st.write(by_id[key].title)
                st.button("이 식물로 대화하기", key=f"select_{key}", on_click=select_item,
                          args=(st.session_state, key))

    with feature_tab:
        with st.form("care_guide"):
            request = st.text_area("재배 환경과 궁금한 점", placeholder="예: 북향 창가에서 키우려 합니다. 관리 방법을 알려주세요.")
            submitted = st.form_submit_button("관리 가이드 만들기")
        if submitted:
            try:
                with st.status("관리 가이드 준비", expanded=True) as status:
                    response = run_domain_feature(selected, request, context=context, progress=status.write)
                    status.update(label="관리 가이드 완료", state="complete", expanded=False)
                st.session_state.setdefault("care_guides", {})[selected] = response
            except Exception as error:
                st.error(public_error(error))
        response = st.session_state.get("care_guides", {}).get(selected)
        if response is not None:
            render_response(response)
