"""Dashboard route and rendering."""

from datetime import date, datetime
from math import cos, pi, sin
from html import escape
from urllib.parse import parse_qs

from services.categories import user_category_colors, user_category_names
from services.dashboard import (
    category_totals,
    contribution_history,
    contribution_year,
    period_totals,
    recent_transactions,
    yearly_category_totals,
    yearly_expense_series,
)
from services.transactions import apply_recurring, yearly_totals
from templates.views import page, render_fragment, render_template
from utils.dates import selected_period
from utils.formatting import cents, money, cookies
from routes.reports import render_report_page


def period_calendar(selected: str, label: str = "Viewing Month") -> str:
    """
    Function to render the period calendar template.

    :param selected:
    :return: rendered HTML string for the period calendar.
    """
    year = int(selected[:4])
    month = int(selected[5:7])
    months = "".join(
        render_fragment(
            "partial_month_choice.html",
            value=f"{number:02d}",
            current=" current" if number == month else "",
            label=date(2000, number, 1).strftime("%b"),
        )
        for number in range(1, 13)
    )
    return render_template(
        "period_calendar.html",
        selected_label=datetime.strptime(selected, "%Y-%m").strftime("%B %Y"),
        picker_label=label,
        year=year,
        year_limit=date.today().year,
        next_disabled=" disabled" if year >= date.today().year else "",
        months=months,
    )


def year_picker(selected: str, tab: str) -> str:
    """Render a year-only selector for yearly dashboard pages."""
    selected_year = int(selected[:4])
    years = "".join(
        f'<a class="year-option{" active" if year == selected_year else ""}" href="/?tab={tab}&year={year}">{year}</a>'
        for year in range(date.today().year, 1999, -1)
    )
    return render_template("year_picker.html", years=years, selected_year=selected_year, tab=tab)


def handle_dashboard(env: dict, start, db, user, notice=None):
    """
    Build dashboard context and render the dashboard template.

    :param env: The WSGI environment dictionary.
    :param start: The WSGI start_response callable.
    :param db: A database connection context manager.
    :param user: The authenticated user object.
    :param notice: Optional notice message to display on the dashboard.
    :return: A list containing the response body as bytes.
    """
    query = parse_qs(env.get("QUERY_STRING", ""))
    month = query.get("month", [None])[0]
    year = query.get("year", [None])[0]
    target = query.get("target", [None])[0]
    tab = query.get("tab", ["monthly"])[0]
    if tab == "reports":
        body = render_report_page(env, db, user)
        start("200 OK", [("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-store")])
        return [page("Reports", body, user)]
    if tab not in ("overview", "monthly", "contributions"):
        tab = "monthly"
    current_year = date.today().year
    if tab in ("overview", "contributions") and year and year.isdigit():
        month = f"{min(int(year), current_year)}-01"
    elif month and "-" not in month:
        month = f"{year or date.today().year}-{month.zfill(2)}"
    if not month:
        month = cookies(env).get("dashboard_period")
    period = selected_period(month)
    current_period = date.today().strftime("%Y-%m")
    if period > current_period:
        period = current_period
    with db() as con:
        apply_recurring(con, user["id"])
        available_categories = user_category_names(con, user["id"])
        category_colors = user_category_colors(con, user["id"])
        totals = period_totals(con, user["id"], period)
        categories = category_totals(con, user["id"], period)
        recent = recent_transactions(con, user["id"], period)
        yearly_income, yearly_expense = yearly_totals(con, user["id"], period[:4])
        year_categories = yearly_category_totals(con, user["id"], period[:4])
        year_series = yearly_expense_series(con, user["id"], period[:4])
        contribution = contribution_year(con, user["id"], int(period[:4]))
        contribution_rows = contribution_history(con, user["id"], int(period[:4]))
        preference = con.execute(
            "SELECT target_expense_cents FROM dashboard_preferences WHERE user_id=?",
            (user["id"],),
        ).fetchone()

    try:
        target_cents = max(0, round(cents(target) / 10000) * 10000) if target is not None else (preference["target_expense_cents"] if preference else 0)
    except ValueError:
        target_cents = preference["target_expense_cents"] if preference else 0

    net_value = totals.get("income", 0) - totals.get("expense", 0)
    yearly_net = yearly_income - yearly_expense
    context = {
        "today": date.today().isoformat(),
        "period_name": datetime.strptime(period, "%Y-%m").strftime("%B %Y"),
        "period_picker": period_calendar(period),
        "year_picker": year_picker(period, tab),
        "notice": (
            render_fragment("partial_flash.html", message=escape(notice))
            if notice
            else ""
        ),
        "monthly_income": money(totals.get("income", 0)),
        "monthly_expense": money(totals.get("expense", 0)),
        "net_value": money(net_value),
        "net_class": "positive" if net_value >= 0 else "negative",
        "year": period[:4],
        "yearly_income": money(yearly_income),
        "yearly_expense": money(yearly_expense),
        "yearly_net": money(yearly_net),
        "yearly_net_class": "positive" if yearly_net >= 0 else "negative",
        "category_options": "".join(
            render_fragment("partial_option.html", selected="", label=category)
            for category in available_categories
        ),
        "bars": render_category_bars(categories, category_colors),
        "category_pie": render_category_pie(categories, category_colors),
        "budget_table": render_budget_table(year_series, target_cents),
        "columns": render_expense_columns(year_series),
        "year_columns": render_expense_columns(year_series, target_cents),
        "target_expense": f"{target_cents / 100:.2f}",
        "year_categories": render_category_rows(year_categories, "No expenses this year."),
        "category_rows": render_category_rows(categories),
        "recent_rows": render_recent_rows(recent),
        "tab_links": render_tab_links(tab, period),
        "contribution_year": period[:4],
        "tfsa_contributions": money(contribution["tfsa_contributions_cents"] if contribution else 0),
        "tfsa_room": money(contribution["tfsa_room_cents"] if contribution else 0),
        "rrsp_contributions": money(contribution["rrsp_contributions_cents"] if contribution else 0),
        "rrsp_room": money(contribution["rrsp_room_cents"] if contribution else 0),
        "contribution_entry_rows": render_contribution_history_rows(contribution_rows),
    }
    template_name = {"overview": "yearly_overview.html", "contributions": "yearly_contributions.html", "monthly": "monthly_statements.html"}[tab]
    body = render_template(template_name, **context)
    start(
        "200 OK",
        [
            ("Content-Type", "text/html; charset=utf-8"),
            (
                "Set-Cookie",
                f"dashboard_period={period}; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax",
            ),
            ("Cache-Control", "no-store, no-cache, must-revalidate"),
            ("Pragma", "no-cache"),
        ],
    )
    return [page("Dashboard", body, user)]


