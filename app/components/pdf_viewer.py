"""Reusable PDF viewer component using base64 iframe embed."""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st


def embed_pdf(pdf_path: Path, height: int = 500) -> None:
    """Embed a PDF inline using a base64 data URI in an iframe."""
    if not pdf_path.exists():
        st.warning(f"PDF not found: {pdf_path.name}")
        return
    b64 = base64.b64encode(pdf_path.read_bytes()).decode("utf-8")
    html = (
        f'<div style="border:1px solid #2A2B2D;border-radius:8px;overflow:hidden">'
        f'<iframe src="data:application/pdf;base64,{b64}" '
        f'width="100%" height="{height}" type="application/pdf" '
        f'style="border:none"></iframe></div>'
    )
    st.markdown(html, unsafe_allow_html=True)
    st.download_button(
        label=f"Download {pdf_path.name}",
        data=pdf_path.read_bytes(),
        file_name=pdf_path.name,
        mime="application/pdf",
        key=f"dl_{pdf_path.parent.name}_{pdf_path.name}",
    )
