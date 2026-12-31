"""One field of an element of the export, and the XER's way of writing its value."""

from __future__ import annotations

import xml.etree.ElementTree as ET  # nosec B405 - the type of an element; nothing is parsed here


def field_text(element: ET.Element, namespace: str, field: str) -> str:
    """Return the text of the child ``field`` of ``element``, blanks dropped; blank without one."""
    child = element.find(namespace + field)
    return (child.text or "").strip() if child is not None else ""


def xer_date(value: str) -> str:
    """Return 2023-03-06T08:00:00 in the XER form, 2023-03-06 08:00; blank stays blank."""
    return value.replace("T", " ")[:16] if value else ""


def xer_percent(value: str) -> str:
    """Return a percentage as the XER writes it, 0-100: P6 XML writes a fraction (MPXJ multiplies by 100)."""
    return f"{float(value) * 100:g}" if value else ""
