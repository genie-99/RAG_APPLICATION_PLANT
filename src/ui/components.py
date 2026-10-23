"""실제로 인용한 근거와 오류·진행 상태를 표시한다."""
from src.models import ChatResponse
from src.source_utils import source_location


def render_response(response: ChatResponse) -> None:
    import streamlit as st

    st.markdown(response.answer)
    for notice in response.notices:
        st.caption(notice)
    for evidence in response.cited_evidence:
        source = evidence.chunk.source
        page = f" · {source.page}쪽" if source.page is not None else ""
        with st.expander(f"[근거 {evidence.number}] {source.title}{page}"):
            st.caption(f"출처 유형: {source.source_type}")
            location = source_location(source.uri)
            if location.startswith(("https://", "http://")):
                st.link_button("원문 보기", location)
            else:
                st.write(location)
            st.text(evidence.chunk.text)
