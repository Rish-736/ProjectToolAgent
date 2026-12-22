"""Creates sample_architecture.pdf. Run from the project folder: python samples/make_sample_pdf.py"""

from io import BytesIO
from pathlib import Path

import pymupdf

HTML = """
<h1>Greenhouse Guardian</h1>
<h2>1. Overview</h2>
<p>Greenhouse Guardian watches temperature and soil moisture in a small commercial greenhouse and waters the
plants automatically. Growers follow the readings on a web dashboard.</p>
<h2>2. Objectives</h2>
<ul><li>Reduce water use by 30 percent compared with a fixed timer.</li>
<li>Warn the grower before plants are damaged by heat.</li></ul>
<h2>3. System Architecture</h2>
<p>Sensor nodes send readings over MQTT to the backend. The backend stores them in PostgreSQL and
serves the dashboard through a REST API.</p>
<h3>3.1 Modules</h3>
<ul><li>Sensor Node: Reads temperature and soil moisture every 60 seconds and publishes them.</li>
<li>Irrigation Controller: Opens and closes the water valve using readings from the Sensor Node.</li>
<li>Backend API: Stores readings and serves them to the Dashboard.</li>
<li>Dashboard: Shows live readings, history and alerts to the grower.</li></ul>
"""
HTML_2 = """
<h2>4. Technology Stack</h2>
<ul><li>Firmware: C++ on an ESP32 with PlatformIO</li>
<li>Backend: Node.js 20 with Express and TypeScript</li>
<li>Database: PostgreSQL 16</li>
<li>Frontend: React with Vite</li>
<li>Gateway enclosure: Hammond 1554</li></ul>
<p>Grafana may be added in the future for long-term charts. We will not use MongoDB.</p>
<h2>5. Functional Requirements</h2>
"""
HTML_3 = """
<h2>6. Non-functional Requirements</h2>
<ul><li>NFR-01: The dashboard must show a new reading within 2 seconds.</li>
<li>NFR-02: All traffic between browser and backend must be encrypted.</li></ul>
<h2>7. Constraints</h2>
<ul><li>The hardware budget is 80 euros for each greenhouse.</li>
<li>The irrigation valve must close by itself when power fails.</li></ul>
<h2>8. Open Questions</h2>
<p>The hosting provider is still to be decided.</p>
"""
ROWS = [
    ("ID", "Requirement", "Priority"),
    ("FR-01", "The Sensor Node shall publish temperature and soil moisture every 60 seconds.", "High"),
    ("FR-02", "The Irrigation Controller shall open the valve when soil moisture drops below 30 percent.", "High"),
    ("FR-03", "The Dashboard shall send an email alert when temperature exceeds 38 degrees.", "Medium"),
    ("FR-04", "The grower shall be able to export readings as a CSV file.", "Low"),
]
CSS = "body{font-family:sans-serif;font-size:10.5pt;line-height:1.35} h1{font-size:22pt} h2{font-size:15pt} h3{font-size:12.5pt}"


def _write(page: pymupdf.Page, html: str, top: float) -> float:
    """Return the vertical position where the text ended."""
    room = pymupdf.Rect(60, top, page.rect.width - 60, page.rect.height - 60)
    spare, _ = page.insert_htmlbox(room, html, css=CSS, scale_low=1)
    if spare < 0:
        raise ValueError("The sample text does not fit on its page")
    return room.y1 - spare


def _table(page: pymupdf.Page, top: float) -> float:
    edges, y = (60, 115, 460, 535), top
    for number, row in enumerate(ROWS):
        height = 20 if number == 0 else 34
        for left, right, text in zip(edges, edges[1:], row, strict=False):
            box = pymupdf.Rect(left, y, right, y + height)
            page.draw_rect(box, width=0.7)
            page.insert_textbox(box + (4, 4, -4, 0), text, fontsize=9.5, fontname="hebo" if number == 0 else "helv")
        y += height
    return y


def _diagram(page: pymupdf.Page, top: float) -> None:
    names = ["Sensor Node", "MQTT broker", "Backend API", "Dashboard"]
    for number, name in enumerate(names):
        left = 62 + number * 122
        box = pymupdf.Rect(left, top, left + 96, top + 60)
        page.draw_rect(box, width=1.2, fill=(0.92, 0.95, 0.93))
        page.insert_textbox(box + (4, 22, -4, 0), name, fontsize=10, align=pymupdf.TEXT_ALIGN_CENTER)
        if number:
            page.draw_line((left - 26, top + 30), (left, top + 30), width=1.2)
            page.draw_line((left - 7, top + 26), (left, top + 30), width=1.2)
            page.draw_line((left - 7, top + 34), (left, top + 30), width=1.2)


def build() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    _diagram(page, _write(page, HTML, 60) + 30)
    page = doc.new_page()
    _table(page, _write(page, HTML_2, 60) + 10)
    _write(doc.new_page(), HTML_3, 60)
    doc.set_metadata({"title": "Greenhouse Guardian architecture"})
    out = BytesIO()
    doc.save(out, deflate=True, garbage=4)
    return out.getvalue()


if __name__ == "__main__":
    target = Path(__file__).parent / "sample_architecture.pdf"
    target.write_bytes(build())
    print(f"Created {target}")
