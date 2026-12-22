"""Entry point: ``uv run xerscope app``.

``xerscope app`` runs Streamlit from this folder so ``.streamlit/config.toml`` (theme,
localhost binding) applies whatever the Streamlit version (1.66 also reads it next to the
script). Debug, block 12, shows what was read.

Streamlit installs this script as the ``__main__`` module of each run. A file-reading worker
(``app/reading.py``, start method ``spawn``) runs the parent's ``__main__`` file again, as
"__mp_main__", before its first task; the guard at the bottom keeps the app, and Streamlit, out of
the workers (Python documentation, multiprocessing, "Safe importing of main module").
"""

import sys
from pathlib import Path

VIEWS = Path(__file__).parent / "views"


def main() -> None:
    import streamlit as st

    # Allow `streamlit run src/xerscope/app/streamlit_app.py` without installing the package.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

    from xerscope.app import sign_in, ui
    from xerscope.app.loading import sidebar_loader
    from xerscope.app.session import debug_page
    from xerscope.app.theme import apply_style

    # an emoji favicon is a data: URL the browser builds; a :material/ icon is fetched from fonts.gstatic.com,
    # the one request the page would send outside the site (deploy/Caddyfile forbids it)
    st.set_page_config(page_title="xerscope", page_icon="📅", layout="wide")
    # the remote stack (XERSCOPE_SIGN_IN=required): a refused run stops here, before any data is read
    signed_in = sign_in.require_reader() is not None

    groups = {
        # four menus of the top bar: the schedule, its quality, how it performs, what leaves the app
        "Schedule": [
            st.Page(VIEWS / "overview.py", title="Overview", default=True),
            st.Page(VIEWS / "gantt.py", title="Gantt & WBS"),
            st.Page(VIEWS / "tasks.py", title="Tasks"),
            st.Page(VIEWS / "milestones.py", title="Milestone trend"),
        ],
        "Quality": [
            st.Page(VIEWS / "health.py", title="Schedule health"),
            st.Page(VIEWS / "audit.py", title="Audit"),
            st.Page(VIEWS / "messages.py", title="Messages"),
        ],
        "Performance": [
            st.Page(VIEWS / "changelog.py", title="Changelog"),
            st.Page(VIEWS / "forensics.py", title="Delay analysis"),
            st.Page(VIEWS / "earned_value.py", title="Earned value"),
            st.Page(VIEWS / "ppc.py", title="PPC & progress"),
            st.Page(VIEWS / "site_items.py", title="Site items"),
        ],
        "Outputs": [
            st.Page(VIEWS / "report.py", title="Report"),
            st.Page(VIEWS / "export.py", title="Export for Power BI"),
            # the Debug page lists what the app read and decided, file by file: not on a deployed
            # instance (XERSCOPE_DATA_LOCKED) unless asked for with XERSCOPE_DEBUG_PAGE=1
            *([st.Page(VIEWS / "debug.py", title="Debug")] if debug_page() else []),
        ],
        **sign_in.account_section(VIEWS, signed_in),
    }
    pages = st.navigation(groups, position="top")
    small_screen_menu(groups, pages)

    apply_style()
    sidebar_loader()
    ui.glossary()
    pages.run()


def small_screen_menu(groups: dict[str, list], current) -> None:
    """Write the pages by group in the sidebar, for a screen too narrow for the top bar.

    There Streamlit moves its own menu into the sidebar, as a list whose group titles and pages are not list
    items (WCAG 1.3.1, axe-core's list and listitem rules). style.css hides that one and shows this one below
    the same width: links a keyboard reaches, under a title per group. ``current``: the page shown, which its
    link says in words (st.page_link sets no aria-current).
    """
    import streamlit as st  # here, as in main: a file-reading worker imports this module without Streamlit

    menu = st.sidebar.container(key="menu_small")
    for group, group_pages in groups.items():
        menu.caption(group)
        for page in group_pages:
            menu.page_link(page, label=f"{page.title} · current page" if page is current else page.title)


if __name__ == "__main__":  # a Streamlit run; "__mp_main__" in a file-reading worker
    main()
