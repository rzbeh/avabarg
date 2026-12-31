"""Streamlit Community Cloud entry point. Run from the root of the checkout."""
import os
from pathlib import Path
import shutil
import sys
import tempfile

import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from cloud.engine import Session, Studio

st.set_page_config(page_title="آوابرگ | استودیوی بازخوانی فارسی", layout="wide",
                   initial_sidebar_state="collapsed")


@st.cache_resource
def resources():
    # Streamlit serves only this explicit asset set, never the project or model cache.
    assets = Path(tempfile.mkdtemp(prefix="avabarg-assets-"))
    for name in ("audio.js", "echo.pcm", "mark.svg"):
        shutil.copyfile(ROOT/"studio"/name, assets/name)
    shutil.copyfile(ROOT/"cloud"/"bridge.js", assets/"bridge.js")
    shutil.copyfile(ROOT/"docs"/"vazirmatn.woff2", assets/"type.woff2")
    shutil.copyfile(ROOT/"docs"/"prompt.pcm", assets/"prompt.pcm")
    for name in ("index.html", "style.css", "app.js"):
        text = (ROOT/"studio"/name).read_text(encoding="utf8")
        text = text.replace("/studio/", "./").replace("/type.woff2", "./type.woff2")
        text = text.replace("/prompt.pcm", "./prompt.pcm").replace('class="logo" href="/"', 'class="logo" href="#"')
        if name == "app.js":
            text = "import {cloudFetch as fetch} from './bridge.js';\n" + text
        (assets/name).write_text(text, encoding="utf8")
    return Studio(), str(assets)


studio, path = resources()
player = components.declare_component("avabarg", path=path)
st.html("""<style>
.stApp, header[data-testid="stHeader"] {background:#faf6ed}
.stMainBlockContainer {padding:2.25rem 0 0; max-width:none}
iframe[title*="avabarg"] {display:block; width:100%; border:none}
</style>""")
if "review" not in st.session_state:
    st.session_state.review = Session()
message = player(reply=st.session_state.pop("delivery", None), key="recorder", default=None)
reply = st.session_state.review.reply(studio, message)
if reply:
    st.session_state.delivery = reply
    st.rerun()
