"""Streamlit app. Start with: streamlit run app/main.py"""

import streamlit as st

st.set_page_config(page_title="Sharara Store support", layout="centered")
st.navigation(
    [st.Page("views/chat.py", title="Chat", default=True), st.Page("views/results.py", title="Evaluation results")]
).run()