def render_category_bars(categories, category_colors: dict[str, str]) -> str:
    """
    Function to render category bars for the dashboard.

    :param categories:
    :return: joined HTML string for the category bars.
    """
    if not categories:
        return render_fragment(
            "partial_message.html", message="No expenses for this month."
        )
    max_category = max(row["total"] for row in categories)
    palette = ["coral", "violet", "blue", "gold", "mint"]
    return "".join(
        render_fragment(
            "partial_category_bar.html",
            category=escape(row["category"]),
            palette=palette[index % len(palette)],
            bar_style=(
                f"background:{category_colors[row['category']]}"
                if row["category"] in category_colors
                else ""
            ),
            width=max(8, round(row["total"] / max_category * 100)),
            amount=money(row["total"]),
        )
        for index, row in enumerate(categories[:5])
    )


def render_expense_columns(series, target_cents=None) -> str:
    """
    Function to render expense columns for the dashboard.

    :param series:
    :return: joined HTML string for the expense columns.
    """
    if not series:
        return render_fragment("partial_message.html", message="No history yet.")
    max_series = max(1, max(row["total"] for row in series), target_cents or 0)
    columns = "".join(
        render_fragment(
            "partial_month_column.html",
            amount=money(row["total"]),
            height=max(10, round(row["total"] / max_series * 220)),
            month=datetime.strptime(row["month"], "%Y-%m").strftime("%b"),
            over_class="",
            amount_cents=row["total"],
            tooltip_attr=(
                f'data-tooltip="({money(abs(row["total"] - target_cents))} {"over" if row["total"] > target_cents else "under"} target)"'
                if target_cents is not None and row["total"] != target_cents
                else 'data-tooltip="($0.00 at target)"' if target_cents is not None
                else ""
            ),
        )
        for row in series
    )
    target = ""
    if target_cents is not None:
        target = render_fragment(
            "partial_target_line.html",
            bottom=round(28 + target_cents / max_series * 220),
            target_cents=target_cents,
            target_label=money(target_cents),
            scale=max_series,
        )
    return target + columns


