"""Giao diện desktop hiện đại, đồng bộ bo góc cho mô phỏng đối soát COD bảo mật lai."""
import copy
import ctypes
from datetime import datetime
import math
from pathlib import Path
import sys
import time
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from . import crypto, helpers, integrity, session, storage, twofish_elgamal
from .cli import write_key
from .records import canonical, read_csv, record_bytes, validate, write_csv

PALETTE = {
    "bg": "#F2F5FC",
    "surface": "#FFFFFF",
    "surface_alt": "#F6F9FE",
    "border": "#DCE4F2",
    "sidebar_bg": "#192343",
    "sidebar_hover": "#23315C",
    "sidebar_active": "#2D3F73",
    "sidebar_card": "#223059",
    "sidebar_text": "#A9B8D9",
    "sidebar_text_active": "#FFFFFF",
    "primary": "#5670F7",
    "primary_hover": "#435CE6",
    "primary_soft": "#EEF2FF",
    "purple": "#7C5CFA",
    "text": "#17203A",
    "text_muted": "#64748B",
    "success": "#10B981",
    "success_dark": "#065F46",
    "success_soft": "#ECFDF5",
    "danger": "#EF4444",
    "danger_dark": "#991B1B",
    "danger_soft": "#FEF2F2",
    "warning": "#F59E0B",
    "warning_dark": "#92400E",
    "warning_soft": "#FFF7ED",
    "info": "#0EA5E9",
    "info_soft": "#ECFEFF",
    "pink": "#EC4899",
    "pink_soft": "#FDF2F8",
}

SIDEBAR_EXPANDED_W = 176
SIDEBAR_COLLAPSED_W = 60


def _enable_dpi_awareness():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def _pick_font_family():
    if sys.platform == "win32":
        return "Segoe UI"
    if sys.platform == "darwin":
        return "Helvetica Neue"
    return "DejaVu Sans"


def _hex_to_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _lerp_color(c1, c2, t):
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return _rgb_to_hex((
        int(r1 + (r2 - r1) * t),
        int(g1 + (g2 - g1) * t),
        int(b1 + (b2 - b1) * t),
    ))


