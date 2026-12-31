"""What `xerscope app` serves with XERSCOPE_SIGN_IN set: the app, every HTTP request checked (ADR-0031).

`streamlit run` finds the ``st.App`` below and serves it with uvicorn, with the same options, TLS
certificate and ``.streamlit/config.toml`` as the script alone (Streamlit 1.69.0, web/cli.py
and web/server/app_discovery.py). Without XERSCOPE_SIGN_IN, `xerscope app` runs
streamlit_app.py itself and this file is never read.
"""

import streamlit as st
from starlette.middleware import Middleware

from xerscope.app.access.sign_in import ReaderOnly

app = st.App("streamlit_app.py", middleware=[Middleware(ReaderOnly)])
