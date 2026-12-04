import asyncio
import json
import os

import flet as ft
import requests

from core import theme
from core.languages import Language

# --- Global Configurations ---
FIREBASE_URL = "https://satine-2f698-default-rtdb.firebaseio.com/noti.json"
NOTIFICATIONS_FILE = "notifications.json"
COUNT_FILE = "last_count.json"

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
# The app bundle is read-only on Flet >= 0.86: runtime files go to the writable data dir.
_DATA_DIR = os.getenv("FLET_APP_STORAGE_DATA") or _APP_DIR


def _data_path(name: str) -> str:
    return os.path.join(_DATA_DIR, name)


def _read_json(path: str):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _write_json(path: str, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


def notification_card(page: ft.Page, loc: Language, text: str, amount: float, noti_type: str,
                      date: str, bank, img_url: str = None) -> ft.Container:
    """Builds the notification card layout."""
    config = {
        "w": {"text": loc.t("notif_withdraw", amount=f"{amount:,.0f}"), "color": theme.DANGER, "chip": theme.DANGER_SOFT, "icon": ft.Icons.CALL_MADE_ROUNDED},
        "d": {"text": loc.t("notif_deposit", amount=f"{amount:,.0f}"), "color": theme.PRIMARY_DARK, "chip": theme.PRIMARY_SOFT, "icon": ft.Icons.CALL_RECEIVED_ROUNDED},
        "don": {"text": loc.t("notif_donation", amount=f"{amount:,.0f}"), "color": theme.GOLD_DARK, "chip": theme.GOLD_SOFT, "icon": ft.Icons.MONETIZATION_ON_ROUNDED},
        "s": {"text": loc.t("notif_new_sub"), "color": theme.PRIMARY_DARK, "chip": theme.PRIMARY_SOFT, "icon": ft.Icons.PERSON_ADD_ALT_1_ROUNDED},
        "u": {"text": loc.t("notif_unsub"), "color": theme.GOLD_DARK, "chip": theme.GOLD_SOFT, "icon": ft.Icons.PERSON_REMOVE_ALT_1_ROUNDED},
    }.get(noti_type, {"text": loc.t("notif_general"), "color": theme.TEXT_SECONDARY, "chip": theme.SURFACE_ALT, "icon": ft.Icons.NOTIFICATIONS_OUTLINED})

    card_columns = [
        ft.Text(config["text"], color=theme.TEXT_PRIMARY, weight=ft.FontWeight.BOLD, size=15),
        ft.Text(text, color=theme.TEXT_SECONDARY, size=14),
    ]

    if img_url and isinstance(img_url, str) and img_url.strip():
        if bank == True:
            img_text = loc.t("bank_notif")
            img_txt_col = theme.PRIMARY_DARK
            img_icon = ft.Icons.CHECK_CIRCLE
        else:
            img_text = loc.t("view_image")
            img_txt_col = theme.GOLD_DARK
            img_icon = ft.Icons.IMAGE

        clean_url = img_url.strip()

        async def open_image(e):
            try:
                await ft.UrlLauncher().launch_url(clean_url)
            except Exception:
                pass

        view_img_btn = ft.TextButton(
            content=ft.Row(
                controls=[
                    ft.Icon(img_icon, size=16, color=img_txt_col),
                    ft.Text(img_text, color=img_txt_col, size=13),
                ],
                spacing=5,
                tight=True,
            ),
            style=ft.ButtonStyle(padding=ft.Padding.all(0)),
            on_click=open_image,
        )
        card_columns.append(
            ft.Container(content=view_img_btn, margin=ft.Margin.only(top=2, bottom=2))
        )

    card_columns.append(ft.Text(loc.t("on_day", date=date), color=theme.TEXT_MUTED, size=11))

    return ft.Container(
        padding=ft.Padding.only(right=12, left=12, top=12, bottom=15),
        bgcolor=theme.SURFACE,
        border_radius=16,
        border=ft.Border.all(1, theme.BORDER),
        margin=ft.Margin.only(bottom=10),
        content=ft.Row(
            controls=[
                ft.Container(
                    content=ft.Icon(config["icon"], color=config["color"], size=20),
                    padding=10,
                    bgcolor=config["chip"],
                    border_radius=12,
                ),
                ft.Column(
                    controls=card_columns,
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=3,
                    expand=True,
                ),
            ],
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.START,
        ),
    )


class NotificationManager:
    """Data fetching and local caching. All methods here are BLOCKING:
    call them through asyncio.to_thread() from async code."""

    def __init__(self):
        self.url = FIREBASE_URL
        self.file_path = _data_path(NOTIFICATIONS_FILE)
        self.count_path = _data_path(COUNT_FILE)
        self.bundled_path = os.path.join(_APP_DIR, NOTIFICATIONS_FILE)

    def fetch_sorted_notifications(self) -> list:
        data = None
        try:
            response = requests.get(self.url, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if data:
                    _write_json(self.count_path, len(data))
                    _write_json(self.file_path, data)
        except Exception:
            data = _read_json(self.file_path) or _read_json(self.bundled_path)

        sorted_items = []
        if data and isinstance(data, dict):
            for key in sorted(data.keys(), reverse=True):
                if data[key]:
                    sorted_items.append(data[key])
        elif data and isinstance(data, list):
            sorted_items = list(reversed([item for item in data if item]))

        return sorted_items

    def send_notification(self, text: str, amount: float, noti_type: str, date: str, img_url: str = None) -> bool:
        payload = {"noti": text, "amount": amount, "type": noti_type, "date": date}
        if img_url and isinstance(img_url, str) and img_url.strip():
            payload["img"] = img_url.strip()
        try:
            response = requests.post(self.url, json=payload, timeout=5)
            return response.status_code == 200
        except Exception:
            return False

    def check_new_notifications(self) -> bool:
        try:
            res = requests.get(self.url, timeout=3).json()
            current_count = len(res) if res else 0
        except Exception:
            current_count = 0

        saved = _read_json(self.count_path)
        saved_count = saved if isinstance(saved, int) else 0
        return current_count > saved_count


class NotificationViewManager:
    """Creates the notifications screen and fills it in the background."""

    def __init__(self, page: ft.Page, lang: str):
        self.page = page
        self.lang = lang
        self.loc = Language(lang)
        self.manager = NotificationManager()
        self.notif_list = ft.ListView(expand=True, spacing=0)
        self.loading_container = ft.Container(
            content=ft.ProgressRing(color=theme.PRIMARY),
            alignment=ft.Alignment.CENTER,
            expand=True,
        )
        self.view = ft.View(
            route="/notifications",
            bgcolor=theme.BG,
            padding=20,
            controls=[self.loading_container],
        )

    def build_view(self) -> ft.View:
        self.page.run_task(self._load_data)
        return self.view

    async def _load_data(self):
        items = await asyncio.to_thread(self.manager.fetch_sorted_notifications)

        total_deposit = 0
        total_withdraw = 0
        cards = []
        for item in items:
            noti_ar = item.get("noti", "")
            noti_en = item.get("en_noti") or noti_ar
            text = noti_ar if self.lang == "ar" else noti_en
            cards.append(
                notification_card(
                    page=self.page,
                    loc=self.loc,
                    text=text,
                    amount=item.get("amount", 0),
                    noti_type=item.get("type", ""),
                    date=item.get("date", ""),
                    bank=item.get("bank", True),
                    img_url=item.get("img"),
                )
            )
            if item.get("type") == "d":
                total_deposit += item.get("amount", 0)
            elif item.get("type") == "w":
                total_withdraw += item.get("amount", 0)
        self.notif_list.controls = cards

        header = ft.Container(
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
                colors=theme.GRADIENT_HEADER,
            ),
            content=ft.Row([
                ft.Column([
                    ft.Text(self.loc.t("total_deposits"), color=theme.ON_HEADER_MUTED, size=14),
                    ft.Text(f"{total_deposit:,.0f}", color=theme.ON_HEADER, size=20, weight=ft.FontWeight.BOLD),
                ], expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                ft.VerticalDivider(width=1, color=ft.Colors.with_opacity(0.25, ft.Colors.WHITE)),
                ft.Column([
                    ft.Text(self.loc.t("total_withdrawals"), color=theme.ON_HEADER_MUTED, size=14),
                    ft.Text(f"{total_withdraw:,.0f}", color=theme.ON_HEADER, size=20, weight=ft.FontWeight.BOLD),
                ], expand=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            ]),
            padding=20,
            border_radius=20,
            margin=ft.Margin.only(top=30, bottom=15),
        )

        async def go_home(e):
            await self.page.push_route("/")

        self.view.controls = [header, self.notif_list]
        self.view.floating_action_button = ft.FloatingActionButton(
            icon=ft.Icons.ARROW_FORWARD,
            bgcolor=theme.PRIMARY,
            on_click=go_home,
            width=40,
            height=40,
        )
        try:
            self.page.update()
        except Exception:
            pass


def get_notifications_view(page: ft.Page, lang: str):
    """Bridge function to match the routing system."""
    return NotificationViewManager(page, lang).build_view()


def build_notification_icon(page: ft.Page):
    """Notification button; the unread badge is resolved in the background."""
    manager = NotificationManager()
    badge = ft.Container(
        content=ft.CircleAvatar(bgcolor=theme.DANGER, radius=5),
        visible=False,
        top=5,
        right=5,
    )

    async def open_notifications(e):
        await page.push_route("/notifications")

    async def check_badge():
        has_new = await asyncio.to_thread(manager.check_new_notifications)
        if has_new:
            badge.visible = True
            try:
                page.update()
            except Exception:
                pass

    page.run_task(check_badge)

    return ft.Stack([
        ft.IconButton(
            icon=ft.Icons.NOTIFICATIONS,
            icon_color=theme.ON_HEADER_MUTED,
            on_click=open_notifications,
        ),
        badge,
    ])
