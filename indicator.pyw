"""Keep the quota button beside Antigravity's toolbar while the app is in front."""

import argparse
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic
import tkinter as tk
from urllib.parse import urlsplit
import winreg

from quota import QuotaError, countdown, read_quota
import windows


KEY_COLOR = "#ff00f8"
ZERO_BOX = (0, 0, 0, 0)
LIGHT = {
    "surface": "#ffffff", "line": "#e0e0e0", "ink": "#292929",
    "muted": "#686868", "hover": "#ededed", "track": "#cfcfcf",
    "meter": "#585858", "diamond": "#999999",
}
DARK = {
    "surface": "#272727", "line": "#484848", "ink": "#f1f1f1",
    "muted": "#bcbcbc", "hover": "#3b3b3b", "track": "#686868",
    "meter": "#d4d4d4", "diamond": "#adadad",
}


def get_palette():
    key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as settings:
            return LIGHT if winreg.QueryValueEx(settings, "AppsUseLightTheme")[0] else DARK
    except OSError:
        return LIGHT


def create_surface(root, name):
    window = tk.Toplevel(root)
    window.title(name)
    window.withdraw()
    window.overrideredirect(True)
    window.attributes("-transparentcolor", KEY_COLOR)
    return window


class Indicator:
    def __init__(self, root, proxy=None):
        self.root = root
        self.proxy = proxy
        self.palette = get_palette()
        self.host = None
        self.icon_box = ZERO_BOX
        self.popup_box = ZERO_BOX
        self.dpi = 0
        self.hover = False
        self.expanded = False
        self.mouse_down = False
        self.pending = False
        self.snapshot = None
        self.error = None
        self.due = 0
        self.last_popup_render = 0
        self.results = SimpleQueue()

        self.icon = create_surface(root, "AGY 额度圆环")
        self.canvas = tk.Canvas(self.icon, highlightthickness=0, borderwidth=0, background=KEY_COLOR)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Enter>", self.on_enter)
        self.canvas.bind("<Leave>", self.on_leave)
        self.canvas.bind("<ButtonRelease-1>", self.open_and_refresh)
        self.canvas.bind("<ButtonRelease-3>", self.show_actions)
        self.icon_handle = windows.prepare_window(self.icon)

        self.popup = create_surface(root, "AGY 剩余额度")
        self.popup_handle = windows.prepare_window(self.popup)
        self.popup.configure(background=KEY_COLOR)
        self.card = tk.Frame(self.popup, background=self.palette["surface"])
        self.card.pack(fill="both", expand=True)
        self.root.after(0, self.tick)

    def px(self, size):
        return self.host.px(size)

    def font(self, size, weight="normal"):
        return ("Microsoft YaHei UI", -self.px(size), weight)

    def label(self, parent, text, size=12, *, muted=False, bold=False):
        return tk.Label(
            parent, text=text, anchor="w", borderwidth=0,
            background=self.palette["surface"],
            foreground=self.palette["muted" if muted else "ink"],
            font=self.font(size, "bold" if bold else "normal"),
        )

    def redraw_icon(self):
        if self.host is None:
            return
        px = self.px
        self.canvas.delete("all")
        size = px(28)
        if self.hover or self.expanded:
            self.canvas.create_oval(px(1), px(1), size - px(1), size - px(1),
                                    fill=self.palette["hover"], outline="")
        ring = (px(4), px(4), px(24), px(24))
        width = max(1, px(2.1))
        self.canvas.create_oval(*ring, outline=self.palette["track"], width=width)
        if self.snapshot:
            sweep = self.snapshot.lowest_fraction * 360
            color = self.palette["muted" if self.error else "meter"]
            if sweep >= 359.9:
                self.canvas.create_oval(*ring, outline=color, width=width)
            elif sweep > 0:
                self.canvas.create_arc(*ring, start=90, extent=-sweep, style="arc", outline=color, width=width)
        diamond = (
            12.5, 10.6, 14, 9.2, 15.5, 10.6,
            17.4, 12.5, 18.8, 14, 17.4, 15.5,
            15.5, 17.4, 14, 18.8, 12.5, 17.4,
            10.6, 15.5, 9.2, 14, 10.6, 12.5,
        )
        self.canvas.create_polygon(
            *(coordinate * self.dpi / 96 for coordinate in diamond),
            smooth=True, splinesteps=16, fill=self.palette["diamond"], outline="",
        )

    def on_enter(self, _event):
        self.hover = True
        self.redraw_icon()

    def on_leave(self, _event):
        self.hover = False
        self.redraw_icon()

    def open_and_refresh(self, _event):
        if not self.host:
            return
        self.expanded = True
        self.mouse_down = False
        self.refresh()
        self.render_popup()
        self.redraw_icon()

    def close_popup(self):
        self.expanded = False
        self.popup_box = ZERO_BOX
        windows.show_window(self.popup_handle, 0)
        self.redraw_icon()

    def show_actions(self, event):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="退出额度图标", command=self.root.destroy)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def refresh(self):
        if self.pending:
            return
        self.pending = True
        Thread(target=self.fetch, daemon=True, name="official-quota").start()

    def fetch(self):
        try:
            self.results.put(read_quota(self.proxy))
        except QuotaError as error:
            self.results.put(error)
        except Exception:
            logging.exception("Quota query failed")
            self.results.put(QuotaError("暂时无法读取官方额度"))

    def update_snapshot(self):
        try:
            value = self.results.get_nowait()
        except Empty:
            return False
        self.pending = False
        self.due = monotonic() + 300
        if isinstance(value, QuotaError):
            self.error = value
            if value.sign_in:
                self.due = float("inf")
        else:
            self.snapshot = value
            self.error = None
            now = datetime.now(timezone.utc)
            upcoming = [
                (bucket.reset_at - now).total_seconds()
                for group in value.groups for bucket in group.buckets
                if bucket.reset_at and bucket.reset_at > now
            ]
            if upcoming:
                self.due = min(self.due, monotonic() + max(15, min(upcoming) + 2))
        return True

    def render_popup(self):
        if not self.host:
            return
        self.last_popup_render = monotonic()
        px = self.px
        for child in self.card.winfo_children():
            child.destroy()
        self.card.configure(highlightbackground=self.palette["line"], highlightthickness=px(1))
        heading = tk.Frame(self.card, background=self.palette["surface"])
        heading.pack(fill="x", padx=px(12), pady=(px(9), px(7)))
        self.label(heading, "剩余额度", 14, bold=True).pack(side="left")
        if self.pending:
            self.label(heading, "更新中…", 10, muted=True).pack(side="right")
        elif self.snapshot:
            time = self.snapshot.checked_at.astimezone().strftime("%H:%M")
            status = f"{time} 更新" if not self.error else f"{time} 快照"
            self.label(heading, status, 10, muted=True).pack(side="right")

        if self.snapshot:
            now = datetime.now(timezone.utc)
            for group in self.snapshot.groups:
                self.render_group(group, now)

        if self.error or not self.snapshot:
            status_row = tk.Frame(self.card, background=self.palette["surface"])
            status_row.pack(fill="x", padx=px(12), pady=(px(3), px(10)))
            status = str(self.error) if self.error else "正在读取官方额度…"
            self.label(status_row, status, 11, muted=True).pack(side="left")
            if self.error:
                retry = tk.Button(
                    status_row, text="重试", command=self.refresh,
                    font=self.font(11), borderwidth=0, relief="flat", cursor="hand2",
                    bg=self.palette["hover"], fg=self.palette["meter"],
                )
                retry.pack(side="right")
        else:
            tk.Frame(self.card, height=px(5), background=self.palette["surface"]).pack()
        self.popup.update_idletasks()
        self.place_popup()

    def render_group(self, group, now):
        px = self.px
        tk.Frame(self.card, height=px(1), background=self.palette["line"]).pack(fill="x", padx=px(12))
        section = tk.Frame(self.card, background=self.palette["surface"])
        section.pack(fill="x", padx=px(12), pady=(px(6), px(6)))
        self.label(section, group.name, 12, bold=True).pack(fill="x", pady=(0, px(2)))
        for bucket in group.buckets:
            row = tk.Frame(section, background=self.palette["surface"])
            row.pack(fill="x", pady=px(1))
            self.label(row, bucket.label).pack(side="left")
            percent = f"{bucket.fraction * 100:.1f}".removesuffix(".0") + "%"
            self.label(row, percent, bold=True).pack(side="right")
            self.label(row, countdown(bucket.reset_at, now), 11, muted=True).pack(side="right", padx=px(8))

    def place_popup(self):
        px = self.px
        work_left, work_top, work_right, work_bottom = self.host.work_area
        x, y, size, _ = self.icon_box
        width = min(work_right - work_left, max(px(323), self.card.winfo_reqwidth()))
        height = self.card.winfo_reqheight()
        left = max(work_left, min(x + size - width, work_right - width))
        top = max(work_top, min(y + size + px(5), work_bottom - height))
        self.popup_box = left, top, width, height
        windows.place(self.popup_handle, self.popup_box)

    def place_icon(self):
        px = self.px
        _, top, right, _ = self.host.bounds
        work_left, work_top, work_right, work_bottom = self.host.work_area
        size = px(28)
        x = max(work_left, min(right - px(128), work_right - size))
        y = max(work_top, min(top + px(35), work_bottom - size))
        self.icon_box = x, y, size, size
        windows.place(self.icon_handle, self.icon_box)

    def close_on_outside_input(self):
        down = bool(windows.key_state(1) & 0x8000)
        outside = down and not self.mouse_down and not windows.pointer_over(self.icon_box, self.popup_box)
        self.mouse_down = down
        if outside or windows.key_state(27) & 0x8000:
            self.close_popup()

    def tick(self):
        updated = self.update_snapshot()
        host = windows.active_host(self.host)
        if host is None:
            if self.host is not None:
                self.host = None
                self.close_popup()
                self.icon_box = ZERO_BOX
                windows.show_window(self.icon_handle, 0)
        else:
            moved = host != self.host
            resized = host.dpi != self.dpi
            self.host = host
            self.dpi = host.dpi
            if moved:
                self.place_icon()
            if resized or updated or moved:
                self.redraw_icon()
            if self.expanded:
                if resized or updated or monotonic() - self.last_popup_render >= 20:
                    self.render_popup()
                elif moved:
                    self.place_popup()
                self.close_on_outside_input()
            if monotonic() >= self.due and not self.pending:
                self.refresh()
        self.root.after(100 if host else 400, self.tick)


