"""
Industrial Production & Emissions Analytics - Streamlit entry point.

Run locally (from the project root):   streamlit run dashboard/app.py
"""
import streamlit as st

import common as cm

st.set_page_config(page_title="Industrial Production & Emissions Analytics",
                   page_icon="🏭", layout="wide")

data = cm.get_data()
cm.render_sidebar(data)

pages = [
    st.Page("views/home.py", title="Home", icon=":material/home:", default=True),
    st.Page("views/overview.py", title="Overview", icon=":material/dashboard:"),
    st.Page("views/intensity.py", title="Emission intensity", icon=":material/show_chart:"),
    st.Page("views/comparative.py", title="Comparative analysis", icon=":material/compare_arrows:"),
    st.Page("views/anomalies.py", title="Anomalies", icon=":material/warning:"),
    st.Page("views/graph_explorer.py", title="Graph explorer", icon=":material/hub:"),
]
st.navigation(pages).run()
