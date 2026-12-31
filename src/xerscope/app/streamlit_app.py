"""Entry point: ``uv run xerscope app``.

``xerscope app`` runs Streamlit from this folder so ``.streamlit/config.toml`` (theme,
localhost binding) applies whatever the Streamlit version (1.66 also reads it next to the
script). Debug, block 12, shows what was read.

Streamlit installs this script as the ``__main__`` module of each run. A file-reading worker
(``app/base/reading.py``, start method ``spawn``) runs the parent's ``__main__`` file again, as
"__mp_main__", before its first task; the guard at the bottom keeps the app, and Streamlit, out of
the workers (Python documentation, multiprocessing, "Safe importing of main module").
"""

import sys
from pathlib import Path

VIEWS = Path(__file__).parent / "views"


def make_package_importable() -> None:
    """Allow `streamlit run src/xerscope/app/streamlit_app.py` without installing the package.

    The folder is added once: this runs at each interaction, in one process for every session.
    """
    source_folder = str(Path(__file__).resolve().parents[2])
    if source_folder not in sys.path:
        sys.path.insert(0, source_folder)


def main() -> None:
    import streamlit as st

    make_package_importable()

    from xerscope.app.access import sign_in
    from xerscope.app.base import ui
    from xerscope.app.base.session import debug_page, set_page_shown
    from xerscope.app.base.theme import apply_style
    from xerscope.app.files.loading import sidebar_loader

    # an emoji favicon is a data: URL the browser builds; a :material/ icon is fetched from fonts.gstatic.com,
    # the one request the page would send outside the site (deploy/Caddyfile forbids it)
    st.set_page_config(page_title="xerscope", page_icon="📅", layout="wide")
    # the remote stack (XERSCOPE_SIGN_IN=required): a refused run stops here, before any data is read
    signed_in = sign_in.require_reader() is not None

    sections = {
        # one entry of the menu each, in the order a schedule is read; the pages of a section are its tabs
        "Overview": [st.Page(VIEWS / "overview.py", title="Overview", default=True)],
        "Schedule": [
            st.Page(VIEWS / "gantt.py", title="Gantt & WBS"),
            st.Page(VIEWS / "tasks.py", title="Tasks"),
            st.Page(VIEWS / "milestones.py", title="Milestone trend"),
        ],
        "Changes": [
            st.Page(VIEWS / "changelog.py", title="Changelog"),
            st.Page(VIEWS / "forensics.py", title="Delay analysis"),
        ],
        "Progress": [
            st.Page(VIEWS / "earned_value.py", title="Earned value"),
            st.Page(VIEWS / "ppc.py", title="PPC & progress"),
            st.Page(VIEWS / "site_items.py", title="Site items"),
        ],
        "Quality": [
            st.Page(VIEWS / "health.py", title="Schedule health"),
            st.Page(VIEWS / "audit.py", title="Audit"),
            st.Page(VIEWS / "messages.py", title="Messages"),
        ],
        "Reports": [
            # set aside until its content is settled: out of the menu, still open at /report and tested
            st.Page(VIEWS / "report.py", title="Report", visibility="hidden"),
            st.Page(VIEWS / "export.py", title="Export for Power BI"),
            # the Debug page lists what the app read and decided, file by file: not on a deployed
            # instance (XERSCOPE_DATA_LOCKED) unless asked for with XERSCOPE_DEBUG_PAGE=1
            *([st.Page(VIEWS / "debug.py", title="Debug")] if debug_page() else []),
        ],
        **sign_in.account_section(VIEWS, signed_in),
    }
    page = st.navigation(sections, position="hidden")  # drawn by ui.page_menu and ui.section_tabs
    ui.page_menu(sections, page)

    apply_style()
    sidebar_loader()
    ui.glossary()
    ui.section_tabs(sections, page)
    set_page_shown(page.url_path, page.title)
    page.run()


if __name__ == "__main__":  # a Streamlit run; "__mp_main__" in a file-reading worker
    main()
