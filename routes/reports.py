"""Reports tab, draft persistence, and dependency-free PDF export."""

import json
import struct
import zlib
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import parse_qs

from services.reports import SECTION_LABELS, period_bounds, report_data
from utils.formatting import form, money


def _request_values(env):
    query = parse_qs(env.get("QUERY_STRING", ""))
    return {key: values[-1] for key, values in query.items()}


def _sections(values):
    return [key for key in SECTION_LABELS if values.get(key) in ("on", "1", "true")]


def _load_report(env, db, user):
    values = _request_values(env)
    selection = values.get("period", "this_month")
    start, end = period_bounds(selection, values.get("start"), values.get("end"))
    sections = [key for key in SECTION_LABELS if values.get(key, "on") in ("on", "1", "true")]
    with db() as con:
        draft = con.execute("SELECT * FROM report_drafts WHERE user_id=?", (user["id"],)).fetchone()
        if not any(key in values for key in SECTION_LABELS) and draft:
            sections = json.loads(draft["sections_json"])
        data = report_data(con, user["id"], start, end)
    return values, selection, start, end, sections, data


def render_report_page(env, db, user):
    values, selection, start, end, sections, data = _load_report(env, db, user)
    checks = "".join(
        f'<label class="report-check"><input type="checkbox" name="{key}" value="on"{" checked" if key in sections else ""}> {escape(label)}</label>'
        for key, label in SECTION_LABELS.items())
    monthly_rows = "".join(f'<div class="report-bar-row"><span>{escape(row["month"])}</span><i class="{"net-positive" if row["net"] >= 0 else "net-negative"}" style="width:{max(4, min(100, round(row["expense"] / max([r["expense"] for r in data["monthly"]] or [1]) * 100)))}%"></i><strong>{money(row["net"])}</strong></div>' for row in data["monthly"])
    category_rows = "".join(f'<div class="report-list-row"><span>{escape(row["category"])}</span><strong>{money(row["total"])}</strong></div>' for row in data["categories"]) or '<p class="muted">No expenses in this period.</p>'
    cash_contribution_rows = "".join(f'<div class="report-list-row"><span>Cash date · {escape(row["account"].upper())}</span><strong>{money(row["total"])}</strong></div>' for row in data["contributions"])
    tax_contribution_rows = "".join(f'<div class="report-list-row"><span>Tax year {row["tax_year"]} · {escape(row["account"].upper())}</span><strong>{money(row["total"])}</strong></div>' for row in data["tax_year_contributions"])
    contribution_rows = cash_contribution_rows + tax_contribution_rows or '<p class="muted">No contributions in this period.</p>'
    recurring_rows = "".join(f'<div class="report-list-row"><span>{escape(row["description"])} <small>{escape(row["category"])}</small></span><strong>{money(row["amount_cents"])}/mo</strong></div>' for row in data["recurring"]) or '<p class="muted">No recurring expenses configured.</p>'
    custom = ' style="display:grid"' if selection == "custom" else ''
    return f'''<section class="hero"><div><p class="eyebrow">Ledger</p><h2>Reports</h2><p class="muted">Build a focused report for any reporting period.</p></div></section>
{render_tabs("reports", start.strftime("%Y-%m"))}
<form class="report-controls" method="get" action="/"><input type="hidden" name="tab" value="reports"><label>Reporting period</label><select name="period" id="report-period"><option value="this_month"{' selected' if selection == 'this_month' else ''}>This month</option><option value="last_month"{' selected' if selection == 'last_month' else ''}>Last month</option><option value="year_to_date"{' selected' if selection == 'year_to_date' else ''}>Year to date</option><option value="last_year"{' selected' if selection == 'last_year' else ''}>Last year</option><option value="custom"{' selected' if selection == 'custom' else ''}>Custom</option></select><div class="report-custom-dates" id="report-custom-dates"{custom}><div><label>From</label><input type="date" name="start" value="{escape(values.get('start', start.isoformat()))}"></div><div><label>To</label><input type="date" name="end" value="{escape(values.get('end', end.isoformat()))}"></div></div><button class="blue-action">Preview report</button></form>
<section class="grid report-metrics"><div class="card metric-card income-card"><div class="muted">Total Income</div><div class="metric income">{money(data['income'])}</div></div><div class="card metric-card expense-card"><div class="muted">Total Expenses</div><div class="metric expense">{money(data['expense'])}</div></div><div class="card metric-card net-card"><div class="muted">Net Cash Flow</div><div class="metric net-value {'positive' if data['net'] >= 0 else 'negative'}">{money(data['net'])}</div><small>{data['savings_rate']:.1f}% savings rate</small></div></section>
<section class="report-layout"><div class="card"><p class="eyebrow">Include in PDF</p><h2>Report sections</h2><form method="post" action="/reports/pdf" id="report-pdf-form"><input type="hidden" name="period" value="{escape(selection)}"><input type="hidden" name="start" value="{escape(start.isoformat())}"><input type="hidden" name="end" value="{escape(end.isoformat())}">{checks}<button class="blue-action">Generate PDF Report</button></form></div><div class="card report-preview"><p class="eyebrow">PDF preview</p><h2>{start.isoformat()} to {end.isoformat()}</h2><div class="report-preview-body">{preview_sections(sections, data, monthly_rows, category_rows, recurring_rows, contribution_rows)}</div></div></section>'''


