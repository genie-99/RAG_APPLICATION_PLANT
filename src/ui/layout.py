"""시작 화면 골격. 구현 시 항목 선택, 채팅, 조건 탐색, 특화 기능을 배치한다."""


def render_app() -> None:
    import streamlit as st

    st.set_page_config(page_title="RAG 도메인 지식 서비스")
    st.title("RAG 도메인 지식 서비스")
    st.info("서비스를 준비 중입니다.")
    st.write("데이터와 검색 기능을 연결하면 항목 선택과 근거 기반 질의응답을 사용할 수 있습니다.")
