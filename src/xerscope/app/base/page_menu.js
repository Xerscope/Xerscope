// Shuts the menu (ui.page_menu) once an entry is picked, where it covers the page: a screen under 768 px, a phone.
// Streamlit does it for its own menu only, and keeps the menu open in the browser whatever the server asks.
const COVERS_UNDER_PX = 768; // Streamlit's own limit (breakpoints.md)

export default function () {
  const menu = document.querySelector(".st-key-page_menu");
  menu.onclick = (event) => {
    if (window.innerWidth >= COVERS_UNDER_PX || !event.target.closest("a")) return;
    document.querySelector('[data-testid="stSidebarCollapseButton"] button').click();
    document.querySelector('[data-testid="stMain"]').focus(); // the link is out of sight: the keyboard goes on from the page
  };
}
