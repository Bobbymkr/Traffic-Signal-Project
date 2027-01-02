"""
Main Streamlit Application Entry Point
Adaptive Traffic Signal Timer Dashboard
"""

import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # src layout, any launcher/cwd

import streamlit as st  # noqa: E402

from adaptive_traffic.config.city_profiles import list_city_profiles  # noqa: E402
from adaptive_traffic.config.settings import get_settings  # noqa: E402
from adaptive_traffic.ui._facts import get_model_facts  # noqa: E402
from adaptive_traffic.ui.theme import ACCENT, BASE_CSS, svg  # noqa: E402
from adaptive_traffic.ui.views.advanced import show_advanced  # noqa: E402
from adaptive_traffic.ui.views.comparison import show_comparison  # noqa: E402
from adaptive_traffic.ui.views.dashboard import show_dashboard  # noqa: E402
from adaptive_traffic.ui.views.live_demo import get_run_history, show_live_demo  # noqa: E402
from adaptive_traffic.ui.views.metrics import show_metrics  # noqa: E402

# Import page modules
from adaptive_traffic.ui.views.overview import show_overview  # noqa: E402
from adaptive_traffic.ui.views.video_test import show_video_test  # noqa: E402

# Page configuration (theme colours live in .streamlit/config.toml)
st.set_page_config(
    page_title="Adaptive Traffic Signal Timer",
    page_icon="🚦",
    layout="wide",
    initial_sidebar_state="auto",  # collapses on narrow screens, open on desktop
)

# Shared design system (single palette, cards, icons)
st.markdown(BASE_CSS, unsafe_allow_html=True)

# Initialize settings
settings = get_settings()

# Sidebar navigation
st.sidebar.markdown(
    f"## {svg('signal', 22, ACCENT)} Adaptive Traffic Signal",
    unsafe_allow_html=True,
)
st.sidebar.markdown(f"*v{settings.app_version}* - {settings.environment}")

cities = list_city_profiles()
st.sidebar.selectbox(
    "City (tuning file, no code change)",
    cities,
    index=cities.index("mumbai") if "mumbai" in cities else 0,
    key="city",
)

_model = get_model_facts()
st.sidebar.markdown(
    f"<div class='model-badge'>Eye: {_model['name']}<br>"
    f"{_model['overall'] * 100:.1f}% mAP50 · fp32 · {_model['speed_short']}</div>",
    unsafe_allow_html=True,
)
_history = get_run_history()
if _history:
    _last = _history[0]
    st.sidebar.markdown(
        f"<div class='model-badge'>Last real run: {html.escape(str(_last['time']))}<br>"
        f"{html.escape(str(_last['summary']))}</div>",
        unsafe_allow_html=True,
    )

page = st.sidebar.radio(
    "Navigate",
    [
        "System Overview",
        "Dashboard",
        "Live Demo",
        "Video Test",
        "Algorithm Comparison",
        "Impact Metrics",
        "Settings",
    ],
)

# Route to appropriate page
if page == "System Overview":
    show_overview()
elif page == "Dashboard":
    show_dashboard()
elif page == "Live Demo":
    show_live_demo()
elif page == "Video Test":
    show_video_test()
elif page == "Algorithm Comparison":
    show_comparison()
elif page == "Impact Metrics":
    show_metrics()
elif page == "Settings":
    show_advanced()

# Footer
st.markdown("---")
st.markdown(
    f"© 2026 {settings.app_name} | "
    f"Environment: {settings.environment} | "
    f"[Docs](https://github.com/Bobbymkr/Traffic-Signal-Project/tree/main/docs) | "
    f"[Proof pack](https://github.com/Bobbymkr/Traffic-Signal-Project/tree/main/sgp-ppt-handoff)"
)
