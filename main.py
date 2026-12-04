import asyncio
import json
import os
from datetime import datetime

import flet as ft
import requests

from core import theme
from core.state import AppState
from notifications import build_notification_icon, get_notifications_view

# --- الثوابت ---
DB_URL = "https://satine-2f698-default-rtdb.firebaseio.com/sub.json"
START_DATE = datetime(2026, 6, 5)

_APP_DIR = os.path.dirname(os.path.abspath(__file__))


# don't remove this function
def get_d(file):
    """Reads a JSON file bundled with the app (read-only bundle: resolve via __file__)."""
    path = os.path.join(_APP_DIR, file)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


async def main(page: ft.Page):
    # Computed per session (the Python process can outlive the UI on Android)
    today = datetime.now()
    total_fridays = (today - START_DATE).days // 7

    prefs = ft.SharedPreferences()

    saved_lang = await prefs.get("lang") or "ar"
    state = AppState(prefs, saved_lang)

    page.title = state.loc.t("app_name")
    page.rtl = state.loc.rtl
    page.bgcolor = theme.BG
    page.fonts = {"font": "ar.ttf"}
    page.theme = theme.base_theme()
    page.padding = 0

    # --- cached data (stored as JSON text in shared preferences) ---
    async def read_json_pref(key):
        raw = await prefs.get(key)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except Exception:
            return None

    async def write_json_pref(key, value):
        try:
            await prefs.set(key, json.dumps(value, ensure_ascii=False))
        except Exception:
            pass

    # don't remove this
    cached_data = await read_json_pref("data_cache_json") or get_d("sub.json")
    notif_cache = await read_json_pref("notifications_cache")

    all_data = cached_data if cached_data else {}

    is_offline = False
    view_mode = "active"
    members_list = ft.ListView(expand=True, spacing=8)

    total_balance_text_header = ft.Text("0", size=26, weight=ft.FontWeight.BOLD, color=theme.ON_HEADER)
    total_balance_text_body = ft.Text("0", size=16, weight=ft.FontWeight.BOLD, color=theme.ON_HEADER)
    total_retracted = ft.Text("0", size=16, weight=ft.FontWeight.BOLD, color=theme.ON_HEADER)

    loading_text = ft.Text(state.loc.t("loading"), color=theme.TEXT_PRIMARY, size=16, weight=ft.FontWeight.BOLD)
    loading_overlay = ft.Container(
        visible=False,
        bgcolor=ft.Colors.with_opacity(0.92, theme.BG),
        alignment=ft.Alignment.CENTER,
        expand=True,
        content=ft.Column(
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.ProgressRing(color=theme.PRIMARY),
                loading_text,
            ],
        ),
    )

    async def on_refresh(e):
        await load_data()

    refresh_button = ft.FloatingActionButton(
        icon=ft.Icons.REFRESH,
        bgcolor=theme.PRIMARY,
        on_click=on_refresh,
        width=40,
        height=40,
        visible=False,
    )

    # ---------------- Payment progress bar (sits inside the header band) ----------------
    progress_bar = ft.ProgressBar(
        value=0,
        color=theme.PRIMARY_LIGHT,
        bgcolor=ft.Colors.with_opacity(0.22, ft.Colors.WHITE),
        height=8,
        border_radius=10,
    )
    progress_label = ft.Text("0%", size=12, color=theme.ON_HEADER, weight=ft.FontWeight.BOLD)
    progress_title = ft.Text(state.loc.t("progress"), size=12, color=theme.ON_HEADER_MUTED)
    progress_row = ft.Column(
        spacing=4,
        controls=[
            ft.Row([progress_title, progress_label], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            progress_bar,
        ],
    )

    class Tools:
        """The three stat tiles. A plain helper (not a control subclass) for Flet 1.x."""

        def __init__(self, on_click_members=None, on_click_pending=None):
            self.total_members = ft.Text("0", color=theme.TEXT_PRIMARY, size=22, weight=ft.FontWeight.BOLD)
            self.paid_members = ft.Text("0", color=theme.PRIMARY_DARK, size=22, weight=ft.FontWeight.BOLD)
            self.pending_members = ft.Text("0", color=theme.GOLD_DARK, size=22, weight=ft.FontWeight.BOLD)

            self.subs_label = ft.Text(state.loc.t("subscribers"), color=theme.TEXT_SECONDARY, size=12)
            self.payers_label = ft.Text(state.loc.t("payers"), color=theme.PRIMARY_DARK, size=12)
            self.dunnes_label = ft.Text(state.loc.t("dunnes"), color=theme.GOLD_DARK, size=12)

            self.view = ft.Row(
                spacing=8,
                controls=[
                    self.tool_item(ft.Icons.GROUPS_ROUNDED, theme.TEXT_SECONDARY, self.subs_label, self.total_members, on_click=on_click_members),
                    self.tool_item(ft.Icons.CHECK_CIRCLE_ROUNDED, theme.PRIMARY_DARK, self.payers_label, self.paid_members),
                    self.tool_item(ft.Icons.SCHEDULE_ROUNDED, theme.GOLD_DARK, self.dunnes_label, self.pending_members, on_click=on_click_pending),
                ],
            )

        def tool_item(self, icon_name, icon_color, label_control, counter, on_click=None):
            return ft.Container(
                expand=True,
                height=92,
                bgcolor=theme.SURFACE,
                border_radius=14,
                border=ft.Border.all(1, theme.BORDER),
                padding=10,
                on_click=on_click,
                content=ft.Column(
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=3,
                    controls=[ft.Icon(icon_name, color=icon_color, size=18), label_control, counter],
                ),
                gradient=ft.LinearGradient(
                    begin=ft.Alignment.BOTTOM_CENTER,
                    end=ft.Alignment.TOP_CENTER,
                    colors=theme.GRADIENT_TILE,
                ),
            )

        def update_stats(self, total, paid, pending):
            self.total_members.value = str(total)
            self.paid_members.value = str(paid)
            self.pending_members.value = str(pending)

        def apply_language(self):
            self.subs_label.value = state.loc.t("subscribers")
            self.payers_label.value = state.loc.t("payers")
            self.dunnes_label.value = state.loc.t("dunnes")

    def switch_to_active(e):
        nonlocal view_mode
        if view_mode != "active":
            view_mode = "active"
            render_data(all_data, search_field.value)

    def switch_to_retracted(e):
        nonlocal view_mode
        if view_mode != "retracted":
            view_mode = "retracted"
            render_data(all_data, search_field.value)

    def switch_to_pending(e):
        nonlocal view_mode
        if view_mode != "pending":
            view_mode = "pending"
            render_data(all_data, search_field.value)

    tools_section = Tools(on_click_members=switch_to_active, on_click_pending=switch_to_pending)

    def on_search_change(e):
        render_data(all_data, e.control.value)

    search_field = ft.TextField(
        hint_text=state.loc.t("search"),
        hint_style=ft.TextStyle(color=theme.TEXT_MUTED, size=14),
        prefix_icon=ft.Icons.SEARCH,
        bgcolor=theme.SURFACE,
        color=theme.TEXT_PRIMARY,
        border_color=theme.BORDER,
        border_width=1,
        focused_border_color=theme.PRIMARY,
        border_radius=20,
        content_padding=14,
        on_change=on_search_change,
    )

    def get_total_amounts(type):
        total_amount = 0
        if notif_cache and isinstance(notif_cache, dict):
            for key, val in notif_cache.items():
                if isinstance(val, dict) and val.get("type") == f"{type}":
                    total_amount += val.get("amount", 0)
        return total_amount

    def make_open_contact(contact):
        async def handler(e):
            try:
                await ft.UrlLauncher().launch_url(contact)
            except Exception:
                pass
        return handler

    def member_card(leading, title_text, title_color, subtitle_text, subtitle_color, trailing=None, on_click=None):
        return ft.Container(
            bgcolor=theme.SURFACE,
            border_radius=14,
            border=ft.Border.all(1, theme.BORDER),
            padding=ft.Padding.symmetric(horizontal=6, vertical=2),
            content=ft.ListTile(
                leading=leading,
                title=ft.Text(title_text, color=title_color),
                subtitle=ft.Text(subtitle_text, color=subtitle_color, size=13),
                trailing=trailing,
                on_click=on_click,
            ),
        )

    def render_data(data, query=""):
        cards = []
        total, paid, pending, retracted_count, total_balance = 0, 0, 0, 0, 0

        total_withdrawals = get_total_amounts("w") if data else 0
        total_donations = get_total_amounts("don") if data else 0

        if data:
            now = today

            for key, val in data.items():
                if not isinstance(val, dict):
                    continue

                is_retracted = val.get("ret") == True
                is_pending = False
                balance = 0
                if is_retracted:
                    retracted_count += 1
                else:
                    total += 1
                    total_balance += val.get("amount", 0)

                    start_str = val.get("start_date", "2026-06-19")
                    try:
                        start_date = datetime.strptime(start_str, "%Y-%m-%d")
                        fridays_passed = (now - start_date).days // 7
                    except ValueError:
                        fridays_passed = 0

                    balance = val.get("total_paid", 0) - fridays_passed
                    is_pending = balance < 0

                    if is_pending:
                        pending += 1
                    else:
                        paid += 1

                if view_mode == "retracted" and not is_retracted:
                    continue
                if view_mode in ["active", "pending"] and is_retracted:
                    continue
                if view_mode == "pending" and not is_pending:
                    continue

                if query and query not in val.get("name", ""):
                    continue

                if view_mode == "retracted":
                    cards.append(
                        member_card(
                            leading=ft.CircleAvatar(
                                content=ft.Icon(ft.Icons.PERSON_OFF, color=theme.DANGER),
                                bgcolor=theme.DANGER_SOFT,
                            ),
                            title_text=val.get("name", state.loc.t("unknown_name")),
                            title_color=theme.TEXT_SECONDARY,
                            subtitle_text=state.loc.t("withdrawn_status"),
                            subtitle_color=theme.DANGER,
                        )
                    )
                else:
                    if balance < 0:
                        status_text = state.loc.t("late_status", n=abs(balance))
                    elif balance == 0:
                        status_text = state.loc.t("paid_status")
                    else:
                        status_text = state.loc.t("advance_status", n=balance)
                    icon = ft.Icons.CANCEL_ROUNDED if balance < 0 else ft.Icons.CHECK_CIRCLE_ROUNDED
                    icon_color = theme.DANGER if balance < 0 else theme.PRIMARY_DARK

                    if is_offline:
                        profile_img = "user.png"
                    else:
                        profile_img = val.get("img") or "user.png"

                    m_value = val.get("m", 0)
                    if m_value == 1:
                        border_color = theme.PRIMARY
                    elif m_value == 2:
                        border_color = theme.PRIMARY_DARK
                    else:
                        border_color = theme.GOLD

                    contact = val.get("contact")
                    cards.append(
                        member_card(
                            leading=ft.Container(
                                content=ft.CircleAvatar(
                                    content=ft.Image(
                                        src=profile_img,
                                        fit=ft.BoxFit.COVER,
                                        border_radius=ft.BorderRadius.all(50),
                                    ),
                                    bgcolor=theme.SURFACE_ALT,
                                ),
                                border=ft.Border.all(1.5, border_color),
                                border_radius=50,
                                padding=2,
                            ),
                            title_text=val.get("name", state.loc.t("unknown_name")) if state.loc.lang == "ar" else val.get("en_name", state.loc.t("unknown_name")),
                            title_color=theme.TEXT_PRIMARY,
                            subtitle_text=status_text,
                            subtitle_color=theme.TEXT_SECONDARY,
                            trailing=ft.Icon(icon, color=icon_color),
                            on_click=make_open_contact(contact) if contact else None,
                        )
                    )

        if not cards:
            if view_mode == "pending":
                empty_msg = state.loc.t("no_pending")
            elif view_mode == "retracted":
                empty_msg = state.loc.t("no_retracted")
            else:
                empty_msg = state.loc.t("no_subs")
            cards.append(
                ft.Container(
                    padding=20,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text(empty_msg, color=theme.TEXT_MUTED, size=16, weight=ft.FontWeight.BOLD),
                )
            )

        members_list.controls = cards

        tools_section.update_stats(total, paid, pending)
        display_val = f"{(total_balance - total_withdrawals):,.0f}"
        total_balance_text_header.value = display_val
        total_balance_text_body.value = f"{total_donations:,.0f}"
        total_retracted.value = str(retracted_count)

        active_total = paid + pending
        ratio = (paid / active_total) if active_total else 0
        progress_bar.value = ratio
        progress_label.value = f"{ratio * 100:,.0f}%"

        try:
            page.update()
        except Exception:
            pass

    async def load_data(e=None):
        nonlocal all_data, is_offline
        refresh_button.visible = False
        loading_overlay.visible = True
        try:
            page.update()
        except Exception:
            pass

        try:
            res = await asyncio.to_thread(requests.get, DB_URL, timeout=5)
            if res.status_code == 200:
                fresh = res.json()
                if fresh:
                    all_data = fresh
                    is_offline = False
                    await write_json_pref("data_cache_json", all_data)
        except Exception as err:
            print("Fetch error:", err)
            is_offline = True
            if not all_data:
                all_data = await read_json_pref("data_cache_json") or {}

        loading_overlay.visible = False
        refresh_button.visible = True
        render_data(all_data, search_field.value)

    async def close_onboarding(e):
        try:
            await prefs.set("onboarding_seen", "true")
        except Exception:
            pass
        onboarding_container.visible = False
        refresh_button.visible = True
        try:
            page.update()
        except Exception:
            pass
        await load_data()

    onboarding_icon = ft.Image(src="icon.png", width=100, height=100)
    onboarding_text_ctrl = ft.Text(state.loc.t("onboarding_text"), size=20, color=theme.TEXT_PRIMARY, text_align=ft.TextAlign.CENTER)
    onboarding_sub_ctrl = ft.Text(state.loc.t("onboarding_sub"), size=16, color=theme.TEXT_SECONDARY, text_align=ft.TextAlign.CENTER)
    onboarding_btn_ctrl = ft.Button(
        content=state.loc.t("get_started"),
        on_click=close_onboarding,
        style=ft.ButtonStyle(bgcolor=theme.PRIMARY, color=theme.ON_HEADER),
    )

    async def open_plasma(e):
        try:
            await ft.UrlLauncher().launch_url("https://www.facebook.com/plasma.pc")
        except Exception:
            pass

    plasma_label = ft.TextButton(
        content=state.loc.t("plasma_label"),
        style=ft.ButtonStyle(color=ft.Colors.GREY),
        on_click=open_plasma,
    )
    onboarding_container = ft.Container(
        visible=False,
        bgcolor=theme.BG,
        alignment=ft.Alignment.CENTER,
        expand=True,
        content=ft.Column(
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                onboarding_icon,
                ft.Container(height=10),
                onboarding_text_ctrl,
                onboarding_sub_ctrl,
                ft.Container(height=15),
                onboarding_btn_ctrl,
                ft.Container(height=50),
                plasma_label,
            ],
        ),
    )

    # ---------------- Language switcher ----------------
    lang_dialog = ft.AlertDialog(modal=True)

    def close_lang_dialog(e=None):
        try:
            page.pop_dialog()
        except Exception:
            pass

    def pick_language(lang):
        async def handler(e):
            close_lang_dialog()
            await apply_language(lang)
        return handler

    def open_lang_dialog(e=None):
        lang_dialog.title = ft.Text(state.loc.t("choose_language"), color=theme.TEXT_PRIMARY)
        lang_dialog.bgcolor = theme.SURFACE
        lang_dialog.content = ft.Column(
            tight=True,
            controls=[
                ft.ListTile(
                    title=ft.Text(state.loc.t("arabic"), color=theme.TEXT_PRIMARY),
                    leading=ft.Icon(ft.Icons.CHECK, color=theme.PRIMARY) if state.loc.lang == "ar" else None,
                    on_click=pick_language("ar"),
                ),
                ft.ListTile(
                    title=ft.Text(state.loc.t("english"), color=theme.TEXT_PRIMARY),
                    leading=ft.Icon(ft.Icons.CHECK, color=theme.PRIMARY) if state.loc.lang == "en" else None,
                    on_click=pick_language("en"),
                ),
            ],
        )
        lang_dialog.actions = [ft.TextButton(content=state.loc.t("close"), on_click=close_lang_dialog)]
        page.show_dialog(lang_dialog)

    async def apply_language(lang):
        if lang == state.loc.lang:
            return
        await state.set_lang(lang)
        page.rtl = state.loc.rtl
        page.title = state.loc.t("app_name")

        search_field.hint_text = state.loc.t("search")
        loading_text.value = state.loc.t("loading")
        progress_title.value = state.loc.t("progress")
        tools_section.apply_language()

        onboarding_text_ctrl.value = state.loc.t("onboarding_text")
        onboarding_sub_ctrl.value = state.loc.t("onboarding_sub")
        onboarding_btn_ctrl.content = state.loc.t("get_started")
        plasma_label.content = state.loc.t("plasma_label")

        render_data(all_data, search_field.value)
        route_change()

    def route_change(e=None):
        page.views.clear()

        retracted_container = ft.Container(
            on_click=switch_to_retracted,
            content=ft.Column(
                [ft.Text(state.loc.t("retracted"), size=14, color=theme.ON_HEADER_MUTED), total_retracted],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

        header_top_row = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row([
                    ft.Text(state.loc.t("sub_funds"), size=15, color=theme.ON_HEADER_MUTED),
                    total_balance_text_header,
                    ft.Text(state.loc.t("£"), size=15, color=theme.ON_HEADER_MUTED),
                ], spacing=3),
                ft.Row(
                    spacing=0,
                    controls=[
                        ft.IconButton(icon=ft.Icons.TRANSLATE, icon_color=theme.ON_HEADER_MUTED, tooltip=state.loc.t("language"), on_click=open_lang_dialog),
                        build_notification_icon(page),
                    ],
                ),
            ],
        )

        header = ft.Container(
            padding=20,
            border_radius=20,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT, colors=theme.GRADIENT_HEADER),
            content=ft.Column(
                spacing=12,
                controls=[
                    header_top_row,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_EVENLY,
                        controls=[
                            ft.Column([ft.Text(state.loc.t("fridays"), size=14, color=theme.ON_HEADER_MUTED), ft.Text(str(total_fridays), size=16, weight=ft.FontWeight.BOLD, color=theme.ON_HEADER)], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                            ft.VerticalDivider(color=ft.Colors.with_opacity(0.25, ft.Colors.WHITE)),
                            ft.Column([ft.Text(state.loc.t("donations"), size=14, color=theme.ON_HEADER_MUTED), total_balance_text_body], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                            ft.VerticalDivider(color=ft.Colors.with_opacity(0.25, ft.Colors.WHITE)),
                            retracted_container,
                        ],
                    ),
                    progress_row,
                ],
            ),
        )

        page.views.append(
            ft.View(
                route="/",
                bgcolor=theme.BG,
                padding=ft.Padding.only(top=42, left=15, right=15),
                controls=[
                    ft.Stack(
                        expand=True,
                        controls=[
                            ft.Column([header, tools_section.view, search_field, members_list], spacing=12),
                            loading_overlay,
                            onboarding_container,
                        ],
                    )
                ],
                floating_action_button=refresh_button,
            )
        )

        if page.route == "/notifications":
            page.views.append(get_notifications_view(page, state.loc.lang))

        try:
            page.update()
        except Exception:
            pass

    async def view_pop(e):
        # System/back-gesture on the notifications screen returns to the home view
        if len(page.views) > 1:
            if e.view is not None and e.view in page.views:
                page.views.remove(e.view)
            else:
                page.views.pop()
            await page.push_route(page.views[-1].route)

    page.on_route_change = route_change
    page.on_view_pop = view_pop
    route_change()

    # التحقق من حالة الترحيب ومنع تكرار استدعاء التحميل عند البدء
    if not await prefs.get("onboarding_seen"):
        onboarding_container.visible = True
        page.update()
    else:
        refresh_button.visible = True
        if all_data:
            render_data(all_data, search_field.value)
        await load_data()


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