def main(proxy=None):
    windows.set_dpi_awareness(windows.W.HANDLE(-4))
    mutex = windows.acquire_indicator()
    if mutex is None:
        return
    try:
        root = tk.Tk()
        root.withdraw()
        root.report_callback_exception = lambda typ, error, trace: logging.error(
            "Indicator callback failed", exc_info=(typ, error, trace)
        )
        Indicator(root, proxy)
        root.mainloop()
    finally:
        windows.close_handle(mutex)


def local_proxy(value):
    try:
        url = urlsplit(value)
        if (url.scheme in ("http", "https", "socks5")
                and url.hostname in ("localhost", "127.0.0.1", "::1")
                and url.port and not url.username and not url.password
                and not (url.path or url.query or url.fragment)):
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Use an HTTP or SOCKS5 loopback URL with a port and no credentials")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AGY quota indicator")
    parser.add_argument("--proxy", type=local_proxy, help="optional loopback proxy for the official CLI")
    args = parser.parse_args()
    log_directory = Path(os.environ["LOCALAPPDATA"]) / "AGYQuotaIndicator"
    log_directory.mkdir(exist_ok=True)
    logging.basicConfig(filename=log_directory / "errors.log", encoding="utf-8", level=logging.ERROR)
    try:
        main(args.proxy)
    except Exception:
        logging.exception("Indicator could not start")