def render_tabs(active, period):
    return '<div class="dashboard-tabs" role="tablist">' + ''.join(f'<a class="dashboard-tab{" active" if key == active else ""}" href="/?tab={key}&month={period}">{label}</a>' for key, label in (("overview", "Yearly Overview"), ("monthly", "Monthly Statements"), ("contributions", "Yearly Contributions"), ("reports", "Reports"))) + '</div>'


def preview_sections(sections, data, monthly, categories, recurring, contributions):
    parts = []
    if "summary" in sections: parts.append(f'<div class="report-section"><h3>Income And Expense Summary</h3><p>Income <strong>{money(data["income"])}</strong> · Expenses <strong>{money(data["expense"])}</strong> · Net <strong>{money(data["net"])}</strong></p></div>')
    if "cash_flow" in sections: parts.append(f'<div class="report-section"><h3>Monthly Cash Flow</h3>{monthly or "<p class=muted>No transactions in this period.</p>"}</div>')
    if "categories" in sections: parts.append(f'<div class="report-section"><h3>Category Breakdown</h3>{categories}</div>')
    if "recurring" in sections: parts.append(f'<div class="report-section"><h3>Recurring Expenses</h3>{recurring}</div>')
    if "contributions" in sections: parts.append(f'<div class="report-section"><h3>TFSA / RRSP Contributions</h3><p class="muted">Charts use cash deposit dates. Tax-year totals are shown separately for attribution.</p>{contributions}</div>')
    return ''.join(parts) or '<p class="muted">Select at least one section to include.</p>'


def save_draft(con, user_id, start, end, sections, data):
    con.execute("""INSERT INTO report_drafts(user_id,start_date,end_date,sections_json,report_json)
        VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET start_date=excluded.start_date,
        end_date=excluded.end_date, sections_json=excluded.sections_json, report_json=excluded.report_json,
        updated_at=CURRENT_TIMESTAMP""", (user_id, start, end, json.dumps(sections), json.dumps(data)))


def handle_report_pdf(env, start_response, db, user):
    values = form(env)
    selection = values.get("period", "this_month")
    start, end = period_bounds(selection, values.get("start"), values.get("end"))
    sections = _sections(values)
    with db() as con:
        data = report_data(con, user["id"], start, end)
        save_draft(con, user["id"], start.isoformat(), end.isoformat(), sections, data)
    payload = build_pdf(data, sections)
    start_response("200 OK", [("Content-Type", "application/pdf"), ("Content-Disposition", f'attachment; filename="ledger-report-{start.isoformat()}-to-{end.isoformat()}.pdf"'), ("Content-Length", str(len(payload)))])
    return [payload]


def handle_report_preview(env, start_response, db, user):
    """Persist the exact report configuration represented by the live preview."""
    values = form(env)
    selection = values.get("period", "this_month")
    start, end = period_bounds(selection, values.get("start"), values.get("end"))
    sections = _sections(values)
    with db() as con:
        data = report_data(con, user["id"], start, end)
        save_draft(con, user["id"], start.isoformat(), end.isoformat(), sections, data)
    start_response("204 No Content", [("Cache-Control", "no-store")])
    return [b""]