def render_category_rows(categories, empty_message="No expenses this month.") -> str:
    """
    Function to render category rows for the dashboard.

    :param categories:
    :return: joined HTML string for the category rows.
    """
    if not categories:
        return render_fragment(
            "partial_empty.html", columns="2", message=empty_message
        )
    return "".join(
        render_fragment(
            "partial_category_row.html",
            category=escape(row["category"]),
            amount=money(row["total"]),
        )
        for row in categories
    )


def render_category_pie(categories, category_colors: dict[str, str]) -> str:
    """Render every monthly expense category as a full pie with native tooltips."""
    if not categories:
        return render_fragment("partial_message.html", message="No expenses for this month.")
    total = sum(row["total"] for row in categories)
    cursor = -pi / 2
    paths = []
    legend = []
    for row in categories:
        percentage = row["total"] / total * 100
        sweep = percentage / 100 * 2 * pi
        end = cursor + sweep
        color = category_colors.get(row["category"], "#334e68")
        label = escape(row["category"])
        tooltip = escape(f"{row['category']} — {money(row['total'])} ({percentage:.1f}% of expenses)")
        if len(categories) == 1:
            paths.append(f'<circle cx="120" cy="120" r="112" fill="{color}" tabindex="0" data-tooltip="{tooltip}"></circle>')
        else:
            x1, y1 = 120 + 112 * cos(cursor), 120 + 112 * sin(cursor)
            x2, y2 = 120 + 112 * cos(end), 120 + 112 * sin(end)
            large_arc = 1 if sweep > pi else 0
            d = f"M 120 120 L {x1:.3f} {y1:.3f} A 112 112 0 {large_arc} 1 {x2:.3f} {y2:.3f} Z"
            paths.append(f'<path d="{d}" fill="{color}" tabindex="0" data-tooltip="{tooltip}"></path>')
        legend.append(render_fragment("partial_category_legend.html", color=color, category=label))
        cursor = end
    svg = '<svg class="category-pie" viewBox="0 0 240 240" role="img" aria-label="Monthly expense categories">' + "".join(paths) + "</svg>"
    return render_fragment("partial_category_pie.html", svg=svg, legend="".join(legend))


def render_budget_table(series, target_cents: int) -> str:
    """Render the selected year's monthly budget variance table."""
    rows = "".join(
        render_fragment(
            "partial_budget_row.html",
            month=datetime.strptime(row["month"], "%Y-%m").strftime("%b"),
            amount_cents=row["total"],
            variance=money(abs(target_cents - row["total"])),
            status="Under target" if row["total"] < target_cents else "Over target" if row["total"] > target_cents else "At target",
            status_class="under" if row["total"] < target_cents else "over" if row["total"] > target_cents else "at",
        )
        for row in series
    )
    return render_fragment("partial_budget_table.html", target_cents=target_cents, rows=rows)


def render_tab_links(active: str, period: str) -> str:
    links = "".join(
        render_fragment(
            "partial_dashboard_tab.html",
            href=f"/?tab={tab}&month={period}",
            active=" active" if tab == active else "",
            label=label,
        )
        for tab, label in (("overview", "Yearly Overview"), ("monthly", "Monthly Statements"), ("contributions", "Yearly Contributions"), ("reports", "Reports"))
    )
    return render_fragment("partial_dashboard_tabs.html", tab_links=links)


def render_recent_rows(recent) -> str:
    """
    Function to render recent transaction rows for the dashboard.

    :param recent:
    :return: joined HTML string for the recent transaction rows.
    """
    if not recent:
        return render_fragment(
            "partial_empty.html", columns="4", message="No entries yet."
        )
    return "".join(
        render_fragment(
            "partial_recent_row.html",
            occurred_on=row["occurred_on"],
            description=escape(row["description"]),
            category=escape(row["category"]),
            kind=row["kind"],
            amount=money(row["amount_cents"]),
        )
        for row in recent
    )


def render_contribution_history_rows(rows) -> str:
    """Render a list of yearly TFSA/RRSP contribution entries."""
    if not rows:
        return render_fragment(
            "partial_empty.html",
            columns="5",
            message="No contribution entries for this year.",
        )

    return "".join(
        render_fragment(
            "partial_contribution_row.html",
            id=row["id"],
            occurred_on=row["occurred_on"],
            account=escape(row["account"].upper()),
            institution=escape(row["institution"]),
            amount=money(row["amount_cents"]),
            amount_class="income" if row["amount_cents"] >= 0 else "expense",
        )
        for row in rows
    )