def _rounded_rect_points(x1, y1, x2, y2, r=14, steps=8):
    """Tạo tọa độ hình chữ nhật bo góc chuẩn bằng cung lượng giác (cạnh thẳng tuyệt đối)."""
    r = max(2.0, min(float(r), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    corners = (
        (x2 - r, y1 + r, -math.pi / 2, 0.0),
        (x2 - r, y2 - r, 0.0, math.pi / 2),
        (x1 + r, y2 - r, math.pi / 2, math.pi),
        (x1 + r, y1 + r, math.pi, 3 * math.pi / 2),
    )
    pts = []
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            ang = a0 + (a1 - a0) * (i / steps)
            pts.extend((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def _draw_rounded_rect(canvas, x1, y1, x2, y2, r=14, **kwargs):
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    pts = _rounded_rect_points(x1, y1, x2, y2, r=r)
    return canvas.create_polygon(pts, smooth=False, **kwargs)


def _mask_rounded_corners(canvas, w, h, r, bg_color):
    """Che 4 góc ngoài của hình chữ nhật để tạo bo góc mượt cho vùng gradient."""
    steps = 10
    corners = (
        (0, 0, r, r, math.pi, 3 * math.pi / 2),
        (w, 0, w - r, r, 3 * math.pi / 2, 2 * math.pi),
        (w, h, w - r, h - r, 0.0, math.pi / 2),
        (0, h, r, h - r, math.pi / 2, math.pi),
    )
    for vx, vy, cx, cy, a0, a1 in corners:
        pts = [vx, vy]
        for i in range(steps + 1):
            ang = a0 + (a1 - a0) * (i / steps)
            pts.extend((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        canvas.create_polygon(pts, fill=bg_color, outline=bg_color)


class SlimScrollbar(tk.Canvas):
    """Thanh cuộn siêu mảnh 6px, tự động ẩn hoàn toàn khi nội dung vừa khung."""

    def __init__(self, parent, command=None, bg="#FFFFFF", width=6):
        super().__init__(parent, width=width, bg=bg, highlightthickness=0, bd=0)
        self.command = command
        self._first = 0.0
        self._last = 1.0
        self._drag_y = None
        self._hovered = False
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last):
        self._first = float(first)
        self._last = float(last)
        if self._first <= 0.001 and self._last >= 0.999:
            self.grid_remove()
        else:
            self.grid()
            self._redraw()

    def _set_hover(self, state):
        self._hovered = state
        self._redraw()

    def _redraw(self):
        self.delete("all")
        if self._first <= 0.001 and self._last >= 0.999:
            return
        w = max(self.winfo_width(), 6)
        h = max(self.winfo_height(), 20)
        y1 = int(self._first * h) + 2
        y2 = max(y1 + 24, int(self._last * h) - 2)
        color = "#94A3B8" if (self._hovered or self._drag_y is not None) else "#CBD5E1"
        _draw_rounded_rect(self, 1, y1, w - 1, min(h - 2, y2), r=3, fill=color, outline="")

    def _on_press(self, event):
        self._drag_y = event.y
        h = max(self.winfo_height(), 1)
        if self.command:
            span = self._last - self._first
            target = max(0.0, min(1.0 - span, (event.y / h) - span / 2))
            self.command("moveto", target)

    def _on_drag(self, event):
        if self._drag_y is None or not self.command:
            return
        h = max(self.winfo_height(), 1)
        span = self._last - self._first
        target = max(0.0, min(1.0 - span, (event.y / h) - span / 2))
        self.command("moveto", target)

    def _on_release(self, _event):
        self._drag_y = None
        self._redraw()


class SlimHScrollbar(tk.Canvas):
    """Thanh cuộn ngang siêu mảnh 6px, tự động ẩn hoàn toàn khi nội dung vừa khung."""

    def __init__(self, parent, command=None, bg="#FAFCFF", height=6):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0)
        self.command = command
        self._first = 0.0
        self._last = 1.0
        self._drag_x = None
        self._hovered = False
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last):
        self._first = float(first)
        self._last = float(last)
        if self._first <= 0.001 and self._last >= 0.999:
            self.grid_remove()
        else:
            self.grid()
            self._redraw()

    def _set_hover(self, state):
        self._hovered = state
        self._redraw()

    def _redraw(self):
        self.delete("all")
        if self._first <= 0.001 and self._last >= 0.999:
            return
        w = max(self.winfo_width(), 20)
        h = max(self.winfo_height(), 6)
        x1 = int(self._first * w) + 2
        x2 = max(x1 + 28, int(self._last * w) - 2)
        color = "#94A3B8" if (self._hovered or self._drag_x is not None) else "#CBD5E1"
        _draw_rounded_rect(self, x1, 1, min(w - 2, x2), h - 1, r=3, fill=color, outline="")

    def _on_press(self, event):
        self._drag_x = event.x
        w = max(self.winfo_width(), 1)
        if self.command:
            span = self._last - self._first
            target = max(0.0, min(1.0 - span, (event.x / w) - span / 2))
            self.command("moveto", target)

    def _on_drag(self, event):
        if self._drag_x is None or not self.command:
            return
        w = max(self.winfo_width(), 1)
        span = self._last - self._first
        target = max(0.0, min(1.0 - span, (event.x / w) - span / 2))
        self.command("moveto", target)

    def _on_release(self, _event):
        self._drag_x = None
        self._redraw()


class FlatButton(tk.Button):
    """Nút phẳng cân đối, đệm rộng rãi để chữ luôn nằm gọn trong khung nút."""

    def __init__(self, parent, text, command=None, variant="primary", padx=13, pady=6, font_spec=None, **kwargs):
        styles = {
            "primary": (PALETTE["primary"], "#FFFFFF", PALETTE["primary_hover"]),
            "secondary": (PALETTE["primary_soft"], PALETTE["primary"], "#E0E7FF"),
            "ghost": ("#F1F5FB", PALETTE["text"], "#E2E8F0"),
            "muted": ("#F1F5F9", "#475569", "#E2E8F0"),
            "success": (PALETTE["success"], "#FFFFFF", "#059669"),
            "danger": (PALETTE["danger"], "#FFFFFF", "#DC2626"),
        }
        bg, fg, hover = styles.get(variant, styles["primary"])
        self._bg, self._fg, self._hover = bg, fg, hover
        self._disabled = False
        super().__init__(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            disabledforeground="#94A3B8",
            relief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            padx=padx,
            pady=pady,
            font=font_spec or (_pick_font_family(), 9, "bold"),
            **kwargs,
        )
        self.bind("<Enter>", lambda _e: None if self._disabled else self.configure(bg=self._hover))
        self.bind("<Leave>", lambda _e: None if self._disabled else self.configure(bg=self._bg))

    def set_disabled(self, disabled):
        self._disabled = bool(disabled)
        if self._disabled:
            self.configure(state="disabled", bg="#E2E8F0", fg="#94A3B8", cursor="arrow")
        else:
            self.configure(state="normal", bg=self._bg, fg=self._fg, cursor="hand2")


class Card(tk.Canvas):
    """Thẻ nội dung bo góc tròn đồng bộ trên nền Canvas."""

    def __init__(self, parent, padx=16, pady=14, radius=14, bg=None, outer_bg=None, border_color=None, **kwargs):
        self.card_bg = bg or PALETTE["surface"]
        self.outer_bg = outer_bg or PALETTE["bg"]
        self.border_color = border_color or PALETTE["border"]
        self.radius = radius
        self.padx = padx
        self.pady = pady
        super().__init__(parent, bg=self.outer_bg, highlightthickness=0, bd=0, **kwargs)
        self.body = tk.Frame(self, bg=self.card_bg)
        self._win_id = self.create_window(padx, pady, window=self.body, anchor="nw")
        self.bind("<Configure>", self._on_canvas_configure)
        self.body.bind("<Configure>", self._on_body_configure)

    def _on_body_configure(self, _event=None):
        req_w = self.body.winfo_reqwidth() + 2 * self.padx
        req_h = self.body.winfo_reqheight() + 2 * self.pady
        cur_w = int(self.cget("width") or 0)
        cur_h = int(self.cget("height") or 0)
        if abs(cur_w - req_w) > 2 or abs(cur_h - req_h) > 2:
            self.configure(width=req_w, height=req_h)

    def _on_canvas_configure(self, event):
        w = max(event.width, 32)
        h = max(event.height, 32)
        self.delete("card_bg")
        _draw_rounded_rect(
            self, 1, 1, w - 2, h - 2, r=self.radius,
            fill=self.card_bg, outline=self.border_color, width=1.2, tags="card_bg",
        )
        self.tag_lower("card_bg")
        self.coords(self._win_id, self.padx, self.pady)
        self.itemconfigure(
            self._win_id,
            width=max(10, w - 2 * self.padx),
            height=max(10, h - 2 * self.pady),
        )


class RoundedBox(tk.Canvas):
    """Khung con bo góc dùng cho từng mục checklist, thiết lập nhanh hoặc khung bảng."""

    def __init__(self, parent, bg_fill, outer_bg=None, border_color="", radius=10, padx=10, pady=7, cursor="", **kwargs):
        self.box_bg = bg_fill
        self.outer_bg = outer_bg or PALETTE["surface"]
        self.border_color = border_color
        self.radius = radius
        self.padx = padx
        self.pady = pady
        super().__init__(parent, bg=self.outer_bg, highlightthickness=0, bd=0, cursor=cursor, **kwargs)
        self.body = tk.Frame(self, bg=self.box_bg, cursor=cursor)
        self._win_id = self.create_window(padx, pady, window=self.body, anchor="nw")
        self.bind("<Configure>", self._on_canvas_configure)
        self.body.bind("<Configure>", self._on_body_configure)

    def _on_body_configure(self, _event=None):
        req_w = self.body.winfo_reqwidth() + 2 * self.padx
        req_h = self.body.winfo_reqheight() + 2 * self.pady
        cur_w = int(self.cget("width") or 0)
        cur_h = int(self.cget("height") or 0)
        if abs(cur_w - req_w) > 2 or abs(cur_h - req_h) > 2:
            self.configure(width=req_w, height=req_h)

    def _on_canvas_configure(self, event):
        w = max(event.width, 20)
        h = max(event.height, 20)
        self.delete("box_bg")
        _draw_rounded_rect(
            self, 1, 1, w - 2, h - 2, r=self.radius,
            fill=self.box_bg, outline=self.border_color or self.box_bg, width=1, tags="box_bg",
        )
        self.tag_lower("box_bg")
        self.coords(self._win_id, self.padx, self.pady)
        self.itemconfigure(
            self._win_id,
            width=max(8, w - 2 * self.padx),
            height=max(8, h - 2 * self.pady),
        )


class HeroBanner(tk.Canvas):
    """Thẻ Hero trạng thái xác thực: bo góc chuẩn, màu sắc các thành phần tự đồng bộ theo trạng thái."""

    THEMES = {
        "idle": {
            "c1": "#536FF7",
            "c2": "#7C5CFA",
            "track": "#8697FB",
            "ring_bg": "#9599FC",
            "kicker": "#E0E7FF",
            "sub": "#EDE9FE",
            "deco": "#8B98FC",
        },
        "safe": {
            "c1": "#0D9488",
            "c2": "#10B981",
            "track": "#5EEAD4",
            "ring_bg": "#6EE7B7",
            "kicker": "#CCFBF1",
            "sub": "#D1FAE5",
            "deco": "#34D399",
        },
        "danger": {
            "c1": "#E11D48",
            "c2": "#F97316",
            "track": "#FDA4AF",
            "ring_bg": "#FDBA74",
            "kicker": "#FFE4E6",
            "sub": "#FFEDD5",
            "deco": "#FB7185",
        },
    }

    def __init__(self, parent, font_family, height=132):
        super().__init__(parent, width=280, height=height, bg=PALETTE["bg"], highlightthickness=0, bd=0)
        self.font_family = font_family
        self._kicker = "TRẠNG THÁI XÁC THỰC"
        self._title = "Sẵn sàng chốt phiên COD"
        self._meta_line = ""
        self._pct = 0
        self._pct_label = "chưa mở"
        self._mode = "idle"
        self.bind("<Configure>", lambda _e: self.redraw())

    def update_state(self, kicker, title, meta_line, pct, pct_label, mode="idle"):
        self._kicker = kicker
        self._title = title
        self._meta_line = meta_line
        self._pct = max(0, min(100, int(pct)))
        self._pct_label = pct_label
        self._mode = mode if mode in self.THEMES else "idle"
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 280)
        h = max(self.winfo_height(), 126)
        r = 14
        theme = self.THEMES[self._mode]

        steps = 44
        c1, c2 = theme["c1"], theme["c2"]
        strip_w = w / steps
        for i in range(steps):
            x1 = int(i * strip_w)
            x2 = int((i + 1) * strip_w) + 1
            col = _lerp_color(c1, c2, i / max(1, steps - 1))
            self.create_rectangle(x1, 0, x2, h, fill=col, outline="")

        _mask_rounded_corners(self, w, h, r, PALETTE["bg"])
        self.create_oval(w - 175, -45, w - 25, 105, fill="", outline=theme["deco"], width=1)

        pad_x = 20
        self.create_text(
            pad_x, 22, anchor="nw", text=self._kicker,
            fill=theme["kicker"], font=(self.font_family, 8, "bold"),
        )
        self.create_text(
            pad_x, 42, anchor="nw", text=self._title,
            fill="#FFFFFF", font=(self.font_family, 15, "bold"),
        )
        if self._meta_line:
            self.create_text(
                pad_x, 72, anchor="nw", text=self._meta_line,
                fill=theme["sub"], font=(self.font_family, 9, "bold"),
            )

        bar_x1 = pad_x
        bar_x2 = max(bar_x1 + 90, w - 138)
        bar_y1, bar_y2 = h - 25, h - 17
        _draw_rounded_rect(self, bar_x1, bar_y1, bar_x2, bar_y2, r=4, fill=theme["track"], outline="")
        fill_w = int((bar_x2 - bar_x1) * (self._pct / 100.0))
        if fill_w >= 8:
            _draw_rounded_rect(self, bar_x1, bar_y1, bar_x1 + fill_w, bar_y2, r=4, fill="#FFFFFF", outline="")

        cx, cy, radius, ring_w = w - 66, h // 2, 40, 8
        self.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            outline=theme["ring_bg"], width=ring_w,
        )
        if self._pct > 0:
            self.create_arc(
                cx - radius, cy - radius, cx + radius, cy + radius,
                start=90, extent=-(self._pct / 100.0) * 359.9,
                style="arc", outline="#FFFFFF", width=ring_w,
            )
        self.create_text(cx, cy - 7, text=f"{self._pct}%", fill="#FFFFFF", font=(self.font_family, 12, "bold"))
        self.create_text(cx, cy + 11, text=self._pct_label, fill=theme["kicker"], font=(self.font_family, 8))


class KpiCard(Card):
    """Thẻ chỉ số KPI bo góc có badge icon bo tròn màu pastel."""

    def __init__(self, parent, font_family, icon, icon_bg, icon_fg, title, value="0", subtext="—", sub_color=None):
        super().__init__(parent, padx=14, pady=12, radius=14)
        self.font_family = font_family
        top = tk.Frame(self.body, bg=PALETTE["surface"])
        top.pack(fill="x")

        badge_cv = tk.Canvas(top, width=32, height=32, bg=PALETTE["surface"], highlightthickness=0, bd=0)
        badge_cv.pack(side="left")
        _draw_rounded_rect(badge_cv, 1, 1, 31, 31, r=9, fill=icon_bg, outline="")
        badge_cv.create_text(16, 16, text=icon, fill=icon_fg, font=(font_family, 10, "bold"))

        self.val_lbl = tk.Label(top, text=value, bg=PALETTE["surface"], fg=PALETTE["text"], font=(font_family, 15, "bold"), anchor="e")
        self.val_lbl.pack(side="right")

        tk.Label(self.body, text=title, bg=PALETTE["surface"], fg=PALETTE["text"], font=(font_family, 9, "bold"), anchor="w").pack(fill="x", pady=(12, 2))
        self.sub_lbl = tk.Label(self.body, text=subtext, bg=PALETTE["surface"], fg=sub_color or PALETTE["text_muted"], font=(font_family, 8), anchor="w")
        self.sub_lbl.pack(fill="x")

    def set_data(self, value, subtext, sub_color=None):
        text = str(value)
        n = len(text)
        size = 15 if n <= 7 else (13 if n <= 11 else (12 if n <= 14 else 10))
        self.val_lbl.configure(text=text, font=(self.font_family, size, "bold"))
        self.sub_lbl.configure(text=subtext, fg=sub_color or PALETTE["text_muted"])


class SidebarNavItem(tk.Canvas):
    """Mục điều hướng trên sidebar: đặt width nhỏ cố định để không ngăn sidebar thu gọn."""

    def __init__(self, parent, font_family, icon, label, command):
        super().__init__(
            parent, width=44, height=38, bg=PALETTE["sidebar_bg"],
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.font_family = font_family
        self.icon = icon
        self.label = label
        self.command = command
        self.active = False
        self.hovered = False
        self.collapsed = False
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", lambda _e: self.command())

    def set_active(self, active):
        self.active = bool(active)
        self.redraw()

    def set_collapsed(self, collapsed):
        self.collapsed = bool(collapsed)
        self.redraw()

    def _on_enter(self, _e):
        self.hovered = True
        self.redraw()

    def _on_leave(self, _e):
        self.hovered = False
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 44)
        h = max(self.winfo_height(), 36)
        if self.active:
            _draw_rounded_rect(self, 2, 2, w - 2, h - 2, r=10, fill=PALETTE["sidebar_active"], outline="")
            fg, weight = PALETTE["sidebar_text_active"], "bold"
        elif self.hovered:
            _draw_rounded_rect(self, 2, 2, w - 2, h - 2, r=10, fill=PALETTE["sidebar_hover"], outline="")
            fg, weight = "#E2E8F0", "normal"
        else:
            fg, weight = PALETTE["sidebar_text"], "normal"

        if self.collapsed:
            self.create_text(w // 2, h // 2, anchor="center", text=self.icon, fill=fg, font=(self.font_family, 12))
        else:
            self.create_text(14, h // 2, anchor="w", text=self.icon, fill=fg, font=(self.font_family, 11))
            self.create_text(38, h // 2, anchor="w", text=self.label, fill=fg, font=(self.font_family, 9, weight))


class MerkleTreeCanvas(tk.Canvas):
    """Sơ đồ cây Merkle vẽ theo chiều ngang (Lá bên trái -> Merkle Root bên phải), hỗ trợ cuộn và kéo."""

    def __init__(self, parent, font_family, on_select_leaf=None):
        super().__init__(parent, width=320, height=240, bg="#FAFCFF", highlightthickness=0, bd=0, cursor="")
        self.font_family = font_family
        self.on_select_leaf = on_select_leaf
        self._tree = None
        self._selected_leaf = 0
        self._leaf_boxes = []
        self._press_pos = None
        self._dragged = False
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self.configure(cursor=""))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Shift-MouseWheel>", self._on_shift_wheel)

    def _on_motion(self, event):
        cx = self.canvasx(event.x)
        cy = self.canvasy(event.y)
        over_leaf = any(x1 <= cx <= x2 and y1 <= cy <= y2 for _idx, (x1, y1, x2, y2) in self._leaf_boxes)
        self.configure(cursor="hand2" if over_leaf else "")

    def set_tree(self, tree_data, selected_leaf=0):
        self._tree = tree_data
        self._selected_leaf = selected_leaf
        self.xview_moveto(0.0)
        self.yview_moveto(0.0)
        self.redraw()

    def _on_press(self, event):
        self._press_pos = (event.x, event.y)
        self._dragged = False
        self.scan_mark(event.x, event.y)

    def _on_drag(self, event):
        if self._press_pos is None:
            return
        dx = abs(event.x - self._press_pos[0])
        dy = abs(event.y - self._press_pos[1])
        if dx > 4 or dy > 4:
            self._dragged = True
            self.scan_dragto(event.x, event.y, gain=1)

    def _on_release(self, event):
        if not self._dragged:
            cx = self.canvasx(event.x)
            cy = self.canvasy(event.y)
            for idx, (x1, y1, x2, y2) in self._leaf_boxes:
                if x1 <= cx <= x2 and y1 <= cy <= y2:
                    self._selected_leaf = idx
                    self.redraw()
                    if self.on_select_leaf:
                        self.on_select_leaf(idx)
                    break
        self._press_pos = None
        self._dragged = False

    def _on_wheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.yview_scroll(delta, "units")

    def _on_shift_wheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.xview_scroll(delta, "units")

    def redraw(self):
        self.delete("all")
        self._leaf_boxes = []
        view_w = max(self.winfo_width(), 520)
        view_h = max(self.winfo_height(), 240)

        if not self._tree:
            self.configure(scrollregion=(0, 0, view_w, view_h))
            self.create_text(
                view_w // 2, view_h // 2,
                text="Mở hoặc chốt một phiên hợp lệ để xem sơ đồ Cây Merkle tương tác.",
                fill=PALETTE["text_muted"], font=(self.font_family, 10),
            )
            return

        levels = self._tree["levels"]
        labels = self._tree["labels"]
        num_levels = len(levels)
        leaf_count = len(levels[0])
        sel = max(0, min(self._selected_leaf, len(labels) - 1))

        path_nodes, sibling_nodes = set(), set()
        pos = sel
        for lvl_idx in range(num_levels):
            path_nodes.add((lvl_idx, pos))
            if lvl_idx < num_levels - 1:
                sib = pos ^ 1
                if sib >= len(levels[lvl_idx]):
                    sib = pos
                sibling_nodes.add((lvl_idx, sib))
                pos //= 2

        node_w = 144
        node_h = 38
        pad_x = 28
        pad_y = 20
        min_col_step = node_w + 56
        min_row_step = node_h + 18

        # Tính kích thước tổng thể theo chiều ngang (có thể cuộn nếu cây sâu hoặc nhiều lá)
        if num_levels > 1:
            col_step = max(min_col_step, int((view_w - 2 * pad_x - node_w) / (num_levels - 1)))
        else:
            col_step = min_col_step
        total_w = max(view_w, 2 * pad_x + node_w + max(0, num_levels - 1) * col_step)

        has_odd_leaf = leaf_count > 1 and leaf_count % 2 == 1
        leaf_slots = leaf_count + (1 if has_odd_leaf else 0)
        row_step = max(min_row_step, int((view_h - 2 * pad_y) / max(leaf_slots, 1)))
        total_h = max(view_h, 2 * pad_y + leaf_slots * row_step)

        # Tính tọa độ từng nút: Lá ở cột trái (lvl 0), Merkle Root ở cột phải (lvl cuối)
        # Nếu tầng có số nút lẻ (> 1 nút), nút cuối được nhân đôi sang một nút bóng nét đứt
        coords = {}
        ghost_coords = {}
        start_y = (total_h - leaf_slots * row_step) / 2.0 + row_step / 2.0
        for i in range(leaf_count):
            coords[(0, i)] = (pad_x + node_w // 2, int(start_y + i * row_step))

        for lvl_idx in range(1, num_levels):
            x = pad_x + node_w // 2 + lvl_idx * col_step
            prev_len = len(levels[lvl_idx - 1])
            for node_idx in range(len(levels[lvl_idx])):
                c1 = node_idx * 2
                c2 = c1 + 1
                if c2 < prev_len:
                    y = (coords[(lvl_idx - 1, c1)][1] + coords[(lvl_idx - 1, c2)][1]) // 2
                else:
                    cx1, cy1 = coords[(lvl_idx - 1, c1)]
                    gy = cy1 + row_step
                    ghost_coords[(lvl_idx - 1, c1)] = (cx1, gy)
                    y = (cy1 + gy) // 2
                coords[(lvl_idx, node_idx)] = (x, y)

        max_y = max([y for _x, y in list(coords.values()) + list(ghost_coords.values())] or [view_h // 2])
        total_h = max(total_h, max_y + pad_y + node_h // 2)
        self.configure(scrollregion=(0, 0, total_w, total_h))

        # Vẽ nhánh nối cong mượt từ cạnh phải nút con -> cạnh trái nút cha
        for lvl_idx in range(num_levels - 1):
            for i in range(len(levels[lvl_idx])):
                x1, y1 = coords[(lvl_idx, i)]
                x2, y2 = coords[(lvl_idx + 1, i // 2)]
                sx, ex = x1 + node_w // 2, x2 - node_w // 2
                mid_x = (sx + ex) // 2
                color = PALETTE["primary"] if (lvl_idx, i) in path_nodes else (
                    PALETTE["warning"] if (lvl_idx, i) in sibling_nodes else "#CBD5E1"
                )
                width = 2.2 if (lvl_idx, i) in path_nodes or (lvl_idx, i) in sibling_nodes else 1.2
                self.create_line(sx, y1, mid_x, y1, mid_x, y2, ex, y2, fill=color, width=width, smooth=True)

            if (lvl_idx, len(levels[lvl_idx]) - 1) in ghost_coords:
                gi = len(levels[lvl_idx]) - 1
                gx, gy = ghost_coords[(lvl_idx, gi)]
                px, py = coords[(lvl_idx + 1, gi // 2)]
                sx, ex = gx + node_w // 2, px - node_w // 2
                mid_x = (sx + ex) // 2
                gcol = PALETTE["warning"] if (lvl_idx, gi) in sibling_nodes else "#94A3B8"
                self.create_line(sx, gy, mid_x, gy, mid_x, py, ex, py, fill=gcol, width=1.6, dash=(4, 3), smooth=True)

        # Vẽ các nút bo góc
        for lvl_idx, lvl in enumerate(levels):
            for i, digest_hex in enumerate(lvl):
                x, y = coords[(lvl_idx, i)]
                x1, y1, x2, y2 = x - node_w // 2, y - node_h // 2, x + node_w // 2, y + node_h // 2
                if lvl_idx == 0 and i == sel:
                    fill, outline, fg = PALETTE["primary"], PALETTE["primary_hover"], "#FFFFFF"
                elif (lvl_idx, i) in path_nodes:
                    fill, outline, fg = PALETTE["success_soft"], PALETTE["success"], PALETTE["success_dark"]
                elif (lvl_idx, i) in sibling_nodes:
                    fill, outline, fg = PALETTE["warning_soft"], PALETTE["warning"], PALETTE["warning_dark"]
                else:
                    fill, outline, fg = "#FFFFFF", "#CBD5E1", PALETTE["text"]

                _draw_rounded_rect(self, x1, y1, x2, y2, r=10, fill=fill, outline=outline, width=1.5)
                top_txt = "MERKLE ROOT" if lvl_idx == num_levels - 1 else (f"L{i}: {labels[i]}" if lvl_idx == 0 else f"Nút T{lvl_idx}.{i}")
                self.create_text(x, y - 7, text=top_txt, fill=fg, font=(self.font_family, 8, "bold"))
                self.create_text(x, y + 8, text=digest_hex[:11] + "…", fill=fg, font=("Consolas", 8))
                if lvl_idx == 0:
                    self._leaf_boxes.append((i, (x1, y1, x2, y2)))

                if (lvl_idx, i) in ghost_coords:
                    gx, gy = ghost_coords[(lvl_idx, i)]
                    gx1, gy1, gx2, gy2 = gx - node_w // 2, gy - node_h // 2, gx + node_w // 2, gy + node_h // 2
                    is_sib = (lvl_idx, i) in sibling_nodes
                    gfill = PALETTE["warning_soft"] if is_sib else "#F8FAFC"
                    gout = PALETTE["warning"] if is_sib else "#94A3B8"
                    gfg = PALETTE["warning_dark"] if is_sib else PALETTE["text_muted"]
                    _draw_rounded_rect(self, gx1, gy1, gx2, gy2, r=10, fill=gfill, outline=gout, width=1.4, dash=(4, 3))
                    base_lbl = f"L{i}" if lvl_idx == 0 else f"T{lvl_idx}.{i}"
                    self.create_text(gx, gy - 7, text=f"{base_lbl} (nhân đôi)", fill=gfg, font=(self.font_family, 8, "bold"))
                    self.create_text(gx, gy + 8, text=digest_hex[:11] + "…", fill=gfg, font=("Consolas", 8))


class EfficiencyChartCanvas(tk.Canvas):
    """Biểu đồ đường (Line Chart) cân đối cho mục Thời gian thực thi các phiên."""

    def __init__(self, parent, font_family):
        super().__init__(parent, width=320, height=215, bg="#FAFCFF", highlightthickness=0, bd=0)
        self.font_family = font_family
        self._rows = []
        self.bind("<Configure>", lambda _e: self.redraw())

    def set_rows(self, rows):
        self._rows = list(rows or [])
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 360)
        h = max(self.winfo_height(), 195)
        _draw_rounded_rect(self, 1, 1, w - 2, h - 2, r=12, fill="#FAFCFF", outline=PALETTE["border"])

        if not self._rows:
            self.create_text(
                w // 2, h // 2,
                text="Chưa có dữ liệu đo thời gian thực thi.\nHãy chốt hoặc nạp các file phiên (.JSON) rồi bấm 'Đo & Cập nhật biểu đồ'.",
                fill=PALETTE["text_muted"], font=(self.font_family, 9), justify="center",
            )
            return

        # Chú giải (Legend) cho 3 đường đo thực tế trên từng phiên
        series = (
            ("project_ms", "#10B981", "AES+RSA + Merkle"),
            ("aes_rsa_ms", "#3B82F6", "AES+RSA"),
            ("twofish_elgamal_ms", "#F97316", "Twofish+ElGamal"),
        )
        slot_w = (w - 32) / len(series)
        for idx, (_key, color, label) in enumerate(series):
            lx = int(18 + idx * slot_w)
            self.create_oval(lx, 11, lx + 9, 20, fill=color, outline="")
            self.create_text(lx + 14, 15, anchor="w", text=label, fill=PALETTE["text"], font=(self.font_family, 8, "bold"))

        pad_l, pad_r, pad_t, pad_b = 44, 20, 36, 30
        plot_w = max(120, w - pad_l - pad_r)
        plot_h = max(80, h - pad_t - pad_b)

        all_vals = [
            r[key]
            for r in self._rows
            for key, _color, _label in series
            if r.get(key) is not None
        ]
        max_y = max(5.0, math.ceil(max(all_vals) / 5.0) * 5.0) if all_vals else 5.0

        for step in range(6):
            val = max_y * (step / 5.0)
            y = pad_t + plot_h - int((step / 5.0) * plot_h)
            self.create_line(pad_l, y, w - pad_r, y, fill="#E2E8F0", width=1)
            self.create_text(pad_l - 6, y, anchor="e", text=f"{val:.0f}", fill=PALETTE["text_muted"], font=(self.font_family, 8))

        n = len(self._rows)

        def _pt(i, val):
            x = pad_l + int((i / max(1, n - 1)) * plot_w) if n > 1 else pad_l + plot_w // 2
            y = pad_t + plot_h - int((min(val, max_y) / max_y) * plot_h)
            return x, y

        for i, r in enumerate(self._rows):
            x, _ = _pt(i, 0)
            self.create_text(x, pad_t + plot_h + 13, text=f"v{r['block_count']}", fill=PALETTE["text_muted"], font=(self.font_family, 8))

        for key, color, _label in series:
            pts = [_pt(i, r[key]) for i, r in enumerate(self._rows) if r.get(key) is not None]
            for i in range(len(pts) - 1):
                self.create_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], fill=color, width=2.2)
            for x, y in pts:
                self.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="#FFFFFF", width=1)


class App(tk.Tk):
    def __init__(self):
        _enable_dpi_awareness()
        super().__init__()
        self.font_family = _pick_font_family()
        self.title("CODFlow — Mô phỏng Đối soát COD Bảo mật Lai")
        self.geometry("1240x780")
        self.minsize(1000, 660)
        self.configure(bg=PALETTE["bg"])

        # Biến trạng thái tương thích hoàn toàn với HeadlessApp trong tests/test_gui.py
        self.key_dir = tk.StringVar()
        self.csv_path = tk.StringVar()
        self.session_id = tk.StringVar(value="DS001")
        self.shop_id = tk.StringVar(value="SHOP001")
        self.fee = tk.StringVar(value="75000")
        self.amount = tk.StringVar(value="225000")
        self.status = tk.StringVar(value="Chọn thư mục khóa và dữ liệu CSV để bắt đầu.")
        self.info = tk.StringVar(value="Chưa mở phiên nào.")

        # Biến cho khung Chỉnh sửa dòng (Sửa / Thêm / Xóa dòng -> Chốt phiên)
        self.copy_tid = tk.StringVar(value="")
        self.copy_cod = tk.StringVar(value="300000")

        self.search_query = tk.StringVar()
        self.status_filter = tk.StringVar(value="all")
        self.edit_mode = tk.StringVar(value="edit")
        self.selected_row_var = tk.StringVar(value="Chọn dòng trong bảng để sửa hoặc xóa.")

        self.package = self.opened = self.edited = None
        self.previous_package = self.previous_opened = None
        self.csv_preview_rows = []

        # Lưu chuỗi các version đã tạo / đã mở: {version_int: {"package": pkg, "opened": opened, "elapsed_ms": ms, "benchmarks": dict}}
        self.version_history = {}
        self._last_folder = None
        self._tampered_version = None
        self._tampered_records = None
        self._elgamal_private, self._elgamal_public = twofish_elgamal.generate_keypair()

        self.sidebar_collapsed = False
        self._active_page = "dashboard"
        self._pages = {}
        self._nav_items = {}
        self._filter_buttons = {}
        self._edit_mode_buttons = {}
        self._ui_ready = False

        self.build()
        self._ui_ready = True
        self._refresh_ui()

    # ------------------------------------------------------------------
    # XÂY DỰNG BỐ CỤC CHÍNH (SIDEBAR ĐÓNG/MỞ THỰC SỰ + CÁC KHUNG BO GÓC)
    # ------------------------------------------------------------------
    def build(self):
        self._configure_ttk_styles()

        self.root_wrap = tk.Frame(self, bg=PALETTE["bg"])
        self.root_wrap.pack(fill="both", expand=True)
        self.root_wrap.columnconfigure(0, weight=0)
        self.root_wrap.columnconfigure(1, weight=1)
        self.root_wrap.rowconfigure(0, weight=1)

        self._build_sidebar(self.root_wrap)

        right_col = tk.Frame(self.root_wrap, bg=PALETTE["bg"])
        right_col.grid(row=0, column=1, sticky="nsew")
        right_col.columnconfigure(0, weight=1)
        right_col.rowconfigure(1, weight=1)

        self._build_topbar(right_col)

        self.page_container = tk.Frame(right_col, bg=PALETTE["bg"])
        self.page_container.grid(row=1, column=0, sticky="nsew", padx=18, pady=(10, 16))
        self.page_container.columnconfigure(0, weight=1)
        self.page_container.rowconfigure(0, weight=1)

        self._pages["dashboard"] = self._build_dashboard_page(self.page_container)
        self._pages["keys_data"] = self._build_keys_data_page(self.page_container)
        self._pages["tamper_lab"] = self._build_tamper_lab_page(self.page_container)
        self._pages["merkle_chain"] = self._build_merkle_page(self.page_container)
        self._pages["paper_exp"] = self._build_paper_exp_page(self.page_container)

        self.switch_page("dashboard")

    def _configure_ttk_styles(self):
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            try:
                font.nametofont(name).configure(family=self.font_family, size=10)
            except Exception:
                pass
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Modern.Treeview",
            background="#FFFFFF",
            fieldbackground="#FFFFFF",
            foreground=PALETTE["text"],
            rowheight=35,
            borderwidth=0,
            relief="flat",
            font=(self.font_family, 10),
        )
        style.configure(
            "Modern.Treeview.Heading",
            background="#F6F9FE",
            foreground=PALETTE["text_muted"],
            relief="flat",
            borderwidth=0,
            padding=(10, 8),
            font=(self.font_family, 9, "bold"),
        )
        style.map(
            "Modern.Treeview",
            background=[("selected", "#EEF2FF")],
            foreground=[("selected", PALETTE["text"])],
        )
        style.layout("Modern.Treeview", [("Modern.Treeview.treearea", {"sticky": "nswe"})])
        style.configure("TEntry", padding=(8, 5), fieldbackground="#FFFFFF", bordercolor=PALETTE["border"])

    def _build_sidebar(self, parent):
        self.sidebar = tk.Frame(parent, bg=PALETTE["sidebar_bg"], width=SIDEBAR_EXPANDED_W)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.pack_propagate(False)
        self.sidebar.grid_propagate(False)

        self.brand_frame = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"])
        self.brand_frame.pack(fill="x", padx=12, pady=(18, 16))

        self.logo_cv = tk.Canvas(
            self.brand_frame, width=28, height=28,
            bg=PALETTE["sidebar_bg"], highlightthickness=0, cursor="hand2",
        )
        self.logo_cv.pack(side="left")
        self.logo_cv.create_oval(2, 2, 26, 26, fill="#5570F7", outline="#8CA0FF", width=2)
        self.logo_cv.create_oval(10, 10, 18, 18, fill="#FFFFFF", outline="")
        self.logo_cv.bind("<Button-1>", lambda _e: self.toggle_sidebar())

        self.brand_lbl = tk.Label(
            self.brand_frame, text="CODFlow", bg=PALETTE["sidebar_bg"], fg="#FFFFFF",
            font=(self.font_family, 13, "bold"), cursor="hand2",
        )
        self.brand_lbl.pack(side="left", padx=(10, 0))
        self.brand_lbl.bind("<Button-1>", lambda _e: self.toggle_sidebar())

        self.nav_frame = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"])
        self.nav_frame.pack(fill="x", padx=8)
        items = (
            ("dashboard", "⊞", "Tổng quan"),
            ("keys_data", "🔑", "Khóa & CSV"),
            ("tamper_lab", "🧪", "Thử tấn công"),
            ("merkle_chain", "🌳", "Merkle & Diff"),
            ("paper_exp", "📈", "Thực nghiệm báo"),
        )
        for key_id, icon, label in items:
            btn = SidebarNavItem(self.nav_frame, self.font_family, icon, label, lambda k=key_id: self.switch_page(k))
            btn.pack(fill="x", pady=3)
            self._nav_items[key_id] = btn

        spacer = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"])
        spacer.pack(fill="both", expand=True)

        self.sidebar_summary_cv = tk.Canvas(
            self.sidebar, width=140, height=114,
            bg=PALETTE["sidebar_bg"], highlightthickness=0,
        )
        self.sidebar_summary_cv.pack(fill="x", padx=10, pady=(8, 14))
        self.sidebar_summary_cv.bind("<Configure>", lambda _e: self._draw_sidebar_summary())

    def toggle_sidebar(self):
        """Thu gọn sidebar về 60px (mở rộng panel chính) hoặc mở lại 176px."""
        self.sidebar_collapsed = not self.sidebar_collapsed
        target_w = SIDEBAR_COLLAPSED_W if self.sidebar_collapsed else SIDEBAR_EXPANDED_W
        self.sidebar.configure(width=target_w)
        self.root_wrap.columnconfigure(0, minsize=target_w)

        if self.sidebar_collapsed:
            self.brand_lbl.pack_forget()
            self.sidebar_summary_cv.pack_forget()
            self.brand_frame.pack_configure(padx=16)
        else:
            self.brand_frame.pack_configure(padx=12)
            self.brand_lbl.pack(side="left", padx=(10, 0))
            self.sidebar_summary_cv.pack(fill="x", padx=10, pady=(8, 14))

        for nav in self._nav_items.values():
            nav.set_collapsed(self.sidebar_collapsed)
        if not self.sidebar_collapsed:
            self.after_idle(self._draw_sidebar_summary)

    def _draw_sidebar_summary(self):
        cv = getattr(self, "sidebar_summary_cv", None)
        if not cv or self.sidebar_collapsed:
            return
        cv.delete("all")
        w = max(cv.winfo_width(), 140)
        h = max(cv.winfo_height(), 110)
        _draw_rounded_rect(cv, 2, 2, w - 2, h - 2, r=12, fill=PALETTE["sidebar_card"], outline="#2F4173")

        records, checks = self._current_records_and_checks()
        summary = helpers.summarize_records(records, checks)
        if self.opened:
            meta = self.opened["metadata"]
            big = f"{summary['total_count']} vận đơn"
            latest_ver = max(self.version_history.keys()) if self.version_history else meta["version"]
            if meta["version"] < latest_ver:
                sub = f"{meta['session_id']} · v{meta['version']}/v{latest_ver} (cũ)"
            else:
                sub = f"{meta['session_id']} · v{meta['version']} ({len(self.version_history)} ver)"
            pct = summary["valid_pct"]
            foot = f"{pct}% hợp lệ"
            bar_color = "#34D399" if summary["invalid_count"] == 0 else "#F87171"
        else:
            big = "Chưa mở"
            sub = f"{self.session_id.get() or 'DS001'}"
            pct = 0
            foot = "Chốt / mở phiên"
            bar_color = "#38BDF8"

        cv.create_text(12, 12, anchor="nw", text="PHIÊN HIỆN TẠI", fill="#8DA4D6", font=(self.font_family, 7, "bold"))
        cv.create_text(12, 28, anchor="nw", text=big, fill="#FFFFFF", font=(self.font_family, 13, "bold"))
        cv.create_text(12, 54, anchor="nw", text=sub, fill="#A9B8D9", font=(self.font_family, 8))

        bx1, bx2, by1, by2 = 12, w - 12, 74, 81
        _draw_rounded_rect(cv, bx1, by1, bx2, by2, r=3, fill="#172242", outline="")
        fill_w = int((bx2 - bx1) * (pct / 100.0))
        if fill_w >= 6:
            _draw_rounded_rect(cv, bx1, by1, bx1 + fill_w, by2, r=3, fill=bar_color, outline="")

        cv.create_text(12, 88, anchor="nw", text=foot, fill="#CBD5E1", font=(self.font_family, 8))

    def _build_topbar(self, parent):
        """Thanh tiêu đề tối giản: bỏ nút menu và thanh tìm kiếm dư thừa."""
        bar_card = Card(parent, padx=18, pady=10, radius=14, height=60)
        bar_card.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 4))

        bar = bar_card.body
        self.page_title_lbl = tk.Label(
            bar, text="Tổng quan đối soát", bg=PALETTE["surface"], fg=PALETTE["text"],
            font=(self.font_family, 14, "bold"),
        )
        self.page_title_lbl.pack(side="left")

        right_actions = tk.Frame(bar, bg=PALETTE["surface"])
        right_actions.pack(side="right")

        self.pill_wrap = tk.Frame(right_actions, bg=PALETTE["surface"])
        self.pill_wrap.pack(side="left", padx=(0, 8))

        self.session_pill = tk.Label(
            self.pill_wrap, text="Chưa mở phiên", bg=PALETTE["primary_soft"], fg=PALETTE["primary"],
            font=(self.font_family, 9, "bold"), padx=12, pady=6,
        )
        self.session_pill.pack(side="left")

        self.latest_ver_btn = FlatButton(
            self.pill_wrap, "Về bản mới nhất", command=self.guard(self.go_to_latest_version),
            variant="secondary", padx=10, pady=5,
        )

        FlatButton(right_actions, "Chốt phiên", command=self.guard(self.commit_session), variant="primary", padx=14, pady=6).pack(side="left", padx=(0, 6))
        FlatButton(right_actions, "Mở phiên", command=self.guard(self.open_package), variant="ghost", padx=14, pady=6).pack(side="left", padx=(0, 6))
        FlatButton(right_actions, "Trợ giúp", command=self.help, variant="secondary", padx=12, pady=6).pack(side="left")

    # ------------------------------------------------------------------
    # TRANG 1: TỔNG QUAN (DASHBOARD + SỬA / THÊM / XÓA DÒNG LƯU VERSION MỚI)
    # ------------------------------------------------------------------
    def _build_dashboard_page(self, parent):
        page = tk.Frame(parent, bg=PALETTE["bg"])
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)

        # Hàng 1: Hero Banner + 4 thẻ KPI
        top_row = tk.Frame(page, bg=PALETTE["bg"])
        top_row.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        top_row.columnconfigure(0, weight=5, uniform="top")
        top_row.columnconfigure(1, weight=8, uniform="top")

        self.hero_banner = HeroBanner(top_row, self.font_family, height=132)
        self.hero_banner.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        kpi_grid = tk.Frame(top_row, bg=PALETTE["bg"])
        kpi_grid.grid(row=0, column=1, sticky="nsew")
        for c in range(4):
            kpi_grid.columnconfigure(c, weight=1, uniform="kpi")
        kpi_grid.rowconfigure(0, weight=1)

        self.kpi_count = KpiCard(kpi_grid, self.font_family, "#", PALETTE["primary_soft"], PALETTE["primary"], "Tổng vận đơn", "0", "Chưa có dữ liệu")
        self.kpi_count.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.kpi_cod = KpiCard(kpi_grid, self.font_family, "₫", PALETTE["info_soft"], PALETTE["info"], "Tổng tiền COD", "0 đ", "0 đ")
        self.kpi_cod.grid(row=0, column=1, sticky="nsew", padx=(0, 10))
        self.kpi_fee = KpiCard(kpi_grid, self.font_family, "%", PALETTE["warning_soft"], PALETTE["warning"], "Phí vận chuyển", "0 đ", "0% COD")
        self.kpi_fee.grid(row=0, column=2, sticky="nsew", padx=(0, 10))
        self.kpi_shop = KpiCard(kpi_grid, self.font_family, "✓", PALETTE["pink_soft"], PALETTE["pink"], "Shop thực nhận", "0 đ", "0% COD")
        self.kpi_shop.grid(row=0, column=3, sticky="nsew")

        # Hàng 2: Cột trái (Bảng vận đơn + Chỉnh sửa dòng bên dưới) | Cột phải (Kết quả xác thực + Thiết lập nhanh)
        main_grid = tk.Frame(page, bg=PALETTE["bg"])
        main_grid.grid(row=1, column=0, sticky="nsew")
        main_grid.columnconfigure(0, weight=13, uniform="main")
        main_grid.columnconfigure(1, weight=7, uniform="main")
        main_grid.rowconfigure(0, weight=1)

        left_stack = tk.Frame(main_grid, bg=PALETTE["bg"])
        left_stack.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left_stack.columnconfigure(0, weight=1)
        left_stack.rowconfigure(0, weight=1)
        left_stack.rowconfigure(1, weight=0)

        # Thẻ bảng đối soát
        table_card = Card(left_stack, padx=16, pady=12, radius=14)
        table_card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        table_card.body.columnconfigure(0, weight=1)
        table_card.body.rowconfigure(1, weight=1)

        hdr = tk.Frame(table_card.body, bg=PALETTE["surface"])
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        title_col = tk.Frame(hdr, bg=PALETTE["surface"])
        title_col.pack(side="left")
        tk.Label(title_col, text="Danh sách vận đơn đối soát", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 11, "bold")).pack(anchor="w")
        tk.Label(title_col, textvariable=self.info, bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).pack(anchor="w")

        tools_right = tk.Frame(hdr, bg=PALETTE["surface"])
        tools_right.pack(side="right")

        filter_bar = tk.Frame(tools_right, bg=PALETTE["surface"])
        filter_bar.pack(side="left")
        for fid, flabel in (("all", "Tất cả"), ("valid", "Đúng"), ("invalid", "Lệch")):
            b = tk.Button(
                filter_bar, text=flabel, relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                padx=10, pady=5, font=(self.font_family, 9, "bold"),
                command=lambda k=fid: self._set_status_filter(k),
            )
            b.pack(side="left", padx=2)
            self._filter_buttons[fid] = b

        tk.Frame(tools_right, bg=PALETTE["border"], width=1, height=22).pack(side="left", padx=8)

        tbl_actions = tk.Frame(tools_right, bg=PALETTE["surface"])
        tbl_actions.pack(side="left")
        FlatButton(tbl_actions, "Lưu CSV", command=self.guard(self.export_decrypted_csv), variant="ghost", padx=11, pady=5).pack(side="left", padx=(0, 5))
        FlatButton(tbl_actions, "Chi tiết", command=self.details, variant="secondary", padx=11, pady=5).pack(side="left")

        tbl_box = RoundedBox(
            table_card.body, bg_fill="#FFFFFF", outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=6, pady=6,
        )
        tbl_box.grid(row=1, column=0, sticky="nsew")
        tbl_box.body.columnconfigure(0, weight=1)
        tbl_box.body.rowconfigure(0, weight=1)

        columns = ("tracking", "cod", "fee", "amount", "result")
        self.table = ttk.Treeview(tbl_box.body, columns=columns, show="headings", selectmode="browse", style="Modern.Treeview")
        for col, title, width, anchor in (
            ("tracking", "Vận đơn", 105, "w"), ("cod", "COD (đ)", 115, "e"),
            ("fee", "Phí ship (đ)", 105, "e"), ("amount", "Shop nhận (đ)", 120, "e"),
            ("result", "Số liệu", 100, "center"),
        ):
            self.table.heading(col, text=title, anchor=anchor)
            self.table.column(col, width=width, minwidth=80, anchor=anchor, stretch=True)

        self.table.tag_configure("valid", foreground=PALETTE["success_dark"], background="#FFFFFF")
        self.table.tag_configure("valid_alt", foreground=PALETTE["success_dark"], background="#F9FBFF")
        self.table.tag_configure("invalid", foreground=PALETTE["danger_dark"], background="#FFF5F5")
        self.table.grid(row=0, column=0, sticky="nsew")
        self.table.bind("<<TreeviewSelect>>", self._on_table_select)
        self.table.bind("<Double-1>", self._on_table_double_click)

        ybar = SlimScrollbar(tbl_box.body, command=self.table.yview, bg="#FFFFFF")
        ybar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.table.configure(yscrollcommand=ybar.set)
        self._bind_mousewheel(self.table)

        status_box = RoundedBox(
            table_card.body, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=10, padx=10, pady=6,
        )
        status_box.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        tk.Label(status_box.body, textvariable=self.status, bg=PALETTE["surface_alt"], fg="#1E40AF", font=(self.font_family, 9), anchor="w").pack(fill="x")

        # Thẻ Chỉnh sửa dòng nằm ngay dưới bảng
        edit_card = Card(left_stack, padx=16, pady=10, radius=14)
        edit_card.grid(row=1, column=0, sticky="ew")

        edit_hdr = tk.Frame(edit_card.body, bg=PALETTE["surface"])
        edit_hdr.pack(fill="x", pady=(0, 4))
        tk.Label(edit_hdr, text="Chỉnh sửa dòng", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 10, "bold")).pack(side="left")
        tk.Label(edit_hdr, textvariable=self.selected_row_var, bg=PALETTE["surface"], fg=PALETTE["primary"], font=(self.font_family, 9, "bold")).pack(side="left", padx=(12, 0))
        mode_bar = tk.Frame(edit_hdr, bg=PALETTE["surface"])
        mode_bar.pack(side="right")
        for mid, mlabel in (("edit", "Sửa dòng"), ("add", "+ Thêm mới")):
            mb = tk.Button(
                mode_bar, text=mlabel, relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                padx=10, pady=3, font=(self.font_family, 8, "bold"),
                command=lambda m=mid: self._set_edit_mode(m),
            )
            mb.pack(side="left", padx=2)
            self._edit_mode_buttons[mid] = mb

        self.edit_inputs_row = tk.Frame(edit_card.body, bg=PALETTE["surface"])
        self.edit_inputs_row.pack(fill="x", pady=(2, 8))
        self.edit_inputs_row.columnconfigure(0, weight=0)
        self.edit_inputs_row.columnconfigure(1, weight=1)
        self.edit_inputs_row.columnconfigure(2, weight=1)
        self.edit_inputs_row.columnconfigure(3, weight=1)
        self.edit_inputs_row.columnconfigure(4, weight=0)

        self.tid_field_frame = tk.Frame(self.edit_inputs_row, bg=PALETTE["surface"])
        self.tid_field_frame.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        tk.Label(self.tid_field_frame, text="Mã vận đơn", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8)).pack(anchor="w")
        ttk.Entry(self.tid_field_frame, textvariable=self.copy_tid, width=12).pack(fill="x", pady=(2, 0))

        self.cod_field_frame = tk.Frame(self.edit_inputs_row, bg=PALETTE["surface"])
        self.cod_field_frame.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        tk.Label(self.cod_field_frame, text="COD (đ)", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8)).pack(anchor="w")
        ttk.Entry(self.cod_field_frame, textvariable=self.copy_cod).pack(fill="x", pady=(2, 0))

        f1 = tk.Frame(self.edit_inputs_row, bg=PALETTE["surface"])
        f1.grid(row=0, column=2, sticky="ew", padx=(0, 8))
        tk.Label(f1, text="Phí ship (đ)", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8)).pack(anchor="w")
        ttk.Entry(f1, textvariable=self.fee).pack(fill="x", pady=(2, 0))

        f2 = tk.Frame(self.edit_inputs_row, bg=PALETTE["surface"])
        f2.grid(row=0, column=3, sticky="ew", padx=(0, 8))
        tk.Label(f2, text="Shop nhận (đ)", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8)).pack(anchor="w")
        ttk.Entry(f2, textvariable=self.amount).pack(fill="x", pady=(2, 0))

        FlatButton(
            self.edit_inputs_row, "Tự tính", command=self.guard(self.auto_calc_amount),
            variant="secondary", padx=12, pady=6,
        ).grid(row=0, column=4, sticky="s")

        self.edit_btns_wrap = tk.Frame(edit_card.body, bg=PALETTE["surface"])
        self.edit_btns_wrap.pack(fill="x")

        self.edit_mode_btns_frame = tk.Frame(self.edit_btns_wrap, bg=PALETTE["surface"])
        FlatButton(self.edit_mode_btns_frame, "Kiểm tra sửa", command=self.guard(self.tamper), variant="primary", padx=12, pady=5).pack(side="left", padx=(0, 6))
        FlatButton(self.edit_mode_btns_frame, "Xóa dòng", command=self.guard(self.remove_copy_row), variant="danger", padx=12, pady=5).pack(side="left")
        FlatButton(self.edit_mode_btns_frame, "Khôi phục gốc", command=self.guard(self.reset_tamper), variant="muted", padx=12, pady=5).pack(side="right")

        self.add_mode_btns_frame = tk.Frame(self.edit_btns_wrap, bg=PALETTE["surface"])
        FlatButton(self.add_mode_btns_frame, "+ Thêm vào bảng", command=self.guard(self.add_copy_row), variant="primary", padx=12, pady=5).pack(side="left", padx=(0, 6))
        FlatButton(self.add_mode_btns_frame, "Về sửa dòng", command=lambda: self._set_edit_mode("edit"), variant="muted", padx=11, pady=5).pack(side="left")
        FlatButton(self.add_mode_btns_frame, "Khôi phục gốc", command=self.guard(self.reset_tamper), variant="muted", padx=12, pady=5).pack(side="right")

        self._set_edit_mode("edit")

        # Cột phải: Kết quả xác thực + Thiết lập nhanh (checklist có hành động)
        right_stack = tk.Frame(main_grid, bg=PALETTE["bg"])
        right_stack.grid(row=0, column=1, sticky="nsew")
        right_stack.columnconfigure(0, weight=1)
        right_stack.rowconfigure(0, weight=0)
        right_stack.rowconfigure(1, weight=1)

        verify_card = Card(right_stack, padx=16, pady=12, radius=14)
        verify_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tk.Label(verify_card.body, text="Kết quả xác thực", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 10, "bold")).pack(anchor="w", pady=(0, 6))

        chk_grid = tk.Frame(verify_card.body, bg=PALETTE["surface"])
        chk_grid.pack(fill="x")
        chk_grid.columnconfigure(0, weight=1, uniform="ck")
        chk_grid.columnconfigure(1, weight=1, uniform="ck")

        self.checklist_widgets = {}
        for idx, (key_id, label) in enumerate((
            ("sig", "RSA-PSS"),
            ("aes", "AES-256-GCM"),
            ("merkle", "Merkle Proof"),
            ("chain", "Chuỗi Version"),
        )):
            r, c = divmod(idx, 2)
            rbox = RoundedBox(
                chk_grid, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"],
                radius=9, padx=8, pady=6,
            )
            rbox.grid(row=r, column=c, sticky="ew", padx=(0 if c == 0 else 4, 4 if c == 0 else 0), pady=2)
            dot = tk.Label(rbox.body, text="●", bg=PALETTE["surface_alt"], fg="#94A3B8", font=(self.font_family, 8))
            dot.pack(side="left", padx=(0, 4))
            tk.Label(rbox.body, text=label, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=(self.font_family, 8, "bold")).pack(side="left")
            pill = tk.Label(rbox.body, text="Chờ", bg="#E2E8F0", fg=PALETTE["text_muted"], font=(self.font_family, 8, "bold"), padx=6, pady=1)
            pill.pack(side="right")
            self.checklist_widgets[key_id] = (dot, pill)

        quick_card = Card(right_stack, padx=16, pady=12, radius=14)
        quick_card.grid(row=1, column=0, sticky="nsew")
        tk.Label(quick_card.body, text="Thiết lập nhanh", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 10, "bold")).pack(anchor="w", pady=(0, 6))
        self.quick_setup_frame = tk.Frame(quick_card.body, bg=PALETTE["surface"])
        self.quick_setup_frame.pack(fill="both", expand=True)

        return page

    # ------------------------------------------------------------------
    # TRANG 2: QUẢN LÝ KHÓA & DỮ LIỆU CSV
    # ------------------------------------------------------------------
    def _build_keys_data_page(self, parent):
        page = tk.Frame(parent, bg=PALETTE["bg"])
        page.columnconfigure(0, weight=1, uniform="kd")
        page.columnconfigure(1, weight=1, uniform="kd")
        page.rowconfigure(0, weight=1)

        kcard = Card(page, padx=18, pady=16, radius=14)
        kcard.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(kcard.body, text="Quản lý bộ khóa", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 12, "bold")).pack(anchor="w")
        tk.Label(kcard.body, text="Chọn thư mục chứa khóa hoặc tạo mới 2 cặp khóa Issuer & Shop.", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).pack(anchor="w", pady=(2, 12))

        krow = tk.Frame(kcard.body, bg=PALETTE["surface"])
        krow.pack(fill="x", pady=(0, 6))
        ttk.Entry(krow, textvariable=self.key_dir).pack(side="left", fill="x", expand=True, padx=(0, 8))
        FlatButton(krow, "Chọn…", command=self.choose_keys, variant="ghost", padx=14, pady=6).pack(side="left", padx=(0, 6))
        self.create_keys_btn = FlatButton(krow, "Tạo khóa", command=self.guard(self.create_keys), variant="primary", padx=14, pady=6)
        self.create_keys_btn.pack(side="left")

        self.key_guard_var = tk.StringVar(value="")
        tk.Label(
            kcard.body, textvariable=self.key_guard_var, bg=PALETTE["surface"],
            fg=PALETTE["warning_dark"], font=(self.font_family, 8), anchor="w", wraplength=440, justify="left",
        ).pack(fill="x", pady=(0, 8))

        self.key_status_box = tk.Frame(kcard.body, bg=PALETTE["surface"])
        self.key_status_box.pack(fill="x", pady=(0, 10))

        fp_box = RoundedBox(
            kcard.body, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=12, pady=10,
        )
        fp_box.pack(fill="x", pady=(0, 10))
        tk.Label(fp_box.body, text="Khóa công khai (SHA-256)", bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=(self.font_family, 9, "bold")).pack(anchor="w", pady=(0, 6))

        self.issuer_fp_var = tk.StringVar(value="Chưa có issuer_public.pem")
        self.shop_fp_var = tk.StringVar(value="Chưa có shop_public.pem")
        for title, var in (("Issuer:", self.issuer_fp_var), ("Shop:", self.shop_fp_var)):
            r = tk.Frame(fp_box.body, bg=PALETTE["surface_alt"])
            r.pack(fill="x", pady=3)
            tk.Label(r, text=title, width=8, anchor="w", bg=PALETTE["surface_alt"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).pack(side="left")
            tk.Label(r, textvariable=var, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Consolas", 9)).pack(side="left", fill="x", expand=True)
            FlatButton(r, "Sao chép", command=lambda v=var: self._copy_text(v.get(), "vân tay khóa SHA-256"), variant="secondary", padx=10, pady=4).pack(side="right")

        guide_box = RoundedBox(
            kcard.body, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=12, pady=10,
        )
        guide_box.pack(fill="both", expand=True)
        self.key_pair_status_var = tk.StringVar(value="Chưa kiểm tra cặp khóa RSA-2048.")
        tk.Label(guide_box.body, text="Kiểm tra & An toàn khóa RSA-2048", bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=(self.font_family, 9, "bold")).pack(anchor="w")
        tk.Label(guide_box.body, textvariable=self.key_pair_status_var, bg=PALETTE["surface_alt"], fg=PALETTE["primary"], font=(self.font_family, 9, "bold"), anchor="w").pack(fill="x", pady=(4, 6))
        tk.Label(
            guide_box.body,
            text="• issuer_private.pem ký số metadata (RSA-PSS); shop_private.pem giải mã dữ liệu COD.\n"
                 "• Không chia sẻ hoặc ghi đè khóa riêng — tạo khóa mới chỉ thực hiện ở thư mục trống.",
            bg=PALETTE["surface_alt"], fg=PALETTE["text_muted"], font=(self.font_family, 8), justify="left", wraplength=440,
        ).pack(anchor="w")

        dcard = Card(page, padx=18, pady=16, radius=14)
        dcard.grid(row=0, column=1, sticky="nsew")
        dcard.body.columnconfigure(0, weight=1)
        dcard.body.rowconfigure(4, weight=1)

        tk.Label(dcard.body, text="Dữ liệu CSV & Thông tin phiên", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 12, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(dcard.body, text="Chọn file CSV COD hợp lệ để xem trước và chốt phiên mới.", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).grid(row=1, column=0, sticky="w", pady=(2, 10))

        crow = tk.Frame(dcard.body, bg=PALETTE["surface"])
        crow.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        ttk.Entry(crow, textvariable=self.csv_path).pack(side="left", fill="x", expand=True, padx=(0, 8))
        FlatButton(crow, "Chọn CSV…", command=self.choose_csv, variant="ghost", padx=14, pady=6).pack(side="left", padx=(0, 6))
        FlatButton(crow, "Dùng mẫu", command=self.use_sample, variant="secondary", padx=14, pady=6).pack(side="left")

        id_row = tk.Frame(dcard.body, bg=PALETTE["surface"])
        id_row.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        tk.Label(id_row, text="Mã phiên:", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).pack(side="left", padx=(0, 6))
        ttk.Entry(id_row, textvariable=self.session_id, width=13).pack(side="left", padx=(0, 14))
        tk.Label(id_row, text="Mã shop:", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).pack(side="left", padx=(0, 6))
        ttk.Entry(id_row, textvariable=self.shop_id, width=13).pack(side="left")
        tk.Label(
            id_row, text="Bấm 'Chốt phiên' ở thanh trên để ký & mã hóa",
            bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8),
        ).pack(side="right")

        prev_box = RoundedBox(
            dcard.body, bg_fill="#FFFFFF", outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=6, pady=6,
        )
        prev_box.grid(row=4, column=0, sticky="nsew")
        prev_box.body.columnconfigure(0, weight=1)
        prev_box.body.rowconfigure(0, weight=1)

        self.csv_table = ttk.Treeview(prev_box.body, columns=("tracking", "cod", "fee", "amount"), show="headings", selectmode="browse", style="Modern.Treeview")
        for col, title, anchor in (("tracking", "Vận đơn", "w"), ("cod", "COD (đ)", "e"), ("fee", "Phí (đ)", "e"), ("amount", "Shop nhận (đ)", "e")):
            self.csv_table.heading(col, text=title, anchor=anchor)
            self.csv_table.column(col, width=105, anchor=anchor, stretch=True)
        self.csv_table.grid(row=0, column=0, sticky="nsew")

        sb = SlimScrollbar(prev_box.body, command=self.csv_table.yview, bg="#FFFFFF")
        sb.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.csv_table.configure(yscrollcommand=sb.set)
        self._bind_mousewheel(self.csv_table)

        self.csv_empty_lbl = tk.Label(
            prev_box.body, text="", bg="#FFFFFF", fg=PALETTE["text_muted"],
            font=(self.font_family, 9), justify="center", wraplength=360,
        )

        return page

    # ------------------------------------------------------------------
    # TRANG 3: MÔ PHỎNG TẤN CÔNG MẬT MÃ
    # ------------------------------------------------------------------
    def _build_tamper_lab_page(self, parent):
        page = tk.Frame(parent, bg=PALETTE["bg"])
        page.columnconfigure(0, weight=1, uniform="tl")
        page.columnconfigure(1, weight=1, uniform="tl")
        page.rowconfigure(0, weight=1)

        left = Card(page, padx=18, pady=16, radius=14)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(left.body, text="Mô phỏng tấn công lên bản sao gói JSON", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 12, "bold")).pack(anchor="w")
        tk.Label(left.body, text="Kiểm chứng 3 lớp phòng vệ trên bản sao trong RAM (file gốc giữ nguyên).", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9)).pack(anchor="w", pady=(2, 12))

        for atk_id, title, desc, bg_col, accent in (
            ("metadata", "1. Giả mạo Merkle Root trong Metadata", "Kiểm chứng lớp chữ ký số RSA-PSS chặn sửa thông tin phiên.", PALETTE["primary_soft"], PALETTE["primary"]),
            ("ciphertext", "2. Lật 1 bit bản mã Ciphertext (dòng #1)", "Kiểm chứng mã hóa xác thực AES-256-GCM phát hiện lỗi thẻ.", PALETTE["warning_soft"], PALETTE["warning"]),
            ("proof", "3. Sửa đổi đường dẫn Merkle Proof (dòng #1)", "Kiểm chứng cây Merkle phát hiện sai đường băm lên Root.", PALETTE["danger_soft"], PALETTE["danger"]),
        ):
            rbox = RoundedBox(left.body, bg_fill=bg_col, outer_bg=PALETTE["surface"], radius=12, padx=12, pady=10)
            rbox.pack(fill="x", pady=6)
            tk.Frame(rbox.body, bg=accent, width=4).pack(side="left", fill="y", padx=(0, 10))
            txt = tk.Frame(rbox.body, bg=bg_col)
            txt.pack(side="left", fill="both", expand=True)
            tk.Label(txt, text=title, bg=bg_col, fg=PALETTE["text"], font=(self.font_family, 10, "bold")).pack(anchor="w")
            tk.Label(txt, text=desc, bg=bg_col, fg=PALETTE["text_muted"], font=(self.font_family, 8), wraplength=310, justify="left").pack(anchor="w", pady=(2, 0))
            FlatButton(rbox.body, "Chạy thử", command=self.guard(lambda a=atk_id: self.run_attack_simulation(a)), variant="primary", padx=14, pady=6).pack(side="right", padx=(8, 0))

        right = Card(page, padx=18, pady=16, radius=14)
        right.grid(row=0, column=1, sticky="nsew")
        right.body.columnconfigure(0, weight=1)
        right.body.rowconfigure(1, weight=1)

        rhdr = tk.Frame(right.body, bg=PALETTE["surface"])
        rhdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(rhdr, text="Kết quả chẩn đoán", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 12, "bold")).pack(side="left")
        FlatButton(rhdr, "Xóa kết quả", command=self._clear_attack_output, variant="ghost", padx=12, pady=5).pack(side="right")

        out_box = RoundedBox(right.body, bg_fill="#0F172A", outer_bg=PALETTE["surface"], radius=12, padx=12, pady=10)
        out_box.grid(row=1, column=0, sticky="nsew")
        out_box.body.columnconfigure(0, weight=1)
        out_box.body.rowconfigure(0, weight=1)

        self.attack_output = tk.Text(
            out_box.body, bg="#0F172A", fg="#E2E8F0", font=("Consolas", 10),
            relief="flat", bd=0, wrap="word", state="disabled",
        )
        self.attack_output.grid(row=0, column=0, sticky="nsew")
        self._bind_mousewheel(self.attack_output)
        return page

    # ------------------------------------------------------------------
    # TRANG 4: CÂY MERKLE, SO SÁNH PHIÊN BẢN (DIFF) & XUẤT BÁO CÁO
    # ------------------------------------------------------------------
    def _build_merkle_page(self, parent):
        page = tk.Frame(parent, bg=PALETTE["bg"])
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=5)
        page.rowconfigure(1, weight=5)

        top = Card(page, padx=16, pady=12, radius=14)
        top.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        top.body.columnconfigure(0, weight=1)
        top.body.rowconfigure(1, weight=1)

        hdr = tk.Frame(top.body, bg=PALETTE["surface"])
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        htitle = tk.Frame(hdr, bg=PALETTE["surface"])
        htitle.pack(side="left")
        tk.Label(htitle, text="Cây Merkle SHA-256", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 11, "bold")).pack(anchor="w")
        tk.Label(
            htitle,
            text="Nhấp vào nút lá bên trái (L0, L1, …) để xem Merkle Proof; kéo chuột hoặc cuộn để di chuyển.",
            bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8),
        ).pack(anchor="w")

        legend = tk.Frame(hdr, bg=PALETTE["surface"])
        legend.pack(side="right")
        for txt, bg, fg in (("Lá chọn", PALETTE["primary"], "#FFFFFF"),
                            ("Đường lên Root", PALETTE["success_soft"], PALETTE["success_dark"]),
                            ("Nút Proof", PALETTE["warning_soft"], PALETTE["warning_dark"]),
                            ("Nút nhân đôi (lẻ)", "#F1F5F9", PALETTE["text_muted"])):
            tk.Label(legend, text=txt, bg=bg, fg=fg, font=(self.font_family, 8, "bold"), padx=8, pady=3).pack(side="left", padx=2)

        tree_box = RoundedBox(
            top.body, bg_fill="#FAFCFF", outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=6, pady=6,
        )
        tree_box.grid(row=1, column=0, sticky="nsew")
        tree_box.body.columnconfigure(0, weight=1)
        tree_box.body.rowconfigure(0, weight=1)

        self.merkle_canvas = MerkleTreeCanvas(tree_box.body, self.font_family, on_select_leaf=self._on_merkle_leaf_selected)
        self.merkle_canvas.grid(row=0, column=0, sticky="nsew")

        mv_bar = SlimScrollbar(tree_box.body, command=self.merkle_canvas.yview, bg="#FAFCFF")
        mv_bar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        mh_bar = SlimHScrollbar(tree_box.body, command=self.merkle_canvas.xview, bg="#FAFCFF")
        mh_bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.merkle_canvas.configure(yscrollcommand=mv_bar.set, xscrollcommand=mh_bar.set)

        self.merkle_detail_var = tk.StringVar(value="Chưa mở phiên nào.")
        detail_box = RoundedBox(top.body, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"], radius=9, padx=10, pady=6)
        detail_box.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        tk.Label(detail_box.body, textvariable=self.merkle_detail_var, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Consolas", 9), anchor="w").pack(fill="x")
        tk.Label(
            detail_box.body,
            text="Chú thích: [L:…] = nút anh em bên trái · [R:…] = nút anh em bên phải",
            bg=PALETTE["surface_alt"], fg=PALETTE["text_muted"], font=(self.font_family, 8), anchor="w",
        ).pack(fill="x", pady=(2, 0))

        bottom = Card(page, padx=16, pady=12, radius=14)
        bottom.grid(row=1, column=0, sticky="nsew")
        bottom.body.columnconfigure(0, weight=1)
        bottom.body.rowconfigure(2, weight=1)

        bhdr = tk.Frame(bottom.body, bg=PALETTE["surface"])
        bhdr.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        tk.Label(bhdr, text="Chuỗi phiên bản & So sánh thay đổi (Diff)", bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 11, "bold")).pack(side="left")
        FlatButton(bhdr, "Xuất báo cáo .TXT", command=self.guard(self.export_report_txt), variant="ghost", padx=12, pady=5).pack(side="right", padx=(6, 0))
        FlatButton(bhdr, "Chép Root", command=self.guard(self.copy_merkle_root), variant="secondary", padx=12, pady=5).pack(side="right", padx=(6, 0))
        FlatButton(bhdr, "Đối chiếu phiên trước", command=self.guard(self.check_previous), variant="primary", padx=12, pady=5).pack(side="right")

        chain_box = RoundedBox(bottom.body, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"], radius=9, padx=10, pady=6)
        chain_box.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        chain_box.body.columnconfigure(1, weight=1)

        self.prev_hash_var = tk.StringVar(value="Không có")
        self.sess_hash_var = tk.StringVar(value="—")

        tk.Label(chain_box.body, text="Hash phiên trước:", bg=PALETTE["surface_alt"], fg=PALETTE["text_muted"], font=(self.font_family, 8, "bold"), anchor="w").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=1)
        tk.Label(chain_box.body, textvariable=self.prev_hash_var, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Consolas", 9), anchor="w").grid(row=0, column=1, sticky="w", pady=1)
        self.prev_chain_badge = tk.Label(chain_box.body, text="Chờ mở phiên", bg="#E2E8F0", fg=PALETTE["text_muted"], font=(self.font_family, 8, "bold"), padx=8, pady=1)
        self.prev_chain_badge.grid(row=0, column=2, padx=(8, 6), pady=1)
        self.copy_prev_hash_btn = FlatButton(chain_box.body, "Sao chép", command=self.guard(self.copy_prev_hash), variant="secondary", padx=9, pady=2)
        self.copy_prev_hash_btn.grid(row=0, column=3, pady=1)

        tk.Label(chain_box.body, text="Hash phiên này:", bg=PALETTE["surface_alt"], fg=PALETTE["text_muted"], font=(self.font_family, 8, "bold"), anchor="w").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=1)
        tk.Label(chain_box.body, textvariable=self.sess_hash_var, bg=PALETTE["surface_alt"], fg=PALETTE["text"], font=("Consolas", 9), anchor="w").grid(row=1, column=1, sticky="w", pady=1)
        self.sess_meta_badge = tk.Label(chain_box.body, text="—", bg=PALETTE["primary_soft"], fg=PALETTE["primary"], font=(self.font_family, 8, "bold"), padx=8, pady=1)
        self.sess_meta_badge.grid(row=1, column=2, padx=(8, 6), pady=1)
        self.copy_sess_hash_btn = FlatButton(chain_box.body, "Sao chép", command=self.guard(self.copy_session_hash), variant="secondary", padx=9, pady=2)
        self.copy_sess_hash_btn.grid(row=1, column=3, pady=1)

        split = tk.Frame(bottom.body, bg=PALETTE["surface"])
        split.grid(row=2, column=0, sticky="nsew")
        split.columnconfigure(0, weight=4, uniform="md")
        split.columnconfigure(1, weight=8, uniform="md")
        split.rowconfigure(0, weight=1)

        # Cột trái: Danh sách các phiên bản
        ver_box = RoundedBox(split, bg_fill="#FFFFFF", outer_bg=PALETTE["surface"], border_color=PALETTE["border"], radius=10, padx=6, pady=6)
        ver_box.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        ver_box.body.columnconfigure(0, weight=1)
        ver_box.body.rowconfigure(0, weight=1)

        self.merkle_ver_table = ttk.Treeview(
            ver_box.body, columns=("version", "orders", "link"),
            show="headings", selectmode="browse", style="Modern.Treeview",
        )
        for col, title, w, anc in (
            ("version", "Phiên bản", 72, "center"),
            ("orders", "Số đơn", 62, "center"),
            ("link", "Liên kết", 104, "center"),
        ):
            self.merkle_ver_table.heading(col, text=title, anchor=anc)
            self.merkle_ver_table.column(col, width=w, minwidth=54, anchor=anc, stretch=True)
        self.merkle_ver_table.tag_configure("ok", foreground=PALETTE["success_dark"], background="#FFFFFF")
        self.merkle_ver_table.tag_configure("cur", foreground=PALETTE["primary"], background="#EEF2FF")
        self.merkle_ver_table.tag_configure("warn", foreground=PALETTE["warning_dark"], background="#FFFBEB")
        self.merkle_ver_table.grid(row=0, column=0, sticky="nsew")
        self.merkle_ver_table.bind("<<TreeviewSelect>>", self._on_merkle_ver_select)

        vsb = SlimScrollbar(ver_box.body, command=self.merkle_ver_table.yview, bg="#FFFFFF")
        vsb.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.merkle_ver_table.configure(yscrollcommand=vsb.set)
        self._bind_mousewheel(self.merkle_ver_table)

        # Cột phải: Chọn 2 phiên bản + Bảng Diff
        diff_panel = tk.Frame(split, bg=PALETTE["surface"])
        diff_panel.grid(row=0, column=1, sticky="nsew")
        diff_panel.columnconfigure(0, weight=1)
        diff_panel.rowconfigure(1, weight=1)

        sel_bar = tk.Frame(diff_panel, bg=PALETTE["surface"])
        sel_bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        tk.Label(sel_bar, text="So sánh:", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9, "bold")).pack(side="left", padx=(0, 6))
        self.diff_from_var = tk.StringVar()
        self.diff_to_var = tk.StringVar()
        self.diff_from_cb = ttk.Combobox(sel_bar, textvariable=self.diff_from_var, state="readonly", width=6)
        self.diff_from_cb.pack(side="left")
        tk.Label(sel_bar, text="→", bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 9, "bold")).pack(side="left", padx=6)
        self.diff_to_cb = ttk.Combobox(sel_bar, textvariable=self.diff_to_var, state="readonly", width=6)
        self.diff_to_cb.pack(side="left")
        self.diff_from_cb.bind("<<ComboboxSelected>>", lambda _e: self._render_selected_diff())
        self.diff_to_cb.bind("<<ComboboxSelected>>", lambda _e: self._render_selected_diff())

        self.diff_summary_var = tk.StringVar(value="Chưa có dữ liệu so sánh.")
        tk.Label(sel_bar, textvariable=self.diff_summary_var, bg=PALETTE["surface"], fg=PALETTE["text_muted"], font=(self.font_family, 8)).pack(side="right")

        diff_box = RoundedBox(diff_panel, bg_fill="#FFFFFF", outer_bg=PALETTE["surface"], border_color=PALETTE["border"], radius=10, padx=6, pady=6)
        diff_box.grid(row=1, column=0, sticky="nsew")
        diff_box.body.columnconfigure(0, weight=1)
        diff_box.body.rowconfigure(0, weight=1)

        self.diff_table = ttk.Treeview(
            diff_box.body, columns=("tracking", "field", "old", "new", "delta"),
            show="headings", selectmode="browse", style="Modern.Treeview",
        )
        for col, title, w, anc in (
            ("tracking", "Vận đơn", 88, "w"),
            ("field", "Trường", 102, "w"),
            ("old", "Cũ", 102, "e"),
            ("new", "Mới", 102, "e"),
            ("delta", "Chênh lệch", 108, "e"),
        ):
            self.diff_table.heading(col, text=title, anchor=anc)
            self.diff_table.column(col, width=w, minwidth=60, anchor=anc, stretch=True)
        self.diff_table.tag_configure("changed", background="#FEF9C3", foreground="#854D0E")
        self.diff_table.tag_configure("added", background="#ECFDF5", foreground="#065F46")
        self.diff_table.tag_configure("removed", background="#FEF2F2", foreground="#991B1B")
        self.diff_table.tag_configure("empty", background="#FFFFFF", foreground=PALETTE["text_muted"])
        self.diff_table.grid(row=0, column=0, sticky="nsew")

        dsb = SlimScrollbar(diff_box.body, command=self.diff_table.yview, bg="#FFFFFF")
        dsb.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.diff_table.configure(yscrollcommand=dsb.set)
        self._bind_mousewheel(self.diff_table)
        return page

    # ------------------------------------------------------------------
    # TRANG 5: THỰC NGHIỆM BÁO (KIỂM TRA TOÀN VẸN CÁC PHIÊN & THỜI GIAN THỰC THI)
    # ------------------------------------------------------------------
    def _build_paper_exp_page(self, parent):
        page = tk.Frame(parent, bg=PALETTE["bg"])
        page.columnconfigure(0, weight=11, uniform="pe")
        page.columnconfigure(1, weight=10, uniform="pe")
        page.rowconfigure(0, weight=1)

        # Section 1 (Trái): Kiểm tra toàn vẹn của các phiên
        left = Card(page, padx=16, pady=14, radius=14)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.body.columnconfigure(0, weight=1)
        left.body.rowconfigure(2, weight=1)

        lhdr = tk.Frame(left.body, bg=PALETTE["surface"])
        lhdr.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        tk.Label(
            lhdr, text="Kiểm tra toàn vẹn của các phiên",
            bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 12, "bold"),
        ).pack(side="left")

        lbtns = tk.Frame(left.body, bg=PALETTE["surface"])
        lbtns.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        FlatButton(
            lbtns, "Nạp các file phiên (.JSON)", command=self.guard(self.load_version_files),
            variant="secondary", padx=12, pady=5,
        ).pack(side="left", padx=(0, 6))
        FlatButton(
            lbtns, "Mở version chọn ở Tổng quan", command=self.guard(self.activate_selected_version),
            variant="ghost", padx=12, pady=5,
        ).pack(side="left", padx=(0, 6))
        FlatButton(
            lbtns, "Xóa danh sách", command=self.clear_version_history,
            variant="danger", padx=10, pady=5,
        ).pack(side="right")

        p51_box = RoundedBox(
            left.body, bg_fill="#FFFFFF", outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=6, pady=6,
        )
        p51_box.grid(row=2, column=0, sticky="nsew")
        p51_box.body.columnconfigure(0, weight=1)
        p51_box.body.rowconfigure(0, weight=1)

        cols_51 = ("version", "orders", "chain_hash", "verify")
        self.table_51 = ttk.Treeview(p51_box.body, columns=cols_51, show="headings", selectmode="browse", style="Modern.Treeview")
        for col, title, w, anc in (
            ("version", "Version", 66, "center"),
            ("orders", "Vận đơn", 145, "w"),
            ("chain_hash", "Hash chuỗi", 170, "w"),
            ("verify", "Xác thực", 165, "center"),
        ):
            self.table_51.heading(col, text=title, anchor=anc)
            self.table_51.column(col, width=w, minwidth=55, anchor=anc, stretch=True)
        self.table_51.tag_configure("valid", foreground=PALETTE["success_dark"], background="#FFFFFF")
        self.table_51.tag_configure("valid_alt", foreground=PALETTE["success_dark"], background="#F9FBFF")
        self.table_51.tag_configure("invalid_root", foreground="#FFFFFF", background="#DC2626")
        self.table_51.tag_configure("invalid_chain", foreground=PALETTE["danger_dark"], background="#FEE2E2")
        self.table_51.grid(row=0, column=0, sticky="nsew")
        self.table_51.bind("<Double-1>", lambda _e: self.guard(self.activate_selected_version)())

        sb51 = SlimScrollbar(p51_box.body, command=self.table_51.yview, bg="#FFFFFF")
        sb51.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.table_51.configure(yscrollcommand=sb51.set)
        self._bind_mousewheel(self.table_51)

        self.integrity_hint_var = tk.StringVar(
            value="Mẹo: Nháy đúp vào một version để đưa sang Tổng quan, thử sửa bản sao rồi quay lại xem hiệu ứng lan truyền."
        )
        hint_box = RoundedBox(
            left.body, bg_fill=PALETTE["surface_alt"], outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=10, padx=10, pady=7,
        )
        hint_box.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        tk.Label(hint_box.body, textvariable=self.integrity_hint_var, bg=PALETTE["surface_alt"], fg=PALETTE["text_muted"], font=(self.font_family, 8), anchor="w").pack(fill="x")

        # Section 2 (Phải): Thời gian thực thi các phiên
        right = Card(page, padx=16, pady=14, radius=14)
        right.grid(row=0, column=1, sticky="nsew")
        right.body.columnconfigure(0, weight=1)
        right.body.rowconfigure(1, weight=5)
        right.body.rowconfigure(2, weight=5)

        rhdr = tk.Frame(right.body, bg=PALETTE["surface"])
        rhdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(
            rhdr, text="Thời gian thực thi các phiên",
            bg=PALETTE["surface"], fg=PALETTE["text"], font=(self.font_family, 12, "bold"),
        ).pack(side="left")
        FlatButton(
            rhdr, "Đo & Cập nhật biểu đồ", command=self.guard(self.measure_and_refresh_efficiency),
            variant="primary", padx=12, pady=5,
        ).pack(side="right")

        self.eff_chart = EfficiencyChartCanvas(right.body, self.font_family)
        self.eff_chart.grid(row=1, column=0, sticky="nsew", pady=(0, 10))

        p52_box = RoundedBox(
            right.body, bg_fill="#FFFFFF", outer_bg=PALETTE["surface"],
            border_color=PALETTE["border"], radius=12, padx=6, pady=6,
        )
        p52_box.grid(row=2, column=0, sticky="nsew")
        p52_box.body.columnconfigure(0, weight=1)
        p52_box.body.rowconfigure(0, weight=1)

        cols_52 = ("version", "records", "proj_ms", "aes_rsa_ms", "tf_eg_ms")
        self.table_52 = ttk.Treeview(p52_box.body, columns=cols_52, show="headings", selectmode="browse", style="Modern.Treeview")
        for col, title, w, anc in (
            ("version", "Phiên", 54, "center"),
            ("records", "Số đơn", 56, "center"),
            ("proj_ms", "AES+RSA+Merkle (ms)", 132, "e"),
            ("aes_rsa_ms", "AES+RSA (ms)", 102, "e"),
            ("tf_eg_ms", "Twofish+ElGamal (ms)", 138, "e"),
        ):
            self.table_52.heading(col, text=title, anchor=anc)
            self.table_52.column(col, width=w, minwidth=50, anchor=anc, stretch=True)
        self.table_52.grid(row=0, column=0, sticky="nsew")
        sb52 = SlimScrollbar(p52_box.body, command=self.table_52.yview, bg="#FFFFFF")
        sb52.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.table_52.configure(yscrollcommand=sb52.set)
        self._bind_mousewheel(self.table_52)

        return page

    def _bind_mousewheel(self, widget):
        def _on_wheel(event):
            delta = -1 if event.delta > 0 else 1
            widget.yview_scroll(delta, "units")
        widget.bind("<MouseWheel>", _on_wheel)

    # ------------------------------------------------------------------
    # ĐIỀU HƯỚNG & ĐỒNG BỘ GIAO DIỆN
    # ------------------------------------------------------------------
    def switch_page(self, page_id):
        titles = {
            "dashboard": "Tổng quan đối soát",
            "keys_data": "Quản lý Khóa & Dữ liệu CSV",
            "tamper_lab": "Mô phỏng tấn công bảo mật",
            "merkle_chain": "Cây Merkle & Chuỗi phiên bản",
            "paper_exp": "Thực nghiệm & Kiểm tra các phiên",
        }
        self._active_page = page_id
        for key_id, frame in self._pages.items():
            if key_id == page_id:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_forget()
        for key_id, nav in self._nav_items.items():
            nav.set_active(key_id == page_id)
        self.page_title_lbl.configure(text=titles.get(page_id, "Đối soát COD"))
        if page_id == "keys_data":
            self._refresh_key_inspector()
            self._render_csv_preview()
        elif page_id == "merkle_chain":
            self._refresh_merkle_and_diff()
        elif page_id == "paper_exp":
            self._refresh_paper_exp_page()

    def _evaluate_edited_checks(self):
        """Tính trạng thái khớp/không khớp cho từng dòng của self.edited so với phiên gốc."""
        if self.edited is None or self.opened is None or self.package is None:
            return []
        orig_records = self.opened["records"]
        orig_proofs = [item["proof"] for item in self.package["records"]]
        meta = self.opened["metadata"]
        if len(self.edited) == len(orig_records):
            return [
                session.verify_record(r, meta, i, orig_proofs[i])
                for i, r in enumerate(self.edited)
            ]
        if len(self.edited) > len(orig_records):
            checks = []
            for i, r in enumerate(self.edited):
                if i < len(orig_records):
                    checks.append(session.verify_record(r, meta, i, orig_proofs[i]))
                else:
                    checks.append(False)
            return checks
        return [False] * len(self.edited)

    def _current_records_and_checks(self):
        if self.edited is not None and self.opened is not None and self.package is not None:
            return self.edited, self._evaluate_edited_checks()
        if self.opened is not None:
            return self.opened["records"], self.opened["valid"]
        return [], []

    def _refresh_ui(self):
        if not getattr(self, "_ui_ready", False):
            return
        self._draw_sidebar_summary()
        self._update_filter_pills()

        records, checks = self._current_records_and_checks()
        summary = helpers.summarize_records(records, checks)

        if self.opened:
            meta = self.opened["metadata"]
            cur_ver = meta["version"]
            latest_ver = max(self.version_history.keys()) if self.version_history else cur_ver
            if cur_ver < latest_ver:
                self.session_pill.configure(
                    text=f"{meta['session_id']} · Bản cũ (v{cur_ver}/v{latest_ver})",
                    bg=PALETTE["warning_soft"],
                    fg=PALETTE["warning_dark"],
                )
                if not self.latest_ver_btn.winfo_ismapped():
                    self.latest_ver_btn.pack(side="left", padx=(6, 0))
            else:
                self.session_pill.configure(
                    text=f"{meta['session_id']} · v{cur_ver}",
                    bg=PALETTE["primary_soft"],
                    fg=PALETTE["primary"],
                )
                self.latest_ver_btn.pack_forget()
            if summary["invalid_count"] == 0:
                self.hero_banner.update_state(
                    "XÁC THỰC THÀNH CÔNG",
                    "Phiên đối soát an toàn",
                    f"Phiên {meta['session_id']} · Shop {meta['shop_id']} · Phiên bản v{meta['version']}",
                    summary["valid_pct"], "hợp lệ", mode="safe",
                )
            else:
                self.hero_banner.update_state(
                    "CẢNH BÁO TOÀN VẸN",
                    f"Phát hiện {summary['invalid_count']} dòng lệch!",
                    f"Phiên {meta['session_id']} v{meta['version']} · Bản sao khác với dữ liệu gốc",
                    summary["valid_pct"], "hợp lệ", mode="danger",
                )
        else:
            self.session_pill.configure(
                text="Chưa mở phiên",
                bg=PALETTE["primary_soft"],
                fg=PALETTE["primary"],
            )
            self.latest_ver_btn.pack_forget()
            self.hero_banner.update_state(
                "TRẠNG THÁI XÁC THỰC",
                "Sẵn sàng chốt phiên COD",
                "",
                0, "chưa mở", mode="idle",
            )

        if summary["total_count"] > 0:
            sub_cnt = f"{summary['valid_count']} đúng" if summary["invalid_count"] == 0 else f"{summary['invalid_count']} lệch"
            cnt_col = PALETTE["success_dark"] if summary["invalid_count"] == 0 else PALETTE["danger_dark"]
            avg_cod = summary["total_cod"] // summary["total_count"]
            shop_ratio = round(summary["total_shop_amount"] * 100 / summary["total_cod"], 1) if summary["total_cod"] > 0 else 0.0
            self.kpi_count.set_data(str(summary["total_count"]), sub_cnt, cnt_col)
            self.kpi_cod.set_data(helpers.format_vnd(summary["total_cod"]), f"TB {helpers.format_vnd(avg_cod)}/đơn", PALETTE["info"])
            self.kpi_fee.set_data(helpers.format_vnd(summary["total_fee"]), f"{summary['fee_ratio_pct']}% tổng COD", PALETTE["warning_dark"])
            self.kpi_shop.set_data(helpers.format_vnd(summary["total_shop_amount"]), f"{shop_ratio}% tổng COD", PALETTE["pink"])
        else:
            self.kpi_count.set_data("0", "Chưa có dữ liệu", PALETTE["text_muted"])
            self.kpi_cod.set_data("0 đ", "Chưa có dữ liệu", PALETTE["text_muted"])
            self.kpi_fee.set_data("0 đ", "0% COD", PALETTE["text_muted"])
            self.kpi_shop.set_data("0 đ", "0% COD", PALETTE["text_muted"])

        if self.opened:
            all_decoded = all(r is not None for r in records)
            all_merkle = bool(checks) and all(checks)
            chain_state = self.opened["chain"]
            self._set_check_item("sig", "ok", "Đạt")
            self._set_check_item("aes", "ok" if all_decoded else "err", "Đạt" if all_decoded else "Lỗi")
            self._set_check_item("merkle", "ok" if all_merkle else "err", "Đạt" if all_merkle else "Lỗi")
            self._set_check_item("chain", "ok" if chain_state in ("khop", "khong co phien truoc") else "warn", "Khớp" if chain_state == "khop" else ("v1" if chain_state == "khong co phien truoc" else f"v{self.opened['metadata']['version']}"))
        else:
            for k in ("sig", "aes", "merkle", "chain"):
                self._set_check_item(k, "idle", "Chờ")

        self._refresh_quick_setup()
        self._refresh_key_inspector()
        self._render_csv_preview()
        self._refresh_merkle_and_diff()
        self._refresh_paper_exp_page()

    def _set_check_item(self, key_id, state, text):
        dot, pill = self.checklist_widgets[key_id]
        styles = {
            "ok": (PALETTE["success"], PALETTE["success_soft"], PALETTE["success_dark"]),
            "err": (PALETTE["danger"], PALETTE["danger_soft"], PALETTE["danger_dark"]),
            "warn": (PALETTE["warning"], PALETTE["warning_soft"], PALETTE["warning_dark"]),
            "idle": ("#94A3B8", "#E2E8F0", PALETTE["text_muted"]),
        }
        dot_c, bg, fg = styles[state]
        dot.configure(fg=dot_c)
        pill.configure(text=text, bg=bg, fg=fg)

    def _refresh_quick_setup(self):
        frame = getattr(self, "quick_setup_frame", None)
        if not frame:
            return
        for child in frame.winfo_children():
            child.destroy()

        kinfo = helpers.inspect_key_dir(self.key_dir.get())
        key_count = sum(kinfo["files"].values())
        if kinfo["ready"]:
            self._add_checklist_action(
                frame, True,
                f"Khóa RSA {key_count}/4 ✓",
                self.key_dir.get() or "Đủ cặp khóa Issuer & Shop",
                "Xem khóa", "muted", lambda: self.switch_page("keys_data"),
            )
        else:
            self._add_checklist_action(
                frame, False,
                f"Khóa RSA {key_count}/4",
                self.key_dir.get() or "Chưa chọn thư mục hoặc thiếu khóa",
                "Cấu hình", "primary", lambda: self.switch_page("keys_data"),
            )

        if self.edited is not None:
            self._add_checklist_action(
                frame, False,
                "Bản sao có thay đổi",
                f"Đã sửa {len(self.edited)} vận đơn · cần chốt bản mới",
                "Chốt phiên", "primary", self.guard(self.commit_session),
            )
        elif self.opened is not None:
            meta = self.opened["metadata"]
            self._add_checklist_action(
                frame, True,
                f"Đã mở {meta['session_id']} · v{meta['version']} ✓",
                f"{meta['record_count']} vận đơn đã giải mã",
                "Mở phiên", "muted", self.guard(self.open_package),
            )
        elif self.csv_path.get().strip():
            self._add_checklist_action(
                frame, False,
                "Chưa chốt phiên",
                Path(self.csv_path.get()).name,
                "Chốt phiên", "primary", self.guard(self.commit_session),
            )
        else:
            self._add_checklist_action(
                frame, False,
                "Chưa nạp CSV / mở phiên",
                "Nạp file CSV hoặc mở gói JSON",
                "Nạp CSV", "primary", lambda: self.switch_page("keys_data"),
            )

        ver_cnt = len(self.version_history)
        if ver_cnt >= 2:
            self._add_checklist_action(
                frame, True,
                f"Chuỗi phiên: {ver_cnt} version ✓",
                "Xem cây Merkle và bảng đối chiếu",
                "So sánh", "secondary", lambda: self.switch_page("merkle_chain"),
            )
        elif ver_cnt == 1:
            self._add_checklist_action(
                frame, True,
                "Đã có 1 version (v1) ✓",
                "Kiểm tra toàn vẹn trên Thực nghiệm",
                "Thực nghiệm", "muted", lambda: self.switch_page("paper_exp"),
            )
        else:
            self._add_checklist_action(
                frame, False,
                "Chưa có chuỗi version",
                "Nạp nhiều file .JSON để đối chiếu",
                "Nạp JSON", "muted", self.guard(self.load_version_files),
            )

    def _add_checklist_action(self, parent, done, title, subtitle, btn_text, btn_variant, command):
        bg = PALETTE["success_soft"] if done else PALETTE["warning_soft"]
        badge_bg = PALETTE["success"] if done else PALETTE["warning"]
        badge_txt = "✓" if done else "!"
        rbox = RoundedBox(parent, bg_fill=bg, outer_bg=PALETTE["surface"], radius=10, padx=10, pady=7)
        rbox.pack(fill="x", pady=3)

        dot = tk.Label(
            rbox.body, text=badge_txt, bg=badge_bg, fg="#FFFFFF",
            font=(self.font_family, 8, "bold"), width=2, pady=1,
        )
        dot.pack(side="left", padx=(0, 8))

        inner = tk.Frame(rbox.body, bg=bg)
        inner.pack(side="left", fill="both", expand=True)
        tk.Label(inner, text=title, bg=bg, fg=PALETTE["text"], font=(self.font_family, 9, "bold"), anchor="w").pack(fill="x")
        short_sub = subtitle if len(subtitle) <= 36 else "…" + subtitle[-34:]
        tk.Label(inner, text=short_sub, bg=bg, fg=PALETTE["text_muted"], font=(self.font_family, 8), anchor="w").pack(fill="x")

        FlatButton(rbox.body, btn_text, command=command, variant=btn_variant, padx=10, pady=4).pack(side="right", padx=(6, 0))

    def _set_status_filter(self, fid):
        self.status_filter.set(fid)
        self._update_filter_pills()
        self._apply_table_filter()

    def _update_filter_pills(self):
        cur = self.status_filter.get()
        for fid, btn in self._filter_buttons.items():
            btn.configure(bg=PALETTE["primary"] if fid == cur else "#F1F5FB", fg="#FFFFFF" if fid == cur else PALETTE["text_muted"])

    def _apply_table_filter(self):
        if not getattr(self, "_ui_ready", False):
            return
        records, checks = self._current_records_and_checks()
        self.render(records, checks)

    def _next_suggested_tid(self, records=None):
        if records is None:
            records, _ = self._current_records_and_checks()
        used = {r.get("tracking_id") for r in (records or []) if isinstance(r, dict)}
        num = len(used) + 1
        while f"VD{num:03d}" in used:
            num += 1
        return f"VD{num:03d}"

    def _set_edit_mode(self, mode):
        mode = "add" if mode == "add" else "edit"
        self.edit_mode.set(mode)
        for mid, btn in self._edit_mode_buttons.items():
            active = mid == mode
            btn.configure(
                bg=PALETTE["primary"] if active else "#F1F5FB",
                fg="#FFFFFF" if active else PALETTE["text_muted"],
            )
        if mode == "edit":
            if hasattr(self, "edit_inputs_row"):
                self.edit_inputs_row.columnconfigure(0, weight=0)
            if hasattr(self, "tid_field_frame"):
                self.tid_field_frame.grid_remove()
            if hasattr(self, "add_mode_btns_frame"):
                self.add_mode_btns_frame.pack_forget()
            if hasattr(self, "edit_mode_btns_frame"):
                self.edit_mode_btns_frame.pack(fill="x")
            sel = self.table.selection() if hasattr(self, "table") else ()
            records, _ = self._current_records_and_checks()
            if sel and records:
                idx = int(sel[0])
                if 0 <= idx < len(records) and records[idx] is not None:
                    rec = records[idx]
                    self.selected_row_var.set(f"Đang sửa {rec['tracking_id']} · COD {helpers.format_vnd(rec['cod'])}")
                    self.copy_cod.set(str(rec["cod"]))
                    self.fee.set(str(rec["shipping_fee"]))
                    self.amount.set(str(rec["shop_amount"]))
                    return
            self.selected_row_var.set("Chọn dòng trong bảng để sửa hoặc xóa.")
        else:
            if hasattr(self, "edit_inputs_row"):
                self.edit_inputs_row.columnconfigure(0, weight=1)
            if hasattr(self, "tid_field_frame"):
                self.tid_field_frame.grid(row=0, column=0, sticky="ew", padx=(0, 8))
            if hasattr(self, "edit_mode_btns_frame"):
                self.edit_mode_btns_frame.pack_forget()
            if hasattr(self, "add_mode_btns_frame"):
                self.add_mode_btns_frame.pack(fill="x")
            self.copy_tid.set("")
            self.copy_cod.set("")
            self.fee.set("")
            self.amount.set("")
            self.selected_row_var.set(f"Thêm dòng mới · Gợi ý mã: {self._next_suggested_tid()}")

    def _on_table_select(self, _event=None):
        sel = self.table.selection()
        records, _ = self._current_records_and_checks()
        if not sel or not records:
            if self.edit_mode.get() == "edit":
                self.selected_row_var.set("Chọn dòng trong bảng để sửa hoặc xóa.")
            return
        idx = int(sel[0])
        if 0 <= idx < len(records) and records[idx] is not None:
            rec = records[idx]
            if self.edit_mode.get() != "edit":
                self._set_edit_mode("edit")
                return
            self.selected_row_var.set(f"Đang sửa {rec['tracking_id']} · COD {helpers.format_vnd(rec['cod'])}")
            self.copy_cod.set(str(rec["cod"]))
            self.fee.set(str(rec["shipping_fee"]))
            self.amount.set(str(rec["shop_amount"]))

    def _on_table_double_click(self, _event=None):
        sel = self.table.selection()
        if sel:
            self.details(row_idx=int(sel[0]))
        else:
            self.details()

    # ------------------------------------------------------------------
    # CÁC CHỨC NĂNG CỐT LÕI (TƯƠNG THÍCH 100% VỚI tests/test_gui.py)
    # ------------------------------------------------------------------
    def help(self):
        messagebox.showinfo(
            "Hướng dẫn nhanh",
            "1. Vào 'Khóa & CSV': chọn thư mục trống → Tạo khóa → Dùng mẫu (hoặc Chọn CSV…) → bấm 'Chốt phiên' ở thanh trên (tạo v1).\n"
            "2. Ở 'Tổng quan' (khung Chỉnh sửa dòng): chọn dòng để sửa hoặc chuyển '+ Thêm mới' để thêm dòng, rồi bấm 'Chốt phiên' để ký, mã hóa và tạo version mới (v2..v10). Nhấp đúp dòng để xem chi tiết.\n"
            "3. Dùng 'Lưu CSV' ở Tổng quan để lưu dữ liệu thô ra file CSV; dùng 'Về bản mới nhất' khi đang xem bản cũ.\n"
            "4. Vào 'Thực nghiệm báo' để xem chuỗi version và biểu đồ; nháy đúp một version rồi bấm 'Kiểm tra sửa' ở Tổng quan để xem hiệu ứng lan truyền.",
            parent=self,
        )

    def details(self, row_idx=None):
        if self.opened is None:
            messagebox.showinfo("Chi tiết", "Chưa mở phiên.", parent=self)
            return
        meta = self.opened["metadata"]
        chain = self._format_chain_status(self.opened)[0]
        sess_hash = integrity.session_hash(self.package) if self.package else "—"
        row_block = ""
        if row_idx is not None:
            records, checks = self._current_records_and_checks()
            if 0 <= row_idx < len(records) and records[row_idx] is not None:
                rec = records[row_idx]
                ok = checks[row_idx] if row_idx < len(checks) else False
                row_block = (
                    f"Vận đơn đang chọn: {rec['tracking_id']} ({'✓ Đúng' if ok else '✕ Lệch'})\n"
                    f"COD: {helpers.format_vnd(rec['cod'])} · Phí: {helpers.format_vnd(rec['shipping_fee'])} · "
                    f"Shop nhận: {helpers.format_vnd(rec['shop_amount'])}\n\n"
                )
        messagebox.showinfo(
            "Chi tiết mật mã phiên",
            f"{row_block}"
            f"Phiên: {meta['session_id']} · Shop: {meta['shop_id']} · v{meta['version']}\n"
            f"Liên kết: {chain}\n\nMerkle Root:\n{meta['merkle_root']}\n\n"
            f"Hash phiên trước:\n{meta['previous_hash'] or 'Không có'}\n\nHash phiên này:\n{sess_hash}",
            parent=self,
        )

    def guard(self, func):
        def run():
            try:
                func()
            except Exception as exc:
                messagebox.showerror("Không thể thực hiện", str(exc) or type(exc).__name__, parent=self)
        return run

    def choose_keys(self):
        path = filedialog.askdirectory(title="Chọn thư mục chứa khóa", parent=self)
        if path:
            self.key_dir.set(path)
            self._refresh_ui()

    def choose_csv(self):
        path = filedialog.askopenfilename(title="Chọn CSV", filetypes=[("CSV", "*.csv"), ("Tất cả", "*")], parent=self)
        if path:
            self.csv_path.set(path)
            self._load_csv_preview(path)
            self._refresh_ui()

    def use_sample(self):
        path = Path(__file__).resolve().parents[2] / "data" / "input" / "sample_cod.csv"
        if not path.is_file():
            messagebox.showerror("Không tìm thấy dữ liệu mẫu", "Hãy chọn file CSV bằng nút Chọn...", parent=self)
            return
        self.csv_path.set(str(path))
        self._load_csv_preview(str(path))
        self.status.set("Đã chọn mẫu sample_cod.csv. Bấm 'Chốt phiên' trên thanh trên khi đã có khóa.")
        self._refresh_ui()

    def key(self, name, private=False):
        if not self.key_dir.get().strip():
            raise ValueError("Hãy chọn thư mục khóa trước.")
        data = (Path(self.key_dir.get()) / name).read_bytes()
        return crypto.load_private(data) if private else crypto.load_public(data)

    def create_keys(self):
        if not self.key_dir.get().strip():
            raise ValueError("Hãy chọn thư mục khóa trước.")
        folder = Path(self.key_dir.get())
        folder.mkdir(parents=True, exist_ok=True)
        names = [folder / f"{name}_{kind}.pem" for name in ("issuer", "shop") for kind in ("private", "public")]
        if any(path.exists() for path in names):
            raise ValueError("Thư mục đã có file khóa. Hãy chọn thư mục mới.")
        for name in ("issuer", "shop"):
            private, public = crypto.generate_keypair()
            write_key(folder / f"{name}_private.pem", private, True)
            write_key(folder / f"{name}_public.pem", public, False)
        self.status.set("Đã tạo khóa RSA-2048 thành công. Chọn CSV hoặc bấm 'Dùng mẫu'.")
        if getattr(self, "_ui_ready", False):
            self._refresh_ui()

    def signing_keys(self):
        private = self.key("issuer_private.pem", True)
        public = self.key("issuer_public.pem")
        crypto.verify(b"key-check", crypto.sign(b"key-check", private), public)
        return private, public

    def save_package(self, package):
        ver = package.get("metadata", {}).get("version", 1)
        sid = (package.get("metadata", {}).get("session_id") or "ds001").lower()
        path = filedialog.asksaveasfilename(
            title="Lưu phiên (chọn tên file mới)",
            defaultextension=".json",
            initialfile=f"{sid}-v{ver}.json",
            filetypes=[("JSON", "*.json")],
            parent=self,
        )
        if not path:
            return False
        storage.write_json(path, package)
        self._last_folder = Path(path).parent
        return True

    def seal_csv(self):
        if not self.csv_path.get().strip():
            raise ValueError("Hãy chọn file CSV.")
        private, public = self.signing_keys()
        package = session.seal(
            read_csv(self.csv_path.get()), self.session_id.get(), self.shop_id.get(),
            self.key("shop_public.pem"), private, issuer_public=public,
        )
        self.validate_output(package)
        if self.save_package(package):
            self.show_package(package)
            self.status.set("Đã chốt phiên v1. Có thể chỉnh sửa dòng ở Tổng quan rồi bấm 'Chốt phiên' để tạo v2.")

    def validate_output(self, package):
        result = session.open_session(package, self.key("shop_private.pem", True), self.key("issuer_public.pem"))
        if not all(result["valid"]):
            raise ValueError("Khóa shop không khớp hoặc phiên không hợp lệ.")

    def open_package(self):
        path = filedialog.askopenfilename(title="Chọn phiên JSON", filetypes=[("JSON", "*.json")], parent=self)
        if path:
            self._last_folder = Path(path).parent
            pkg = storage.read_json(path)
            self._discover_folder_versions(self._last_folder, pkg)
            prev_ver = pkg.get("metadata", {}).get("version", 1) - 1
            prev_pkg = self.version_history.get(prev_ver, {}).get("package")
            self.show_package(pkg, prev_pkg)
            self.status.set(f"Đã mở {Path(path).name} (v{pkg['metadata']['version']}).")

    def show_package(self, package, previous=None, preserve_tamper=False):
        opened = session.open_session(package, self.key("shop_private.pem", True), self.key("issuer_public.pem"), previous)
        self.package, self.opened, self.edited = package, opened, None
        if previous is not None:
            self.previous_package = previous
            try:
                self.previous_opened = session.open_session(previous, self.key("shop_private.pem", True), self.key("issuer_public.pem"))
            except Exception:
                self.previous_opened = None
        else:
            self.previous_package = self.previous_opened = None
        meta = opened["metadata"]
        self.session_id.set(meta["session_id"])
        self.shop_id.set(meta["shop_id"])
        self.info.set(f"{meta['session_id']} · {meta['shop_id']} · Phiên bản v{meta['version']} · {meta['record_count']} vận đơn")
        self.render(opened["records"], opened["valid"])
        if not preserve_tamper:
            self._tampered_version = None
            self._tampered_records = None
        if getattr(self, "_ui_ready", False):
            self._record_version_in_history(package, opened)
            children = self.table.get_children()
            if children:
                self.table.selection_set(children[0])
                self._on_table_select()
            self._refresh_ui()

    def render(self, records, checks):
        self.table.delete(*self.table.get_children())
        query = self.search_query.get() if hasattr(self, "search_query") else ""
        status_filter = self.status_filter.get() if hasattr(self, "status_filter") else "all"
        filtered = helpers.filter_records(records, checks, query=query, status_filter=status_filter)

        for row_num, (orig_idx, record, valid) in enumerate(filtered):
            if record is None:
                values = ("Không giải mã được", "—", "—", "—", "✕ Lệch")
            else:
                values = (
                    record.get("tracking_id", "?"),
                    helpers.format_vnd(record.get("cod", "?")),
                    helpers.format_vnd(record.get("shipping_fee", "?")),
                    helpers.format_vnd(record.get("shop_amount", "?")),
                    "✓ Đúng" if valid else "✕ Lệch",
                )
            tag = ("valid" if row_num % 2 == 0 else "valid_alt") if valid else "invalid"
            self.table.insert("", "end", iid=str(orig_idx), values=values, tags=(tag,))

    def check_previous(self):
        if self.package is None:
            raise ValueError("Hãy mở phiên trước.")
        path = filedialog.askopenfilename(title="Chọn phiên bản ngay trước", filetypes=[("JSON", "*.json")], parent=self)
        if path:
            self.show_package(self.package, storage.read_json(path))
            self.status.set(f"Đã đối chiếu liên kết khớp với {Path(path).name}.")

    def tamper(self):
        prev_edited = self.edited if getattr(self, "_ui_ready", False) else None
        self.edited = None
        if self.opened is None or not all(self.opened["valid"]):
            raise ValueError("Hãy mở một phiên có tất cả bản ghi hợp lệ.")
        selected = self.table.selection()
        if not selected:
            raise ValueError("Hãy chọn bản ghi trong bảng.")
        if not self.fee.get().isascii() or not self.fee.get().isdigit() or not self.amount.get().isascii() or not self.amount.get().isdigit():
            raise ValueError("Số tiền phải là số nguyên không âm.")
        index = int(selected[0])
        base_records = prev_edited if prev_edited is not None else self.opened["records"]
        if not 0 <= index < len(base_records):
            raise ValueError("Dòng đã chọn không hợp lệ.")
        edited = copy.deepcopy(base_records)
        if getattr(self, "_ui_ready", False) and hasattr(self, "copy_cod"):
            cod_s = self.copy_cod.get().strip()
            if cod_s:
                if not cod_s.isascii() or not cod_s.isdigit():
                    raise ValueError("Số tiền COD phải là số nguyên không âm.")
                edited[index]["cod"] = int(cod_s)
        edited[index]["shipping_fee"] = int(self.fee.get())
        edited[index]["shop_amount"] = int(self.amount.get())
        validate(edited)
        self.edited = edited
        if getattr(self, "_ui_ready", False):
            checks = self._evaluate_edited_checks()
        else:
            checks = [
                session.verify_record(record, self.opened["metadata"], i, self.package["records"][i]["proof"])
                for i, record in enumerate(edited)
            ]
        self.render(edited, checks)
        if not getattr(self, "_ui_ready", False) or str(index) in self.table.get_children():
            self.table.selection_set(str(index))
        matched = checks[index]
        self.status.set(
            "Phép tính tiền đúng. "
            + ("Bản sao vẫn giống phiên gốc." if matched else "Merkle Proof KHÔNG KHỚP; bản sao đã bị sửa, file gốc giữ nguyên.")
        )
        if all(checks):
            self._tampered_version = None
            self._tampered_records = None
        else:
            self._tampered_version = self.opened["metadata"]["version"]
            self._tampered_records = copy.deepcopy(self.edited)
        if getattr(self, "_ui_ready", False):
            self._refresh_ui()

    def add_copy_row(self):
        """Thêm một dòng vận đơn mới vào bản sao đang mở để chuẩn bị chốt phiên tiếp theo."""
        if self.opened is None or not all(self.opened["valid"]):
            raise ValueError("Hãy mở một phiên hợp lệ trước khi thêm dòng.")
        tid = self.copy_tid.get().strip()
        cod_s = self.copy_cod.get().strip()
        fee_s = self.fee.get().strip()
        if not tid:
            raise ValueError("Hãy nhập Mã vận đơn cần thêm.")
        if not cod_s.isascii() or not cod_s.isdigit() or not fee_s.isascii() or not fee_s.isdigit():
            raise ValueError("COD và Phí ship phải là số nguyên không âm.")
        cod_v, fee_v = int(cod_s), int(fee_s)
        if fee_v > cod_v:
            raise ValueError("Phí ship không được lớn hơn tiền COD.")
        amt_s = self.amount.get().strip()
        if amt_s:
            if not amt_s.isascii() or not amt_s.isdigit():
                raise ValueError("Shop nhận phải là số nguyên không âm.")
            amt_v = int(amt_s)
        else:
            amt_v = cod_v - fee_v
            self.amount.set(str(amt_v))

        base = copy.deepcopy(self.edited if self.edited is not None else self.opened["records"])
        base.append({"tracking_id": tid, "cod": cod_v, "shipping_fee": fee_v, "shop_amount": amt_v})
        validate(base)
        self.edited = base
        checks = self._evaluate_edited_checks()
        self.render(self.edited, checks)
        new_idx = len(self.edited) - 1
        if str(new_idx) in self.table.get_children():
            self.table.see(str(new_idx))
        self.copy_tid.set("")
        self.copy_cod.set("")
        self.fee.set("")
        self.amount.set("")
        self.selected_row_var.set(f"Thêm dòng mới · Gợi ý mã: {self._next_suggested_tid(self.edited)}")
        self._tampered_version = self.opened["metadata"]["version"]
        self._tampered_records = copy.deepcopy(self.edited)
        self.status.set(f"Đã thêm {tid} vào bản sao ({len(self.edited)} đơn). Bấm 'Chốt phiên' ở thanh trên để tạo version mới.")
        self._refresh_ui()

    def remove_copy_row(self):
        """Xóa dòng đang chọn khỏi bản sao để chuẩn bị chốt phiên tiếp theo."""
        if self.opened is None or not all(self.opened["valid"]):
            raise ValueError("Hãy mở một phiên hợp lệ trước khi xóa dòng.")
        sel = self.table.selection()
        if not sel:
            raise ValueError("Hãy chọn một dòng trong bảng để xóa.")
        idx = int(sel[0])
        base = copy.deepcopy(self.edited if self.edited is not None else self.opened["records"])
        if len(base) <= 1:
            raise ValueError("Phiên đối soát phải có ít nhất 1 vận đơn.")
        if not 0 <= idx < len(base):
            raise ValueError("Vị trí dòng không hợp lệ.")
        removed = base.pop(idx)
        validate(base)
        self.edited = base
        checks = self._evaluate_edited_checks()
        self.render(self.edited, checks)
        children = self.table.get_children()
        if children:
            self.table.selection_set(children[0])
            self._on_table_select()
        self._tampered_version = self.opened["metadata"]["version"]
        self._tampered_records = copy.deepcopy(self.edited)
        self.status.set(f"Đã xóa {removed['tracking_id']} khỏi bản sao (còn {len(self.edited)} đơn). Bấm 'Chốt phiên' ở thanh trên để tạo version mới.")
        self._refresh_ui()

    def new_version(self):
        if self.edited is None:
            raise ValueError("Hãy kiểm tra sửa, thêm hoặc xóa dòng trong bản sao trước khi tạo phiên bản mới.")
        private, public = self.signing_keys()
        meta = self.opened["metadata"]
        package = session.seal(
            self.edited, meta["session_id"], meta["shop_id"],
            self.key("shop_public.pem"), private, self.package, public,
        )
        self.validate_output(package)
        if self.save_package(package):
            previous = self.package
            self.show_package(package, previous)
            self.status.set(f"Đã chốt phiên bản v{package['metadata']['version']}. Liên kết khớp; file cũ giữ nguyên.")

    def _build_commit_plan(self):
        if self.edited is not None and self.opened is not None and self.package is not None:
            validate(self.edited)
            meta = self.opened["metadata"]
            cur_ver = meta["version"]
            latest_ver = max(self.version_history.keys()) if self.version_history else cur_ver
            records = self.edited
            return {
                "mode": "new_version",
                "session_id": meta["session_id"],
                "shop_id": meta["shop_id"],
                "cur_ver": cur_ver,
                "next_ver": cur_ver + 1,
                "latest_ver": latest_ver,
                "is_old_base": cur_ver < latest_ver,
                "count": len(records),
                "total_cod": sum(r["cod"] for r in records),
                "source_label": f"nối từ v{cur_ver}",
            }
        csv_file = self.csv_path.get().strip()
        if csv_file:
            records = read_csv(csv_file)
            sid = self.session_id.get().strip()
            shid = self.shop_id.get().strip()
            if not sid or not shid:
                raise ValueError("Mã phiên và Mã shop không được rỗng.")
            return {
                "mode": "seal_csv",
                "session_id": sid,
                "shop_id": shid,
                "cur_ver": None,
                "next_ver": 1,
                "latest_ver": 1,
                "is_old_base": False,
                "count": len(records),
                "total_cod": sum(r["cod"] for r in records),
                "source_label": f"từ CSV {Path(csv_file).name}",
            }
        if self.opened is not None:
            raise ValueError("Chưa có thay đổi nào ở phiên hiện tại để tạo version mới. Hãy sửa/thêm/xóa dòng ở Tổng quan hoặc nạp CSV mới ở Khóa & CSV.")
        raise ValueError("Hãy chọn file CSV ở mục Khóa & CSV trước khi chốt phiên.")

    def commit_session(self):
        plan = self._build_commit_plan()
        if getattr(self, "_ui_ready", False):
            lines = [
                "Thao tác này sẽ ký số RSA-PSS, mã hóa AES-256-GCM và tạo file phiên mới.",
                "",
                f"• Phiên / Shop : {plan['session_id']} · {plan['shop_id']}",
                f"• Phiên bản mới: v{plan['next_ver']} ({plan['source_label']})",
                f"• Số vận đơn   : {plan['count']}",
                f"• Tổng tiền COD: {helpers.format_vnd(plan['total_cod'])}",
            ]
            if plan["is_old_base"]:
                lines.append("")
                lines.append(
                    f"Lưu ý: Bạn đang tạo v{plan['next_ver']} từ bản cũ v{plan['cur_ver']} "
                    f"(chuỗi hiện đã có tới v{plan['latest_ver']})."
                )
            if not messagebox.askyesno("Xác nhận chốt phiên", "\n".join(lines), parent=self):
                return
        if plan["mode"] == "new_version":
            self.new_version()
        else:
            self.seal_csv()

    # ------------------------------------------------------------------
    # QUẢN LÝ CHUỖI VERSION & TRANG THỰC NGHIỆM BÁO
    # ------------------------------------------------------------------
    def _measure_single_package_ms(self, records, meta, repeats=5):
        """Đo thời gian thực thi (ms) của phép băm Merkle + mã hóa AES+RSA trên tập bản ghi của phiên."""
        return self._measure_version_benchmarks(records, meta, repeats_aes=repeats, repeats_tf=0)["project_ms"]

    def _measure_version_benchmarks(self, records, meta, repeats_aes=5, repeats_tf=3):
        """Đo thời gian thực thi thực tế (ms) của AES+RSA+Merkle, AES+RSA và Twofish+ElGamal."""
        valid_records = [r for r in records if isinstance(r, dict)]
        if not valid_records:
            raise ValueError("Phiên không có bản ghi hợp lệ để đo thời gian thực thi.")
        shop_pub = self.key("shop_public.pem")
        count = len(valid_records)
        encoded_records = [canonical(r) for r in valid_records]
        aad_list = [
            canonical({"session_id": meta["session_id"], "shop_id": meta["shop_id"], "version": meta["version"], "index": i})
            for i in range(count)
        ]

        repeats_aes = max(1, int(repeats_aes))
        t0 = time.perf_counter()
        for _ in range(repeats_aes):
            inputs = [record_bytes(r, meta, i) for i, r in enumerate(valid_records)]
            root, proofs = integrity.merkle(inputs)
            for i in range(count):
                crypto.encrypt(encoded_records[i], shop_pub, aad_list[i])
                integrity.verify_proof(inputs[i], i, count, proofs[i], root)
        project_ms = round(((time.perf_counter() - t0) * 1000.0) / repeats_aes, 3)

        t1 = time.perf_counter()
        for _ in range(repeats_aes):
            for i in range(count):
                crypto.encrypt(encoded_records[i], shop_pub, aad_list[i])
        aes_rsa_ms = round(((time.perf_counter() - t1) * 1000.0) / repeats_aes, 3)

        twofish_elgamal_ms = None
        if repeats_tf > 0:
            if not getattr(self, "_elgamal_public", None):
                self._elgamal_private, self._elgamal_public = twofish_elgamal.generate_keypair()
            elgamal_pub = self._elgamal_public
            repeats_tf = max(1, int(repeats_tf))
            t2 = time.perf_counter()
            for _ in range(repeats_tf):
                inputs = [record_bytes(r, meta, i) for i, r in enumerate(valid_records)]
                root, proofs = integrity.merkle(inputs)
                for i in range(count):
                    twofish_elgamal.encrypt(encoded_records[i], elgamal_pub, aad_list[i])
                    integrity.verify_proof(inputs[i], i, count, proofs[i], root)
            twofish_elgamal_ms = round(((time.perf_counter() - t2) * 1000.0) / repeats_tf, 3)

        return {
            "project_ms": project_ms,
            "aes_rsa_ms": aes_rsa_ms,
            "twofish_elgamal_ms": twofish_elgamal_ms,
        }

    def _record_version_in_history(self, package, opened):
        meta = opened["metadata"]
        # Nếu đổi sang session_id / shop_id khác thì làm mới lịch sử
        if self.version_history:
            any_entry = next(iter(self.version_history.values()))
            old_meta = any_entry["opened"]["metadata"]
            if (old_meta["session_id"], old_meta["shop_id"]) != (meta["session_id"], meta["shop_id"]):
                self.version_history.clear()
                self._tampered_version = None
                self._tampered_records = None
        ver = meta["version"]
        existing = self.version_history.get(ver, {})
        benchmarks = existing.get("benchmarks")
        if benchmarks is None:
            try:
                benchmarks = self._measure_version_benchmarks(opened["records"], meta)
            except Exception:
                benchmarks = None
        elapsed_ms = benchmarks["project_ms"] if benchmarks else existing.get("elapsed_ms")
        self.version_history[ver] = {
            "package": copy.deepcopy(package),
            "opened": copy.deepcopy(opened),
            "elapsed_ms": elapsed_ms,
            "benchmarks": benchmarks,
        }

    def _discover_folder_versions(self, folder, ref_package):
        """Tự động tìm các file JSON cùng session_id & shop_id trong thư mục để hiển thị đủ chuỗi version."""
        if not folder or not Path(folder).is_dir():
            return
        ref_meta = ref_package.get("metadata", {})
        sid, shid = ref_meta.get("session_id"), ref_meta.get("shop_id")
        if not sid or not shid:
            return
        try:
            shop_priv = self.key("shop_private.pem", True)
            issuer_pub = self.key("issuer_public.pem")
        except Exception:
            return
        for json_file in sorted(Path(folder).glob("*.json")):
            try:
                pkg = storage.read_json(json_file)
                if pkg.get("format") != "cod-session-v1":
                    continue
                m = pkg.get("metadata", {})
                if (m.get("session_id"), m.get("shop_id")) != (sid, shid):
                    continue
                opened = session.open_session(pkg, shop_priv, issuer_pub)
                if all(opened["valid"]):
                    self._record_version_in_history(pkg, opened)
            except Exception:
                continue

    def load_version_files(self):
        """Cho phép chọn nhiều file JSON phiên đối soát cùng lúc để nạp vào bảng kiểm tra toàn vẹn."""
        paths = filedialog.askopenfilenames(
            title="Chọn các file phiên đối soát (.JSON)",
            filetypes=[("JSON", "*.json")],
            parent=self,
        )
        if not paths:
            return
        shop_priv = self.key("shop_private.pem", True)
        issuer_pub = self.key("issuer_public.pem")
        loaded_pkgs = []
        for p in paths:
            pkg = storage.read_json(p)
            opened = session.open_session(pkg, shop_priv, issuer_pub)
            self._record_version_in_history(pkg, opened)
            loaded_pkgs.append((opened["metadata"]["version"], pkg))
        if loaded_pkgs:
            loaded_pkgs.sort(key=lambda x: x[0])
            latest_ver, latest_pkg = loaded_pkgs[-1]
            prev_pkg = self.version_history.get(latest_ver - 1, {}).get("package")
            self.show_package(latest_pkg, prev_pkg)
            self.status.set(f"Đã nạp {len(loaded_pkgs)} version vào danh sách thực nghiệm.")
            self._refresh_paper_exp_page()

    def clear_version_history(self):
        self.version_history.clear()
        self._tampered_version = None
        self._tampered_records = None
        if self.package and self.opened:
            self._record_version_in_history(self.package, self.opened)
        self._refresh_paper_exp_page()

    def activate_selected_version(self):
        """Mở version đang chọn trong bảng 'Kiểm tra toàn vẹn của các phiên' sang trang Tổng quan."""
        sel = self.table_51.selection()
        if not sel:
            raise ValueError("Hãy chọn một version trong danh sách.")
        self._activate_version(int(sel[0]))

    def go_to_latest_version(self):
        """Chuyển nhanh về phiên bản mới nhất trong chuỗi đã nạp."""
        if not self.version_history:
            raise ValueError("Chưa có chuỗi phiên bản nào.")
        latest_ver = max(self.version_history.keys())
        self._activate_version(latest_ver, custom_status=f"Đã chuyển về phiên bản mới nhất v{latest_ver}.")

    def _activate_version(self, ver, custom_status=None):
        entry = self.version_history.get(ver)
        if not entry:
            raise ValueError("Không tìm thấy dữ liệu của version này.")
        prev_pkg = self.version_history.get(ver - 1, {}).get("package")

        if ver == getattr(self, "_tampered_version", None) and getattr(self, "_tampered_records", None) is not None:
            tampered_copy = copy.deepcopy(self._tampered_records)
            self.show_package(entry["package"], prev_pkg, preserve_tamper=True)
            self.edited = tampered_copy
            if hasattr(self, "status_filter"):
                self.status_filter.set("all")
            if hasattr(self, "search_query"):
                self.search_query.set("")
            checks = self._evaluate_edited_checks()
            self.render(self.edited, checks)
            first_bad = next((i for i, ok in enumerate(checks) if not ok), 0)
            if not hasattr(self.table, "get_children") or str(first_bad) in self.table.get_children():
                self.table.selection_set(str(first_bad))
            if hasattr(self, "_on_table_select"):
                self._on_table_select()
            if getattr(self, "_ui_ready", False):
                self._refresh_ui()
            if hasattr(self, "switch_page"):
                self.switch_page("dashboard")
            bad_count = sum(1 for ok in checks if not ok)
            self.status.set(
                f"Đang mở v{ver} với bản sao đang bị sửa ({bad_count} dòng lệch). "
                "Bấm 'Khôi phục gốc' nếu muốn hoàn tác."
            )
            return

        self.show_package(entry["package"], prev_pkg, preserve_tamper=True)
        if hasattr(self, "switch_page"):
            self.switch_page("dashboard")
        if custom_status:
            self.status.set(custom_status)
            return
        tampered_v = getattr(self, "_tampered_version", None)
        if tampered_v is not None and ver > tampered_v:
            self.status.set(f"Đang mở v{ver} tại Tổng quan (phiên này bị ảnh hưởng liên đới do v{tampered_v} đã bị sửa).")
        else:
            self.status.set(f"Đang mở v{ver} tại Tổng quan. Hãy chọn một dòng và bấm 'Kiểm tra sửa' rồi quay lại 'Thực nghiệm báo'.")

    def _refresh_paper_exp_page(self):
        tbl51 = getattr(self, "table_51", None)
        if not tbl51:
            return
        tbl51.delete(*tbl51.get_children())
        versions = sorted(self.version_history.keys())

        if not versions:
            self.integrity_hint_var.set("Chưa có phiên nào. Hãy tạo hoặc mở các version (v1..v10) để kiểm tra tính toàn vẹn.")
            self.refresh_efficiency_section()
            return

        tampered_v = self._tampered_version
        tampered_recs = getattr(self, "_tampered_records", None)
        broken_from = tampered_v

        # Kiểm tra cả liên kết previous_hash thực tế giữa các version đã nạp
        prev_running_hash = b"\x00" * 32
        for idx, ver in enumerate(versions):
            entry = self.version_history[ver]
            pkg = entry["package"]
            opened = entry["opened"]
            meta = opened["metadata"]

            # Nếu đây là version đang bị chỉnh sửa bản sao ở Tổng quan
            is_active_tampered = (tampered_v is not None and ver == tampered_v and tampered_recs is not None)
            active_records = tampered_recs if is_active_tampered else opened["records"]

            # Kiểm tra liên kết previous_hash với version ngay trước (nếu có trong danh sách)
            link_broken = False
            if ver > 1 and (ver - 1) in self.version_history:
                prev_pkg = self.version_history[ver - 1]["package"]
                if meta.get("previous_hash") != integrity.session_hash(prev_pkg):
                    link_broken = True
                    if broken_from is None or ver < broken_from:
                        broken_from = ver

            # Tính hash chuỗi tích lũy qua các version (nếu version bị sửa thì hash chuỗi từ đó trở đi thay đổi)
            rec_inputs = [record_bytes(r, meta, i) for i, r in enumerate(active_records) if r is not None]
            cur_merkle_root = integrity.merkle(rec_inputs)[0] if rec_inputs else "0" * 64
            prev_running_hash = integrity.digest(prev_running_hash + bytes.fromhex(cur_merkle_root))
            chain_hash_hex = prev_running_hash.hex()

            tids = [r["tracking_id"] for r in active_records if isinstance(r, dict) and "tracking_id" in r]
            if len(tids) <= 3:
                orders_str = f"{', '.join(tids)} ({len(tids)} đơn)"
            else:
                orders_str = f"{tids[0]}..{tids[-1]} ({len(tids)} đơn)"

            if is_active_tampered:
                verify_txt = "✕ Không khớp (Gốc bị sửa)"
                tag = "invalid_root"
            elif (broken_from is not None and ver > broken_from) or link_broken:
                verify_txt = "✕ Không khớp"
                tag = "invalid_chain"
            else:
                verify_txt = "✓ Hợp lệ"
                tag = "valid" if idx % 2 == 0 else "valid_alt"

            tbl51.insert(
                "", "end", iid=str(ver),
                values=(f"v{ver}", orders_str, chain_hash_hex[:24] + "…", verify_txt),
                tags=(tag,),
            )

        if tampered_v is not None:
            affected = [f"v{v}" for v in versions if v >= tampered_v]
            self.integrity_hint_var.set(
                f"CẢNH BÁO: Version gốc bị chỉnh sửa là v{tampered_v} → làm đứt gãy chuỗi băm và vô hiệu hóa {len(affected)} version ({', '.join(affected)})."
            )
        else:
            self.integrity_hint_var.set(
                f"Đang hiển thị {len(versions)} version ({', '.join(f'v{v}' for v in versions)}): Tất cả đều Hợp lệ. Nháy đúp vào 1 version để mở sang Tổng quan thử sửa."
            )

        self.refresh_efficiency_section()

    def measure_and_refresh_efficiency(self):
        """Đo lại thời gian thực thi thực tế của từng phiên đang có và cập nhật bảng/biểu đồ."""
        if not self.version_history:
            self.refresh_efficiency_section(remeasure=False)
            raise ValueError("Chưa có phiên nào để đo. Hãy chốt phiên mới hoặc nạp các file phiên (.JSON) trước.")
        self.refresh_efficiency_section(remeasure=True)
        self.status.set(f"Đã đo thực tế AES+RSA và Twofish+ElGamal cho {len(self.version_history)} phiên.")

    def refresh_efficiency_section(self, remeasure=False):
        """Cập nhật bảng và biểu đồ Thời gian thực thi thực tế của từng phiên."""
        tbl52 = getattr(self, "table_52", None)
        if not tbl52:
            return
        tbl52.delete(*tbl52.get_children())

        versions = sorted(self.version_history.keys())
        if not versions:
            if getattr(self, "eff_chart", None):
                self.eff_chart.set_rows([])
            return

        rows = []
        for ver in versions:
            entry = self.version_history[ver]
            opened = entry["opened"]
            meta = opened["metadata"]
            records = opened["records"]
            if remeasure:
                entry["benchmarks"] = self._measure_version_benchmarks(records, meta)
                entry["elapsed_ms"] = entry["benchmarks"]["project_ms"]
            elif entry.get("benchmarks") is None:
                try:
                    entry["benchmarks"] = self._measure_version_benchmarks(records, meta)
                    entry["elapsed_ms"] = entry["benchmarks"]["project_ms"]
                except Exception:
                    entry["benchmarks"] = None

            b = entry.get("benchmarks") or {}
            proj_ms = b.get("project_ms")
            aes_ms = b.get("aes_rsa_ms")
            tf_ms = b.get("twofish_elgamal_ms")

            rows.append({
                "block_count": ver,
                "record_count": len(records),
                "project_ms": proj_ms,
                "aes_rsa_ms": aes_ms,
                "twofish_elgamal_ms": tf_ms,
            })
            tbl52.insert(
                "", "end",
                values=(
                    f"v{ver}",
                    str(len(records)),
                    f"{proj_ms:.3f}" if proj_ms is not None else "—",
                    f"{aes_ms:.3f}" if aes_ms is not None else "—",
                    f"{tf_ms:.3f}" if tf_ms is not None else "—",
                ),
            )
        if getattr(self, "eff_chart", None):
            self.eff_chart.set_rows(rows)

    # ------------------------------------------------------------------
    # CÁC CHỨC NĂNG BỔ TRỢ CỐT LÕI
    # ------------------------------------------------------------------
    def auto_calc_amount(self):
        records, _ = self._current_records_and_checks()
        sel = self.table.selection()
        cod_s = self.copy_cod.get().strip() if hasattr(self, "copy_cod") else ""
        if cod_s and cod_s.isascii() and cod_s.isdigit():
            cod_val = int(cod_s)
        elif sel and records and 0 <= int(sel[0]) < len(records) and records[int(sel[0])] is not None:
            cod_val = records[int(sel[0])]["cod"]
        else:
            raise ValueError("Hãy chọn một vận đơn hoặc nhập số tiền COD trước.")

        fee_s = self.fee.get().strip()
        if not fee_s.isascii() or not fee_s.isdigit():
            raise ValueError("Phí ship phải là số nguyên không âm.")
        fee_v = int(fee_s)
        if fee_v > cod_val:
            raise ValueError("Phí ship không được lớn hơn tiền COD.")
        self.amount.set(str(cod_val - fee_v))
        self.status.set(f"Đã tự tính tiền shop nhận: {helpers.format_vnd(cod_val - fee_v)}.")

    def reset_tamper(self):
        if self.opened is None:
            raise ValueError("Chưa có phiên nào được mở.")
        self.edited = None
        self._tampered_version = None
        self._tampered_records = None
        self.render(self.opened["records"], self.opened["valid"])
        if hasattr(self.table, "get_children"):
            children = self.table.get_children()
            if children:
                self.table.selection_set(children[0])
                if hasattr(self, "_on_table_select"):
                    self._on_table_select()
        self.status.set("Đã khôi phục về dữ liệu phiên gốc.")
        if getattr(self, "_ui_ready", False):
            self._refresh_ui()

    def _refresh_key_inspector(self):
        box = getattr(self, "key_status_box", None)
        if not box:
            return
        for child in box.winfo_children():
            child.destroy()
        info = helpers.inspect_key_dir(self.key_dir.get())
        for fname, desc, is_priv in (
            ("issuer_private.pem", "Khóa riêng Bên phát hành", True),
            ("issuer_public.pem", "Khóa công khai Bên phát hành", False),
            ("shop_private.pem", "Khóa riêng Shop", True),
            ("shop_public.pem", "Khóa công khai Shop", False),
        ):
            ok = info["files"][fname]
            row_bg = PALETTE["warning_soft"] if (ok and is_priv) else PALETTE["surface_alt"]
            rbox = RoundedBox(box, bg_fill=row_bg, outer_bg=PALETTE["surface"], radius=9, padx=10, pady=6)
            rbox.pack(fill="x", pady=2)
            tk.Label(rbox.body, text="✓" if ok else "✕", bg=row_bg, fg=PALETTE["success"] if ok else PALETTE["danger"], font=(self.font_family, 9, "bold")).pack(side="left", padx=(0, 8))
            tk.Label(rbox.body, text=f"{fname} ({desc})", bg=row_bg, fg=PALETTE["text"], font=(self.font_family, 9)).pack(side="left")
            if ok and is_priv:
                badge_txt, badge_bg, badge_fg = "🔒 Bí mật · Không chia sẻ", "#FEF3C7", PALETTE["warning_dark"]
            elif ok:
                badge_txt, badge_bg, badge_fg = "Công khai · Có sẵn", PALETTE["success_soft"], PALETTE["success_dark"]
            else:
                badge_txt, badge_bg, badge_fg = "Thiếu", PALETTE["danger_soft"], PALETTE["danger_dark"]
            tk.Label(rbox.body, text=badge_txt, bg=badge_bg, fg=badge_fg, font=(self.font_family, 8, "bold"), padx=8, pady=2).pack(side="right")

        has_any_key = any(info["files"].values())
        if hasattr(self, "create_keys_btn"):
            self.create_keys_btn.set_disabled(has_any_key)
        if hasattr(self, "key_guard_var"):
            if has_any_key:
                self.key_guard_var.set("Thư mục đã có khóa — nút 'Tạo khóa' đã khóa để tránh ghi đè khóa riêng cũ. Chọn thư mục trống nếu muốn tạo mới.")
            else:
                self.key_guard_var.set("")
        if hasattr(self, "key_pair_status_var"):
            if info["ready"]:
                self.key_pair_status_var.set("Cặp khóa Issuer: ✓ Khớp · Cặp khóa Shop: ✓ Khớp")
            elif info["error"]:
                self.key_pair_status_var.set(f"Lỗi kiểm tra khóa: {info['error']}")
            elif has_any_key:
                iss = "✓ Khớp" if info["issuer_pair_ok"] else "✕ Thiếu/lệch"
                shp = "✓ Khớp" if info["shop_pair_ok"] else "✕ Thiếu/lệch"
                self.key_pair_status_var.set(f"Cặp khóa Issuer: {iss} · Cặp khóa Shop: {shp}")
            else:
                self.key_pair_status_var.set("Chưa có bộ khóa RSA-2048 trong thư mục đã chọn.")
        self.issuer_fp_var.set(info["issuer_fingerprint"] or "Chưa có issuer_public.pem")
        self.shop_fp_var.set(info["shop_fingerprint"] or "Chưa có shop_public.pem")

    def _load_csv_preview(self, path):
        try:
            self.csv_preview_rows = read_csv(path)
        except Exception as exc:
            self.csv_preview_rows = []
            messagebox.showerror("CSV không hợp lệ", str(exc), parent=self)
        self._render_csv_preview()

    def _render_csv_preview(self):
        tbl = getattr(self, "csv_table", None)
        if not tbl:
            return
        tbl.delete(*tbl.get_children())
        empty_lbl = getattr(self, "csv_empty_lbl", None)
        if self.csv_preview_rows:
            if empty_lbl:
                empty_lbl.place_forget()
            for i, rec in enumerate(self.csv_preview_rows):
                tbl.insert("", "end", iid=str(i), values=(
                    rec["tracking_id"], helpers.format_vnd(rec["cod"]),
                    helpers.format_vnd(rec["shipping_fee"]), helpers.format_vnd(rec["shop_amount"]),
                ))
        elif empty_lbl:
            if self.opened is not None:
                meta = self.opened["metadata"]
                msg = (
                    f"Chưa nạp file CSV đầu vào.\n"
                    f"Phiên đang mở ({meta['session_id']} · v{meta['version']}, {len(self.opened['records'])} vận đơn) "
                    f"là dữ liệu đã giải mã từ JSON.\n"
                    f"Chọn file CSV hoặc bấm 'Dùng mẫu' để nạp dữ liệu mới."
                )
            else:
                msg = "Chưa nạp CSV: chọn file từ máy hoặc bấm 'Dùng mẫu' để xem trước."
            empty_lbl.configure(text=msg)
            empty_lbl.place(relx=0.5, rely=0.5, anchor="center")

    def run_attack_simulation(self, attack_type):
        if self.package is None:
            raise ValueError("Hãy chốt hoặc mở một phiên JSON trước khi mô phỏng tấn công.")
        result = helpers.simulate_attack(
            self.package, self.key("shop_private.pem", True), self.key("issuer_public.pem"), attack_type, index=0,
        )
        ts = datetime.now().strftime("%H:%M:%S")
        lines = [
            f"[{ts}] {result['attack']}",
            f"  Kết quả    : {'ĐÃ PHÁT HIỆN ✓' if result['detected'] else 'KHÔNG PHÁT HIỆN ✕'}",
            f"  Lớp bảo vệ : {result['layer']}",
            f"  Chi tiết   : {result['detail']}",
        ]
        if result["valid"]:
            flags = ", ".join(f"#{i + 1}:{'OK' if ok else 'LỖI'}" for i, ok in enumerate(result["valid"]))
            lines.append(f"  Từng dòng  : [{flags}]")
        lines.append("")
        self.attack_output.configure(state="normal")
        self.attack_output.insert("end", "\n".join(lines) + "\n")
        self.attack_output.see("end")
        self.attack_output.configure(state="disabled")

    def _clear_attack_output(self):
        self.attack_output.configure(state="normal")
        self.attack_output.delete("1.0", "end")
        self.attack_output.configure(state="disabled")

    def _format_chain_status(self, opened):
        if not opened:
            return "Chưa mở phiên", "idle"
        meta = opened["metadata"]
        ver = meta["version"]
        chain = opened.get("chain")
        if chain == "khop" or (ver > 1 and (ver - 1) in self.version_history and meta.get("previous_hash") == integrity.session_hash(self.version_history[ver - 1]["package"])):
            return f"✓ Khớp v{ver - 1}", "ok"
        if chain == "khong co phien truoc":
            return "Không có (phiên v1 đầu tiên)", "idle"
        return "Chưa đối chiếu phiên trước", "warn"

    @staticmethod
    def _build_diff_rows(old_records, new_records):
        diff = helpers.diff_sessions(old_records, new_records)
        field_labels = {
            "cod": "Tiền COD",
            "shipping_fee": "Phí ship",
            "shop_amount": "Shop nhận",
        }
        rows = []
        for item in diff["changed"]:
            for field, d in item["changes"].items():
                sign = "+" if d["delta"] > 0 else ""
                rows.append((
                    item["tracking_id"],
                    field_labels.get(field, field),
                    helpers.format_vnd(d["old"]),
                    helpers.format_vnd(d["new"]),
                    f"{sign}{helpers.format_vnd(d['delta'])}",
                    "changed",
                ))
        for rec in diff["added"]:
            rows.append((
                rec["tracking_id"],
                "Thêm mới",
                "—",
                helpers.format_vnd(rec["cod"]),
                f"+{helpers.format_vnd(rec['cod'])}",
                "added",
            ))
        for rec in diff["removed"]:
            rows.append((
                rec["tracking_id"],
                "Đã xóa",
                helpers.format_vnd(rec["cod"]),
                "—",
                f"-{helpers.format_vnd(rec['cod'])}",
                "removed",
            ))
        return rows, diff

    def _refresh_merkle_and_diff(self):
        cv = getattr(self, "merkle_canvas", None)
        if not cv:
            return
        if not self.opened or not self.package:
            cv.set_tree(None)
            self.merkle_detail_var.set("Chưa mở phiên nào.")
            self.prev_hash_var.set("Không có")
            self.sess_hash_var.set("—")
            self.prev_chain_badge.configure(text="Chờ mở phiên", bg="#E2E8F0", fg=PALETTE["text_muted"])
            self.sess_meta_badge.configure(text="—")
            self.copy_prev_hash_btn.set_disabled(True)
            self.copy_sess_hash_btn.set_disabled(True)
            if hasattr(self, "merkle_ver_table"):
                self.merkle_ver_table.delete(*self.merkle_ver_table.get_children())
            if hasattr(self, "diff_from_cb"):
                self.diff_from_cb.configure(values=[])
                self.diff_to_cb.configure(values=[])
                self.diff_from_var.set("")
                self.diff_to_var.set("")
            self._populate_diff_table([], "Chưa mở phiên nào.")
            return

        tree = helpers.build_merkle_tree_view(self.opened["records"], self.opened["metadata"])
        cv.set_tree(tree, selected_leaf=0)
        if tree:
            self._on_merkle_leaf_selected(0)
        else:
            self.merkle_detail_var.set("Không thể dựng cây Merkle vì có bản ghi không giải mã được.")

        meta = self.opened["metadata"]
        sess_hash = integrity.session_hash(self.package)
        prev_hash = meta.get("previous_hash")
        self.prev_hash_var.set(f"{prev_hash[:26]}…" if prev_hash else "Không có (phiên đầu tiên)")
        self.sess_hash_var.set(f"{sess_hash[:26]}…")
        self.copy_prev_hash_btn.set_disabled(not bool(prev_hash))
        self.copy_sess_hash_btn.set_disabled(False)
        self.sess_meta_badge.configure(text=f"{meta['session_id']} · v{meta['version']}")

        badge_txt, badge_state = self._format_chain_status(self.opened)
        badge_styles = {
            "ok": (PALETTE["success_soft"], PALETTE["success_dark"]),
            "warn": (PALETTE["warning_soft"], PALETTE["warning_dark"]),
            "idle": ("#E2E8F0", PALETTE["text_muted"]),
        }
        bg, fg = badge_styles[badge_state]
        self.prev_chain_badge.configure(text=badge_txt, bg=bg, fg=fg)

        # Cập nhật bảng danh sách phiên bản & combobox so sánh
        versions = sorted(self.version_history.keys())
        if not versions:
            versions = [meta["version"]]
        if hasattr(self, "merkle_ver_table"):
            self.merkle_ver_table.delete(*self.merkle_ver_table.get_children())
            for v in versions:
                entry = self.version_history.get(v)
                if entry:
                    rec_cnt = entry["opened"]["metadata"]["record_count"]
                    link_txt, link_st = self._format_chain_status(entry["opened"])
                else:
                    rec_cnt = meta["record_count"]
                    link_txt, link_st = badge_txt, badge_state
                tag = "cur" if v == meta["version"] else ("ok" if link_st == "ok" else "warn")
                self.merkle_ver_table.insert("", "end", iid=str(v), values=(f"v{v}", str(rec_cnt), link_txt), tags=(tag,))

        ver_labels = [f"v{v}" for v in versions]
        self.diff_from_cb.configure(values=ver_labels)
        self.diff_to_cb.configure(values=ver_labels)
        cur_label = f"v{meta['version']}"
        prev_candidates = [v for v in versions if v < meta["version"]]
        if self.previous_opened:
            self.diff_from_var.set(f"v{self.previous_opened['metadata']['version']}")
            self.diff_to_var.set(cur_label)
        elif prev_candidates:
            self.diff_from_var.set(f"v{prev_candidates[-1]}")
            self.diff_to_var.set(cur_label)
        else:
            self.diff_from_var.set(ver_labels[0])
            self.diff_to_var.set(cur_label)
        self._render_selected_diff()

    def _on_merkle_ver_select(self, _event=None):
        sel = self.merkle_ver_table.selection()
        if not sel:
            return
        ver = int(sel[0])
        versions = sorted(self.version_history.keys())
        prev_candidates = [v for v in versions if v < ver]
        self.diff_to_var.set(f"v{ver}")
        if prev_candidates:
            self.diff_from_var.set(f"v{prev_candidates[-1]}")
        elif versions:
            self.diff_from_var.set(f"v{versions[0]}")
        self._render_selected_diff()

    def _render_selected_diff(self):
        if not hasattr(self, "diff_table"):
            return
        from_s = self.diff_from_var.get().lstrip("v")
        to_s = self.diff_to_var.get().lstrip("v")
        if not from_s.isdigit() or not to_s.isdigit():
            self._populate_diff_table([], "Chọn 2 phiên bản để xem so sánh.")
            return
        v_from, v_to = int(from_s), int(to_s)
        old_rec = self._records_for_version(v_from)
        new_rec = self._records_for_version(v_to)
        if old_rec is None or new_rec is None:
            self._populate_diff_table([], "Chưa đủ dữ liệu hai phiên bản — bấm 'Đối chiếu phiên trước' hoặc nạp thêm JSON.")
            return
        if v_from == v_to:
            self._populate_diff_table([], f"Đang chọn cùng phiên bản v{v_to}. Hãy chọn 2 phiên bản khác nhau để so sánh.")
            return
        rows, diff = self._build_diff_rows(old_rec, new_rec)
        summary = f"v{v_from} → v{v_to} · Sửa: {len(diff['changed'])} · Thêm: {len(diff['added'])} · Xóa: {len(diff['removed'])}"
        if not rows:
            self._populate_diff_table([], f"v{v_from} → v{v_to}: Không có thay đổi số liệu.")
        else:
            self._populate_diff_table(rows, summary)

    def _records_for_version(self, ver):
        if ver in self.version_history:
            return self.version_history[ver]["opened"]["records"]
        if self.opened and self.opened["metadata"]["version"] == ver:
            return self.opened["records"]
        if self.previous_opened and self.previous_opened["metadata"]["version"] == ver:
            return self.previous_opened["records"]
        return None

    def _populate_diff_table(self, rows, summary_text):
        self.diff_summary_var.set(summary_text)
        self.diff_table.delete(*self.diff_table.get_children())
        if not rows:
            self.diff_table.insert("", "end", values=("—", summary_text, "—", "—", "—"), tags=("empty",))
            return
        for tracking, field, old_v, new_v, delta_v, tag in rows:
            self.diff_table.insert("", "end", values=(tracking, field, old_v, new_v, delta_v), tags=(tag,))

    def _on_merkle_leaf_selected(self, idx):
        if not self.opened or not self.package:
            return
        records = self.opened["records"]
        if not 0 <= idx < len(records) or records[idx] is None:
            return
        proof = self.package["records"][idx]["proof"]
        steps = " → ".join(f"[{s['side'][0].upper()}:{s['hash'][:10]}…]" for s in proof) or "(1 lá)"
        self.merkle_detail_var.set(f"L{idx} ({records[idx]['tracking_id']}) | Proof: {steps} | Root: {self.opened['metadata']['merkle_root'][:22]}…")

    def copy_prev_hash(self):
        if not self.opened or not self.opened["metadata"].get("previous_hash"):
            raise ValueError("Phiên này chưa có hash phiên trước.")
        self._copy_text(self.opened["metadata"]["previous_hash"], "Hash phiên trước")

    def copy_session_hash(self):
        if not self.package:
            raise ValueError("Chưa mở phiên nào.")
        self._copy_text(integrity.session_hash(self.package), "Hash phiên này")

    def copy_merkle_root(self):
        if not self.opened:
            raise ValueError("Chưa mở phiên nào.")
        self._copy_text(self.opened["metadata"]["merkle_root"], "Merkle Root")

    def _copy_text(self, text, label):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status.set(f"Đã sao chép {label} vào clipboard.")

    def _records_for_csv_save(self):
        if self.edited is not None:
            validate(self.edited)
            return self.edited
        if self.opened is not None and all(self.opened["valid"]):
            return self.opened["records"]
        if getattr(self, "csv_preview_rows", None):
            validate(self.csv_preview_rows)
            return self.csv_preview_rows
        raise ValueError("Chưa có dữ liệu hợp lệ để lưu CSV.")

    def export_decrypted_csv(self):
        records = self._records_for_csv_save()
        path = filedialog.asksaveasfilename(title="Lưu file CSV", defaultextension=".csv", filetypes=[("CSV", "*.csv")], parent=self)
        if path:
            write_csv(path, records)
            self.status.set(f"Đã lưu {len(records)} vận đơn ra {Path(path).name}.")

    def export_report_txt(self):
        if not self.package or not self.opened:
            raise ValueError("Chưa mở phiên nào để xuất báo cáo.")
        path = filedialog.asksaveasfilename(title="Lưu báo cáo kiểm toán (.txt)", defaultextension=".txt", filetypes=[("Text", "*.txt")], parent=self)
        if path:
            _, text = helpers.build_audit_report(self.package, self.opened, self.previous_opened)
            helpers.export_audit_text(path, text)
            self.status.set(f"Đã xuất báo cáo tại {Path(path).name}.")


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