def _pdf_text(text):
    return str(text).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(data, sections):
    pages = []
    if "summary" in sections or "cash_flow" in sections:
        page = _PdfPage()
        pages.append(page)
        page.header(data)
        if "summary" in sections:
            page.summary(data)
        if "cash_flow" in sections:
            page.monthly_chart(data["monthly"], 535 if "summary" in sections else 650)
    if "categories" in sections or "contributions" in sections:
        page = _PdfPage()
        pages.append(page)
        page.header(data, "Report Details")
        if "categories" in sections:
            page.category_chart(data["categories"], data.get("category_colors", {}))
        if "contributions" in sections:
            page.contribution_chart(data, 300 if "categories" in sections else 620)
    if "recurring" in sections:
        page = _PdfPage()
        pages.append(page)
        page.header(data, "Recurring Expenses")
        page.recurring(data["recurring"])
    if not pages:
        page = _PdfPage()
        pages.append(page)
        page.header(data)
        page.text(42, 650, "No Report Sections Selected", 13, "navy", True)
        page.text(42, 628, "Select at least one section before generating the PDF.", 9, "muted")

    page_objects = []
    content_objects = []
    streams = []
    font_object = 3 + len(pages) * 2
    image_object = font_object + 1
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None]
    for index, item in enumerate(pages):
        page_ref = 3 + index
        content_ref = 3 + len(pages) + index
        page_objects.append(page_ref)
        content_objects.append(content_ref)
        streams.append(item.render().encode("latin-1", "replace"))
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_object} 0 R >> /XObject << /Logo {image_object} 0 R >> >> /Contents {content_ref} 0 R >>".encode())
    objects[1] = f"<< /Type /Pages /Kids [{ ' '.join(f'{ref} 0 R' for ref in page_objects) }] /Count {len(pages)} >>".encode()
    objects.extend(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream) for stream in streams)
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    logo_width, logo_height, logo_pixels = _load_favicon_rgb()
    compressed_logo = zlib.compress(logo_pixels)
    objects.append(
        f"<< /Type /XObject /Subtype /Image /Width {logo_width} /Height {logo_height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length {len(compressed_logo)} >>\nstream\n".encode()
        + compressed_logo + b"\nendstream"
    )
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(pdf)


def _load_favicon_rgb():
    """Decode the largest embedded image from the ICO favicon."""
    raw = (Path(__file__).resolve().parent.parent / "static" / "favicon.png").read_bytes()
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return _decode_png_rgb(raw)
    count = struct.unpack_from("<H", raw, 4)[0]
    entries = [struct.unpack_from("<BBBBHHII", raw, 6 + index * 16) for index in range(count)]
    entry = max(entries, key=lambda item: item[0] or 256)
    image = raw[entry[7]:entry[7] + entry[6]]
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return _decode_png_rgb(image)
    width = entry[0] or 256
    height = entry[1] or 256
    size, offset = entry[6], entry[7]
    dib = raw[offset:offset + size]
    header_size, dib_width, dib_height, planes, bits = struct.unpack_from("<IiiHH", dib, 0)
    if header_size < 40 or bits != 32:
        raise ValueError("The Ledger favicon must contain a 32-bit ICO image.")
    width = abs(dib_width)
    height = abs(dib_height) // 2
    pixel_offset = header_size
    rows = []
    for y in range(height):
        source_y = height - 1 - y
        row = bytearray()
        for x in range(width):
            blue, green, red, alpha = dib[pixel_offset + (source_y * width + x) * 4:pixel_offset + (source_y * width + x + 1) * 4]
            row.extend((red, green, blue))
        rows.append(bytes(row))
    # PDF image rows begin at the bottom, unlike the decoded bitmap rows.
    return width, height, b"".join(reversed(rows))


def _decode_png_rgb(raw):
    """Decode the 8-bit RGB/RGBA PNG variant used inside the favicon."""
    position = 8
    width = height = bit_depth = color_type = None
    compressed = bytearray()
    while position < len(raw):
        length = struct.unpack_from(">I", raw, position)[0]
        kind = raw[position + 4:position + 8]
        payload = raw[position + 8:position + 8 + length]
        position += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", payload)
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            break
    if bit_depth != 8 or color_type not in (2, 6):
        raise ValueError("Unsupported Ledger favicon PNG format.")
    channels = 4 if color_type == 6 else 3
    stride = width * channels
    decoded = zlib.decompress(bytes(compressed))
    rows = []
    previous = bytearray(stride)
    cursor = 0
    for _ in range(height):
        filter_type = decoded[cursor]
        cursor += 1
        current = bytearray(decoded[cursor:cursor + stride])
        cursor += stride
        for index in range(stride):
            left = current[index - channels] if index >= channels else 0
            up = previous[index]
            upper_left = previous[index - channels] if index >= channels else 0
            if filter_type == 1:
                current[index] = (current[index] + left) & 255
            elif filter_type == 2:
                current[index] = (current[index] + up) & 255
            elif filter_type == 3:
                current[index] = (current[index] + ((left + up) // 2)) & 255
            elif filter_type == 4:
                estimate = left + up - upper_left
                distances = (abs(estimate - left), abs(estimate - up), abs(estimate - upper_left))
                predictor = (left, up, upper_left)[distances.index(min(distances))]
                current[index] = (current[index] + predictor) & 255
            elif filter_type != 0:
                raise ValueError("Unsupported PNG filter.")
        filtered_row = bytes(current)
        if channels == 4:
            # Composite transparent favicon corners onto the PDF header navy,
            # matching how the logo appears in the report header.
            composited = bytearray()
            for index in range(0, stride, 4):
                red, green, blue, alpha = current[index:index + 4]
                composited.extend(
                    (
                        (red * alpha + 15 * (255 - alpha)) // 255,
                        (green * alpha + 42 * (255 - alpha)) // 255,
                        (blue * alpha + 67 * (255 - alpha)) // 255,
                    )
                )
            current = composited
        rows.append(bytes(current))
        previous = bytearray(filtered_row)
    # Preserve the decoded top-to-bottom order so the favicon is not inverted.
    return width, height, b"".join(rows)


class _PdfPage:
    """Tiny vector canvas for attractive, dependency-free PDF reports."""

    COLORS = {"navy": (0.06, 0.16, 0.26), "blue": (0.15, 0.46, 0.81), "green": (0.12, 0.55, 0.42), "coral": (0.82, 0.32, 0.28), "gold": (0.91, 0.62, 0.20), "violet": (0.47, 0.40, 0.91), "ink": (0.08, 0.15, 0.20), "muted": (0.38, 0.44, 0.49), "line": (0.88, 0.91, 0.93), "pale": (0.96, 0.98, 0.99), "white": (1, 1, 1)}

    def __init__(self):
        self.commands = []

    def _color(self, name):
        if isinstance(name, str) and name.startswith("#") and len(name) == 7:
            return " ".join(f"{int(name[index:index + 2], 16) / 255:.3f}" for index in (1, 3, 5))
        return " ".join(f"{value:.3f}" for value in self.COLORS.get(name, self.COLORS["blue"]))

    def text(self, x, y, value, size=10, color="ink", bold=False):
        font = size + (0.5 if bold else 0)
        self.commands.append(f"BT /F1 {font:.1f} Tf {self._color(color)} rg 1 0 0 1 {x:.1f} {y:.1f} Tm ({_pdf_text(value)}) Tj ET")

    def rect(self, x, y, width, height, color, stroke=None):
        command = f"{self._color(color)} rg {x:.1f} {y:.1f} {width:.1f} {height:.1f} re f"
        if stroke:
            command += f" {self._color(stroke)} RG 0.7 w {x:.1f} {y:.1f} {width:.1f} {height:.1f} re S"
        self.commands.append(command)

    def line(self, x1, y1, x2, y2, color="line", width=0.7):
        self.commands.append(f"{self._color(color)} RG {width} w {x1:.1f} {y1:.1f} m {x2:.1f} {y2:.1f} l S")

    def polygon(self, points, color):
        path = " m ".join([])
        first, rest = points[0], points[1:]
        commands = [f"{self._color(color)} rg {first[0]:.1f} {first[1]:.1f} m"]
        commands.extend(f"{x:.1f} {y:.1f} l" for x, y in rest)
        commands.append("h f")
        self.commands.append(" ".join(commands))

    def header(self, data, subtitle="Financial Summary"):
        self.rect(0, 0, 612, 792, "white")
        self.rect(0, 710, 612, 82, "navy")
        self.logo(42, 744, 24)
        self.text(75, 753, "Ledger", 11, "white", True)
        self.text(42, 720, "Financial Report", 24, "white", True)
        self.text(420, 752, f"{data['start']} to", 9, "white")
        self.text(420, 737, data["end"], 9, "white")
        self.text(42, 682, subtitle, 13, "navy", True)

    def logo(self, x, y, size):
        """Place the exact browser favicon as a small PDF image."""
        self.commands.append(f"q {size:.1f} 0 0 {size:.1f} {x:.1f} {y:.1f} cm /Logo Do Q")

    def summary(self, data):
        cards = [("Total Income", data["income"], "green"), ("Total Expenses", data["expense"], "coral"), ("Net Cash Flow", data["net"], "blue")]
        for index, (label, amount, color) in enumerate(cards):
            x = 42 + index * 176
            self.rect(x, 610, 160, 54, "pale", "line")
            self.text(x + 12, 646, label, 8, "muted", True)
            self.text(x + 12, 624, money(amount), 16, color, True)
        self.rect(42, 565, 528, 32, "navy")
        self.text(57, 577, "Savings Rate", 10, "white", True)
        self.text(475, 576, f"{data['savings_rate']:.1f}%", 15, "white", True)

    def monthly_chart(self, rows, top=535):
        shift = top - 535
        self.text(42, 535 + shift, "Monthly Cash Flow", 13, "navy", True)
        self.text(42, 518 + shift, "Income Compared With Expenses", 9, "muted")
        x0, y0, width, height = 65, 335 + shift, 500, 160
        self.line(x0, y0, x0 + width, y0, "line")
        max_value = _nice_axis_max(max([max(row["income"], row["expense"]) for row in rows] or [1]))
        self._chart_scale(x0, y0, height, max_value)
        slot = width / max(1, len(rows))
        for index, row in enumerate(rows):
            x = x0 + index * slot + slot * 0.18
            income_h = max(2, row["income"] / max_value * height) if row["income"] else 2
            expense_h = max(2, row["expense"] / max_value * height) if row["expense"] else 2
            self.rect(x, y0, slot * 0.25, income_h, "green")
            self.rect(x + slot * 0.29, y0, slot * 0.25, expense_h, "coral")
            self.text(x - 2, y0 - 16, _month_label(row["month"]), 7, "muted")
            self.text(x - 2, y0 + income_h + 5, money(row["income"]), 6, "green")
            self.text(x + slot * 0.29, y0 + expense_h + 5, money(row["expense"]), 6, "coral")
        self.rect(65, 300 + shift, 9, 9, "green")
        self.text(80, 301 + shift, "Income", 8, "muted")
        self.rect(130, 300 + shift, 9, 9, "coral")
        self.text(145, 301 + shift, "Expenses", 8, "muted")
        self.text(42, 270 + shift, "Monthly Over / Under", 11, "navy", True)
        for index, row in enumerate(rows):
            x = 42 + (index % 3) * 176
            y = 238 + shift - (index // 3) * 28
            positive = row["net"] >= 0
            self.rect(x, y, 160, 22, "pale", "line")
            self.text(x + 8, y + 8, _month_label(row["month"]), 7, "ink", True)
            self.text(x + 76, y + 8, "Over" if positive else "Under", 7, "green" if positive else "coral", True)
            self.text(x + 111, y + 8, money(abs(row["net"])), 7, "muted")

    def category_chart(self, rows, category_colors):
        self.text(42, 642, "Category Breakdown", 13, "navy", True)
        self.text(42, 625, "Expense Mix For The Reporting Period", 9, "muted")
        total = sum(row["total"] for row in rows) or 1
        fallback_colors = ["blue", "coral", "gold", "violet", "green"]
        center_x, center_y, radius = 145, 505, 88
        import math
        start_angle = -math.pi / 2
        for index, row in enumerate(rows):
            sweep = row["total"] / total * math.tau
            points = [(center_x, center_y)]
            for step in range(49):
                angle = start_angle + sweep * step / 48
                points.append((center_x + radius * math.cos(angle), center_y + radius * math.sin(angle)))
            self.polygon(points, category_colors.get(row["category"], fallback_colors[index % len(fallback_colors)]))
            start_angle += sweep
        for index, row in enumerate(rows[:8]):
            y = 620 - index * 22
            color = category_colors.get(row["category"], fallback_colors[index % len(fallback_colors)])
            self.rect(285, y - 2, 10, 10, color)
            self.text(303, y, f"{row['category']}  {money(row['total'])} ({row['total'] / total * 100:.0f}%)", 9, "ink")

    def contribution_chart(self, data, top=300):
        shift = top - 300
        self.text(42, 300 + shift, "TFSA / RRSP Contributions", 13, "navy", True)
        self.text(42, 283 + shift, f"Monthly Contributions With Applicable Room ({data['contribution_room_year']})", 9, "muted")
        rows = data["contribution_monthly"]
        x0, y0, width, height = 65, 105 + shift, 500, 145
        # The axis represents actual monthly contributions. Room is shown as
        # context below and must not make small contributions look invisible.
        max_value = _nice_axis_max(max([max(row["tfsa"], row["rrsp"]) for row in rows] + [1]))
        self._chart_scale(x0, y0, height, max_value)
        slot = width / max(1, len(rows))
        for index, row in enumerate(rows):
            x = x0 + index * slot + slot * 0.18
            tfsa_height = max(2, row["tfsa"] / max_value * height)
            rrsp_height = max(2, row["rrsp"] / max_value * height)
            self.rect(x, y0, slot * 0.25, tfsa_height, "blue")
            self.rect(x + slot * 0.29, y0, slot * 0.25, rrsp_height, "violet")
            self.text(x - 2, y0 - 15, _month_label(row["month"]), 7, "muted")
            if row["tfsa"]:
                self.text(x - 2, y0 + tfsa_height + 4, money(row["tfsa"]), 6, "blue")
            if row["rrsp"]:
                self.text(x + slot * 0.29, y0 + rrsp_height + 4, money(row["rrsp"]), 6, "violet")
        if data["contribution_room"]["tfsa"] <= max_value:
            self.line(x0, y0 + data["contribution_room"]["tfsa"] / max_value * height, x0 + width, y0 + data["contribution_room"]["tfsa"] / max_value * height, "blue", 0.8)
        if data["contribution_room"]["rrsp"] <= max_value:
            self.line(x0, y0 + data["contribution_room"]["rrsp"] / max_value * height, x0 + width, y0 + data["contribution_room"]["rrsp"] / max_value * height, "violet", 0.8)
        tfsa_total = sum(row["tfsa"] for row in rows)
        rrsp_total = sum(row["rrsp"] for row in rows)
        self.rect(65, 43 + shift, 250, 22, "pale", "line")
        self.rect(65, 17 + shift, 250, 22, "pale", "line")
        self.rect(325, 43 + shift, 240, 22, "pale", "line")
        self.rect(325, 17 + shift, 240, 22, "pale", "line")
        self.text(76, 51 + shift, f"TFSA Contributions: {money(tfsa_total)}", 7, "blue", True)
        self.text(76, 25 + shift, f"TFSA Room: {money(data['contribution_room']['tfsa'])}", 7, "blue", True)
        self.text(336, 51 + shift, f"RRSP Contributions: {money(rrsp_total)}", 7, "violet", True)
        self.text(336, 25 + shift, f"RRSP Room: {money(data['contribution_room']['rrsp'])}", 7, "violet", True)

    def _chart_scale(self, x0, y0, height, maximum):
        """Add subtle dollar gridlines and labels to a vertical bar chart."""
        for fraction in (0, 0.5, 1):
            y = y0 + height * fraction
            self.line(x0, y, x0 + 500, y, "line", 0.45)
            self.text(5, y - 3, money(round(maximum * fraction)), 6, "muted")

    def recurring(self, rows):
        self.text(42, 660, "Active recurring expenses used in the reporting period", 9, "muted")
        headers = [("Description", 55), ("Category", 285), ("Monthly Amount", 450)]
        self.rect(42, 625, 528, 24, "navy")
        for label, x in headers:
            self.text(x, 603, label, 8, "white", True)
        if not rows:
            self.text(55, 600, "No recurring expenses configured", 9, "muted")
            return
        for index, row in enumerate(rows):
            y = 600 - index * 31
            if index % 2 == 0:
                self.rect(42, y - 8, 528, 27, "pale")
            self.text(55, y, row["description"], 9, "ink")
            self.text(285, y, row["category"], 9, "muted")
            self.text(450, y, f"{money(row['amount_cents'])} / month", 9, "ink", True)

    def render(self):
        return "\n".join(self.commands)


def _month_label(value):
    from datetime import datetime
    return datetime.strptime(value, "%Y-%m").strftime("%b %Y")


def _nice_axis_max(value):
    """Round chart bounds to clean $1,000 increments for visual reading."""
    increment = 100000
    return max(increment, ((int(value) + increment - 1) // increment) * increment)
