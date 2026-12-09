
"""Traditional Chinese desktop interface for the research recommender."""
import argparse
from dataclasses import asdict
from datetime import date
import json
from math import cos, pi, sin
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageOps, ImageTk

from appearance import THEMES, get_system_theme
import research as model

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else model.ROOT
APP_ICON = model.ROOT / "assets" / "app.png"
BACKGROUND_IMAGES = {
    "light": model.ROOT / "assets" / "harbor-day.png",
    "dark": model.ROOT / "assets" / "harbor-night.png",
}
PROFILE_DIR = APP_DIR / ".local"
PROFILE = PROFILE_DIR / "profile.json"
APPEARANCE = PROFILE_DIR / "appearance.json"
APP_NAME = "科研推薦器"

UI_FONT = "Microsoft JhengHei UI"
FORECAST_CARDS = ("整體達標日", "每日科研", "每日物資", "每日魔方", "每日部件")

NUMERIC_FIELDS = (
    ("coins", "省物資傾向", "0 以上。越大，花費物資越多的項目扣分越重。"),
    ("cubes", "省魔方傾向", "0 以上。越大，花費魔方越多的項目扣分越重。"),
    ("mind", "缺心智傾向", "0 以上。越大，越重視心智單元的產出。"),
    ("casual", "低頻上線傾向", "0～100。越大越偏向長項目，少開幾次科研。"),
    ("dr_to_pr", "彩船／金船藍圖比", "0 以上。1 張彩船值幾張金船，越大越偏向彩船。"),
    ("gear_to_dr", "彩裝／彩船圖紙比", "0 以上。1 張彩裝值幾張彩船，越大越偏向彩裝。"),
    ("cutoff", "刷新前接受名次", "正整數。同名次算一名，越大越晚刷新。"),
    ("max_hours", "最長科研時數", "從 0 小時起，0 為不限。正值越大，可納入越長的項目。"),
)
SWITCHES = (
    ("allow_coins", "允許消耗物資", "取消勾選就排除須支付物資的項目。"),
    ("allow_cubes", "允許消耗魔方", "取消勾選就排除須消耗魔方的項目。"),
    ("allow_parts", "允許消耗強化部件", "取消勾選就排除須交付強化部件的項目。"),
    ("allow_scrap", "允許拆解裝備", "取消勾選就排除須拆解裝備的試驗品募集。"),
    ("use_deficits", "依剩餘目標調整順位", "按還缺的張數加權，缺越多，該圖紙給分越高。"),
)
FALLBACK = {"只選本期": "", "最短（可跨期）": "shortest", "最省（可跨期）": "cheapest"}
SHIP_COLUMNS = ("level", "blueprints", "goal")
GEAR_COLUMNS = ("owned", "blueprints", "goal")


def empty_profile():
    return {"settings": asdict(model.Settings()), "deadline": date.today().isoformat(), "seasons": {}}


def load_profile():
    default = empty_profile()
    if not PROFILE.exists():
        return default
    saved = model.load_json(PROFILE)
    default["settings"].update(saved.get("settings", {}))
    old_seasons = saved.get("seasons", {})
    default["seasons"].update({key: {field: value for field, value in progress.items() if field != "deadline"}
                               for key, progress in old_seasons.items()})
    legacy = {key: saved[key] for key in ("ships", "gear") if key in saved}
    if legacy:
        default["seasons"].setdefault("9", legacy)
    if "deadline" in saved:
        default["deadline"] = saved["deadline"]
    else:
        for season in ("9", *(key for key in reversed(old_seasons) if key != "9")):
            previous = old_seasons.get(season, {}).get("deadline")
            if previous:
                default["deadline"] = previous
                break
    return default


def season_progress(profile, season):
    defaults = model.default_profile(season)
    saved = profile["seasons"].get(str(season), {})
    for ship in model.SEASONS[season]["ships"]:
        sid, rarity = ship["id"], ship["rarity"]
        progress = defaults["ships"][sid]
        progress.update(saved.get("ships", {}).get(sid, {}))
        choice = model.ship_goal_selection(rarity, progress["goal"], season)
        progress["goal"] = model.ship_goals(rarity, season)[choice]
    if defaults["gear"] is not None:
        defaults["gear"].update(saved.get("gear") or {})
    defaults["deadline"] = profile["deadline"]
    return defaults


def write_local_json(path, value):
    path.parent.mkdir(exist_ok=True)
    stage = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=path.parent, prefix=f"{path.stem}-", suffix=".tmp", encoding="utf-8", delete=False
        ) as handle:
            stage = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        stage.replace(path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def write_profile(profile):
    write_local_json(PROFILE, profile)


def load_appearance():
    try:
        mode = model.load_json(APPEARANCE)
    except (OSError, ValueError):
        return "system"
    return mode if mode in ("light", "dark") else "system"


def whole(value, label):
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"「{label}」請填整數。") from error


def decimal(value, label):
    try:
        return float(value)
    except ValueError as error:
        raise ValueError(f"「{label}」請填數字。") from error


class HarborBackground(tk.Canvas):
    def __init__(self, parent, artwork, palette, *, header=False):
        super().__init__(parent, background=palette["chrome"], highlightthickness=0, borderwidth=0,
                         height=84 if header else 1)
        self.artwork = artwork
        self.header = header
        self.palette = palette
        self.fitted = None
        self.rendered = artwork
        self.photo = None
        self.image_id = self.create_image(0, 0, anchor="nw")
        self.bind("<Configure>", self.resize)

    def resize(self, event):
        self.fit_artwork((event.width, event.height))

    def fit_artwork(self, size):
        self.fitted = ImageOps.fit(self.artwork, size, Image.Resampling.LANCZOS,
                                   centering=(0.5, 0.49 if self.header else 0.61))
        self.redraw()

    def set_theme(self, palette, artwork):
        self.palette = palette
        self.artwork = artwork
        self.configure(background=palette["chrome"])
        if self.fitted is None:
            self.rendered = artwork
        else:
            self.fit_artwork(self.fitted.size)

    def redraw(self):
        color = self.palette["header" if self.header else "chrome"]
        opacity = 0.85 if self.header else self.palette["harbor_tint"]
        shade = Image.new("RGB", self.fitted.size, color)
        self.rendered = Image.blend(self.fitted, shade, opacity)
        self.photo = ImageTk.PhotoImage(self.rendered, master=self)
        self.itemconfigure(self.image_id, image=self.photo)


class GlassPanel(tk.Frame):
    def __init__(self, parent, backdrop, *, padding=12):
        palette = backdrop.palette
        super().__init__(parent, background=palette["panel"], padx=padding, pady=padding,
                         highlightthickness=1, highlightbackground=palette["border"])
        self.backdrop = backdrop
        self.surface = tk.Canvas(self, background=palette["panel"], highlightthickness=0, borderwidth=0,
                                 takefocus=False)
        self.surface.place(relwidth=1, relheight=1, bordermode="inside")
        self.image_id = self.surface.create_image(0, 0, anchor="nw")
        self.photo = None
        self.surface.bind("<Configure>", self.refresh)
        backdrop.bind("<Configure>", self.refresh, add="+")

    def set_palette(self, palette):
        self.configure(background=palette["panel"], highlightbackground=palette["border"])
        self.surface.configure(background=palette["panel"])
        self.refresh()

    def refresh(self, _=None):
        width, height = self.surface.winfo_width(), self.surface.winfo_height()
        if width <= 1 or height <= 1:
            return
        x = self.surface.winfo_rootx() - self.backdrop.winfo_rootx()
        y = self.surface.winfo_rooty() - self.backdrop.winfo_rooty()
        crop = self.backdrop.rendered.crop((x, y, x + width, y + height))
        palette = self.backdrop.palette
        tinted = Image.blend(crop, Image.new("RGB", (width, height), palette["panel"]), palette["panel_opacity"])
        self.photo = ImageTk.PhotoImage(tinted, master=self.surface)
        self.surface.itemconfigure(self.image_id, image=self.photo)


class HelpTip(ttk.Button):
    def __init__(self, parent, description, command=None, **options):
        options = {"text": "?", "style": "Help.TButton"} | options
        super().__init__(parent, command=command or self.show, **options)
        self.description = description
        self.pending = None
        self.tip = None
        self.bind("<Enter>", lambda event: self.schedule())
        self.bind("<Leave>", lambda event: self.hide())
        self.bind("<FocusOut>", lambda event: self.hide())
        self.bind("<Escape>", lambda event: self.hide())

    def schedule(self):
        self.hide()
        self.pending = self.after(350, self.show)

    def show(self):
        self.hide()
        root = self.winfo_toplevel()
        self.tip = ttk.Label(root, text=self.description, style="Tooltip.TLabel", wraplength=285, justify="left")
        self.tip.update_idletasks()
        x = self.winfo_rootx() - root.winfo_rootx()
        y = self.winfo_rooty() - root.winfo_rooty() + self.winfo_height() + 4
        self.tip.place(x=max(0, min(x, root.winfo_width() - self.tip.winfo_reqwidth() - 6)), y=y)
        self.tip.lift()

    def hide(self):
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None

    def destroy(self):
        self.hide()
        super().destroy()


class Dropdown(ttk.Button):
    trigger_style = "Dropdown.TButton"
    scrollbar_style = "Vertical.TScrollbar"
    menu_border = "border"
    option_padding = (3, 2)

    def __init__(self, parent, variable, values, palette, *, width, menu_width=0, on_select=None):
        super().__init__(parent, style=self.trigger_style, command=self.open, width=width)
        self.variable = variable
        self.values = tuple(values)
        self.menu_width = menu_width
        self.on_select = on_select
        self.palette = palette
        self.popup = None
        self.bindings = []
        self.font = tkfont.Font(self, family="Microsoft JhengHei UI", size=10)
        self.trace_id = variable.trace_add("write", self.refresh_caption)
        self.bind("<Configure>", self.refresh_caption)
        self.refresh_caption()

    def caption(self, value, width):
        return str(value)

    def refresh_caption(self, *_):
        width = self.winfo_width()
        self.configure(text=self.caption(self.variable.get(), width - 28 if width > 1 else 320))

    def make_option(self, parent, value, width, selected):
        return ttk.Button(parent, text=self.caption(value, width - 44),
                          style="SelectedDropdown.TButton" if selected else "DropdownItem.TButton",
                          command=lambda: self.select(value))

    def open(self):
        if self.popup:
            self.close()
            return
        root = self.winfo_toplevel()
        popup = self.popup = tk.Frame(root, background=self.palette[self.menu_border], padx=1, pady=1,
                                      borderwidth=0, highlightthickness=0)
        width = min(max(self.menu_width, self.winfo_width()), root.winfo_width())
        canvas = tk.Canvas(popup, highlightthickness=0, background=self.palette["panel"])
        options = ttk.Frame(canvas)
        window = canvas.create_window(0, 0, window=options, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        options.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        rows = []
        padx, pady = self.option_padding
        selected_value = self.variable.get()
        for value in self.values:
            row = self.make_option(options, value, width, value == selected_value)
            row.pack(fill="x", padx=padx, pady=pady)
            rows.append(row)
        full_height = sum(row.winfo_reqheight() + 2 * pady for row in rows) + 2
        height = min(full_height, 278, root.winfo_height())
        if full_height > height:
            scrollbar = ttk.Scrollbar(popup, orient="vertical", command=canvas.yview, style=self.scrollbar_style)
            scrollbar.pack(side="right", fill="y")
            canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        left = min(self.winfo_rootx() - root.winfo_rootx(), root.winfo_width() - width)
        top = self.winfo_rooty() - root.winfo_rooty()
        below = top + self.winfo_height()
        popup.place(x=max(0, left), y=below if below + height <= root.winfo_height() else max(0, top - height),
                    width=width, height=height)
        popup.lift()
        root.update_idletasks()
        selected = rows[self.values.index(selected_value)] if selected_value in self.values else rows[0]
        selected.focus_set()
        canvas.yview_moveto(selected.winfo_y() / max(1, options.winfo_height()))

        def move(step):
            current = root.focus_get()
            index = rows.index(current) if current in rows else rows.index(selected)
            candidate = rows[max(0, min(len(rows) - 1, index + step))]
            candidate.focus_set()
            if candidate.winfo_y() < canvas.canvasy(0):
                canvas.yview_moveto(candidate.winfo_y() / options.winfo_height())
            elif candidate.winfo_y() + candidate.winfo_height() > canvas.canvasy(canvas.winfo_height()):
                canvas.yview_moveto((candidate.winfo_y() + candidate.winfo_height() - canvas.winfo_height())
                                    / options.winfo_height())
            return "break"

        def choose_focused(_):
            current = root.focus_get()
            if current in rows:
                self.select(self.values[rows.index(current)])
                return "break"

        def scroll(event):
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

        for sequence, action in (("<Up>", lambda event: move(-1)), ("<Down>", lambda event: move(1)),
                                 ("<Return>", choose_focused), ("<Escape>", lambda event: self.close()),
                                 ("<MouseWheel>", scroll), ("<ButtonPress-1>", self.close_on_outside_click)):
            self.bindings.append((sequence, root.bind(sequence, action, add="+")))

    def close_on_outside_click(self, event):
        if self.popup and event.widget is not self and not (
                event.widget is self.popup or str(event.widget).startswith(f"{self.popup}.")):
            self.close(restore_focus=False)

    def close(self, *, restore_focus=True):
        if self.popup:
            root = self.winfo_toplevel()
            for sequence, binding in self.bindings:
                root.unbind(sequence, binding)
            self.bindings.clear()
            self.popup.destroy()
            self.popup = None
            if restore_focus:
                self.focus_set()

    def select(self, value):
        self.close()
        self.variable.set(value)
        if self.on_select is not None:
            self.on_select(value)

    def set_palette(self, palette):
        self.close(restore_focus=False)
        self.palette = palette

    def destroy(self):
        self.close(restore_focus=False)
        self.variable.trace_remove("write", self.trace_id)
        super().destroy()


class SeasonPicker(Dropdown):
    trigger_style = "Season.Dropdown.TButton"
    scrollbar_style = "Season.Vertical.TScrollbar"
    menu_border = "menu_border"
    option_padding = (0, 0)

    def __init__(self, parent, season, on_select, palette):
        variable = tk.IntVar(parent, value=season)
        super().__init__(parent, variable, sorted(model.SEASONS, reverse=True), palette, width=0,
                         menu_width=405, on_select=on_select)

    def caption(self, season, width):
        names = [ship["name"] for ship in model.SEASONS[season]["ships"]]
        prefix = f"第{season}期（"
        full = prefix + "、".join(names) + "）"
        if self.font.measure(full) <= width:
            return full
        middle = min(range(1, len(names)), key=lambda i: max(
            self.font.measure(prefix + "、".join(names[:i]) + "、"),
            self.font.measure("　" + "、".join(names[i:]) + "）")))
        return prefix + "、".join(names[:middle]) + "、\n　" + "、".join(names[middle:]) + "）"

    def make_option(self, parent, value, width, selected):
        palette = self.palette
        row = tk.Canvas(parent, background=palette["panel"], highlightthickness=0, borderwidth=0,
                        width=1, takefocus=False, cursor="hand2")
        title = row.create_text(12, 6, text=f"第 {value} 期", fill=palette["text"], font=(UI_FONT, 10, "bold"),
                                anchor="nw")
        names_x = row.bbox(title)[2] + 8
        names = [ship["name"] for ship in model.SEASONS[value]["ships"]]
        parts = [*(f"{name}、" for name in names[:-1]), f"{names[-1]}）"]
        lines = ["（"]
        for part in parts:
            if lines[-1] != "（" and self.font.measure(lines[-1] + part) > width - names_x - 28:
                lines.append(part)
            else:
                lines[-1] += part
        caption = row.create_text(names_x, 6, text="\n".join(lines), fill=palette["muted"], font=self.font,
                                  anchor="nw", justify="left")
        height = max(row.bbox(title)[3], row.bbox(caption)[3]) + 6
        row.configure(height=height)
        if selected:
            row.create_rectangle(0, 5, 3, height - 5, fill=palette["marker"], width=0)

        hovered = False
        base_color = palette["menu_selected" if selected else "panel"]

        def paint(*_):
            active = hovered or row.focus_get() is row
            row.configure(background=palette["menu_hover"] if active and not selected else base_color)

        def point(inside):
            nonlocal hovered
            hovered = inside
            paint()

        def choose(event):
            if 0 <= event.x < row.winfo_width() and 0 <= event.y < row.winfo_height():
                self.select(value)
                return "break"

        row.bind("<Enter>", lambda event: point(True))
        row.bind("<Leave>", lambda event: point(False))
        row.bind("<FocusIn>", paint)
        row.bind("<FocusOut>", paint)
        row.bind("<ButtonRelease-1>", choose)
        row.bind("<space>", lambda event: self.select(value))
        paint()
        return row


class ResultTable(ttk.Frame):
    def __init__(self, parent, columns, metric, palette, *, rows, scrolling=False):
        super().__init__(parent, style="Table.TFrame")
        self.main = self.make_tree(columns, rows)
        self.metric = self.make_tree((metric,), rows, takefocus=False)
        self.main.grid(row=0, column=0, sticky="nsew")
        self.metric.grid(row=0, column=1, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.bar = None
        if scrolling:
            self.bar = ttk.Scrollbar(self, orient="vertical", command=self.main.yview)
            self.bar.grid(row=0, column=2, sticky="ns")
        self.main.configure(yscrollcommand=self.sync_scroll)
        self.main.bind("<<TreeviewSelect>>", self.sync_selection)
        self.metric.bind("<Button-1>", self.select_metric)
        self.metric.bind("<MouseWheel>", self.scroll_metric)
        self.set_palette(palette)

    def set_palette(self, palette):
        for tree in (self.main, self.metric):
            tree.tag_configure("stripe", background=palette["surface"])
        for tag in ("positive", "on_time", "negative", "muted"):
            self.metric.tag_configure(tag, foreground=palette[tag])
        self.metric.tag_configure("cyan", foreground=palette["value"])

    def make_tree(self, specs, rows, *, takefocus=True):
        tree = ttk.Treeview(self, columns=[key for key, _, _ in specs], show="headings", height=rows,
                            takefocus=takefocus, selectmode="browse")
        for key, label, width in specs:
            tree.heading(key, text=label, anchor="w" if key in ("name", "project", "filter", "stage", "status") else "center")
            tree.column(key, width=width, minwidth=min(width, 56), stretch=key in ("project", "filter", "name"),
                        anchor="w" if key in ("project", "filter", "name", "stage", "status") else "e")
        return tree

    def sync_scroll(self, first, last):
        self.metric.yview_moveto(first)
        if self.bar:
            self.bar.set(first, last)

    def sync_selection(self, _):
        selected = tuple(iid for iid in self.main.selection() if self.metric.exists(iid))
        self.metric.selection_set(selected)

    def select_metric(self, event):
        iid = self.metric.identify_row(event.y)
        if iid:
            self.main.selection_set(iid)
            self.main.focus(iid)
            self.main.focus_set()
        return "break"

    def scroll_metric(self, event):
        if event.delta:
            self.main.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def clear(self):
        for tree in (self.main, self.metric):
            tree.delete(*tree.get_children())

    def add(self, values, metric, tone, *, alternate=False):
        stripes = ("stripe",) if alternate else ()
        iid = self.main.insert("", "end", values=values, tags=stripes)
        self.metric.insert("", "end", iid=iid, values=(metric,), tags=(*stripes, tone))

    def resize_rows(self, count):
        for tree in (self.main, self.metric):
            tree.configure(height=max(1, count))


class ResearchApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1220x840")
        self.root.minsize(1060, 770)
        self.season = model.LATEST_SEASON
        self.drafts = {}
        self.result = None
        self.status = tk.StringVar(value="")
        self.filter_summary = tk.StringVar(value="")
        self.forecast_summary = tk.StringVar(value="")
        self.theme_preference = load_appearance()
        self.active_theme = get_system_theme() if self.theme_preference == "system" else self.theme_preference
        self.palette = THEMES[self.active_theme]
        self.style = ttk.Style(root)
        self.base_theme = "clam" if "clam" in self.style.theme_names() else self.style.theme_use()
        self.theme_images = {}
        self.use_theme_style()
        self.harbor_artwork = {}
        for mode, path in BACKGROUND_IMAGES.items():
            with Image.open(path) as original:
                self.harbor_artwork[mode] = original.convert("RGB")
        artwork = self.harbor_artwork[self.active_theme]
        self.header = HarborBackground(root, artwork, self.palette, header=True)
        self.header.pack(fill="x")
        self.heading = self.header.create_text(25, 12, text=APP_NAME, anchor="nw", fill=self.palette["text"],
                                               font=(UI_FONT, 19, "bold"))
        self.subtitle = self.header.create_text(26, 51, text="輸入艦船進度與偏好，規劃碧藍航線科研優先級",
                                                anchor="nw", fill=self.palette["subtitle"], font=(UI_FONT, 10))
        self.theme_button = HelpTip(self.header, "", self.toggle_theme, text="", width=0, style="Theme.TButton")
        self.theme_button.place(relx=1, x=-24, y=42, anchor="e")
        self.theme_button.bind("<Button-3>", self.restore_system_theme)
        self.theme_button.bind("<Return>", self.toggle_theme)
        self.theme_button.bind("<Shift-F10>", self.restore_system_theme)
        if sys.platform == "darwin":
            self.theme_button.bind("<Button-2>", self.restore_system_theme)
        self.update_theme_button()
        self.header.bind("<Configure>", self.update_theme_icon, add="+")

        footer = ttk.Frame(root, padding=(18, 4, 18, 11), style="Footer.TFrame")
        footer.pack(side="bottom", fill="x")
        ttk.Label(footer, textvariable=self.status, style="Footer.TLabel").pack(side="left", fill="x", expand=True)
        self.compute_button = ttk.Button(footer, text="產生推薦", style="Accent.TButton", width=18, command=self.compute)
        self.compute_button.pack(side="right", padx=(14, 0))

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(12, 7))
        self.inputs = ttk.Frame(self.notebook, padding=14)
        self.ranking = ttk.Frame(self.notebook, padding=14)
        self.forecast = ttk.Frame(self.notebook, padding=14)
        self.backdrops = {}
        for page in (self.inputs, self.ranking, self.forecast):
            backdrop = self.backdrops[page] = HarborBackground(page, artwork, self.palette)
            backdrop.place(relwidth=1, relheight=1, bordermode="ignore")
        self.notebook.add(self.inputs, text="設定與進度")
        self.notebook.add(self.ranking, text="優先級與過濾器")
        self.notebook.add(self.forecast, text="達標預估")
        self.build_inputs()
        self.build_ranking()
        self.build_forecast()

        try:
            self.profile = load_profile()
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            messagebox.showwarning(APP_NAME, f"本機設定讀取失敗，暫以預設開啟。\n{exc}", parent=self.root)
            self.profile = empty_profile()
        self.deadline = tk.StringVar(value=self.profile["deadline"])
        self.fill_settings(self.profile["settings"])
        self.build_progress()
        self.compute(switch=False, save=False)
        root.bind("<FocusIn>", self.sync_system_theme, add="+")

    def use_theme_style(self):
        theme = f"harbor-{self.active_theme}"
        if self.active_theme not in self.theme_images:
            self.style.theme_create(theme, parent=self.base_theme)
            self.style.theme_use(theme)
            self.configure_style()
        else:
            self.style.theme_use(theme)
        self.root.configure(background=self.palette["chrome"])

    def update_theme_button(self):
        name = "淺色" if self.active_theme == "light" else "深色"
        current = f"跟隨系統・{name}" if self.theme_preference == "system" else name
        self.theme_button.hide()
        self.update_theme_icon()
        self.theme_button.description = f"切換淺色／深色（目前：{current}）\n按右鍵恢復跟隨系統。"

    def update_theme_icon(self, _=None):
        background = self.header.rendered
        x = background.width - 24 - 40
        tile = background.crop((x, 22, x + 40, 62)).convert("RGBA")
        icons = self.theme_images[self.active_theme]["toggle"]
        normal, active = [ImageTk.PhotoImage(Image.alpha_composite(tile, icon), master=self.root) for icon in icons]
        self.theme_button_photos = (normal, active)
        self.theme_button.configure(image=(normal, "active", active, "focus", active))

    def toggle_theme(self, _=None):
        self.set_theme_preference("dark" if self.active_theme == "light" else "light")
        return "break"

    def restore_system_theme(self, _=None):
        self.set_theme_preference("system")
        return "break"

    def set_theme_preference(self, preference):
        changed = preference != self.theme_preference
        self.theme_preference = preference
        self.apply_theme(get_system_theme() if preference == "system" else preference)
        if changed:
            try:
                write_local_json(APPEARANCE, preference)
            except OSError:
                self.status.set("已切換外觀。本機外觀偏好未能儲存。")

    def sync_system_theme(self, event):
        if event.widget is self.root and self.theme_preference == "system":
            mode = get_system_theme()
            if mode != self.active_theme:
                self.apply_theme(mode)

    def apply_theme(self, mode):
        if mode != self.active_theme:
            self.active_theme = mode
            palette = self.palette = THEMES[mode]
            self.use_theme_style()
            for backdrop in (self.header, *self.backdrops.values()):
                backdrop.set_theme(palette, self.harbor_artwork[mode])
            self.header.itemconfigure(self.heading, fill=palette["text"])
            self.header.itemconfigure(self.subtitle, fill=palette["subtitle"])
            self.progress_panel.surface.itemconfigure(self.season_label, fill=palette["text"])
            self.color_filter()
            self.recolor_children(self.root)
        self.update_theme_button()

    def recolor_children(self, parent):
        for widget in parent.winfo_children():
            if not widget.winfo_exists():
                continue
            if isinstance(widget, (Dropdown, GlassPanel, ResultTable)):
                widget.set_palette(self.palette)
            self.recolor_children(widget)

    def configure_style(self):
        style = self.style
        p = self.palette
        panel, chrome, edge, layer = (p[key] for key in ("panel", "chrome", "border", "surface"))
        text, muted, value = (p[key] for key in ("text", "muted", "value"))
        field, field_border = p["field"], p["field_border"]
        accent, on_accent = p["accent"], p["on_accent"]
        style.configure(".", font=(UI_FONT, 10))
        style.configure("TFrame", background=panel)
        style.configure("Table.TFrame", background=edge)
        style.configure("Card.TFrame", background=layer, borderwidth=1, relief="solid", bordercolor=edge,
                        lightcolor=edge, darkcolor=edge)
        style.configure("Footer.TFrame", background=p["footer_bg"])
        style.configure("Footer.TLabel", background=p["footer_bg"], foreground=p["footer_text"])
        style.configure("TLabel", background=panel, foreground=text, font=(UI_FONT, 10))
        style.configure("PanelTitle.TLabel", font=(UI_FONT, 13, "bold"))
        style.configure("Rainbow.TLabel", foreground=p["rarity_rainbow"])
        style.configure("Gold.TLabel", foreground=p["rarity_gold"])
        style.configure("TSeparator", background=edge, bordercolor=edge, lightcolor=edge, darkcolor=edge)
        style.configure("TCheckbutton", background=panel, foreground=text)
        style.map("TCheckbutton", background=[("active", panel)])
        style.configure("TEntry", foreground=value, fieldbackground=field, insertcolor=text,
                        bordercolor=field_border, lightcolor=field, darkcolor=field, selectbackground=accent,
                        selectforeground=on_accent, padding=(4, 2), font=(UI_FONT, 10))
        style.map("TEntry", bordercolor=[("focus", p["marker"])])
        style.configure("TButton", background=layer, foreground=text, bordercolor=edge,
                        lightcolor=edge, darkcolor=edge, focuscolor=p["marker"], relief="solid", padding=(9, 4),
                        borderwidth=1, font=(UI_FONT, 10))
        style.map("TButton", background=[("pressed", p["menu_selected"]), ("active", p["menu_hover"])])
        style.layout("Dropdown.TButton", style.layout("TMenubutton"))
        style.configure("Dropdown.TButton", anchor="w", justify="left", padding=(5, 2), background=field,
                        foreground=text, arrowcolor=value, bordercolor=field_border,
                        lightcolor=field_border, darkcolor=field_border)
        style.map("Dropdown.TButton", background=[("pressed", p["menu_selected"]), ("active", p["field_hover"])])
        style.configure("Season.Dropdown.TButton", padding=(9, 4))
        style.map("Season.Dropdown.TButton", bordercolor=[("focus", p["marker"])])
        style.configure("DropdownItem.TButton", anchor="w", justify="left", padding=(8, 4))
        style.configure("SelectedDropdown.TButton", anchor="w", justify="left", padding=(8, 4),
                        background=p["menu_selected"], foreground=text)
        style.map("SelectedDropdown.TButton", background=[("active", p["menu_hover"])])
        style.configure("Treeview", rowheight=29, background=panel, fieldbackground=panel,
                        bordercolor=edge, lightcolor=edge, darkcolor=edge, foreground=text, font=(UI_FONT, 10))
        style.configure("Treeview.Heading", background=p["heading"], foreground=text, bordercolor=edge,
                        lightcolor=edge, darkcolor=edge, relief="flat", font=(UI_FONT, 10, "bold"))
        style.map("Treeview.Heading", background=[("active", p["heading_hover"])])
        style.map("Treeview", background=[("selected", p["menu_selected"])], foreground=[("selected", text)])
        style.configure("Vertical.TScrollbar", background=p["scroll_thumb"], troughcolor=p["scroll_track"],
                        bordercolor=edge, lightcolor=edge, darkcolor=edge, arrowcolor=text, relief="flat")
        for button, size, padding in (("Accent.TButton", 12, (16, 8)), ("Copy.TButton", 10, (12, 4))):
            style.configure(button, background=accent, foreground=on_accent, padding=padding,
                            bordercolor=p["accent_border"], lightcolor=accent, darkcolor=accent,
                            font=(UI_FONT, size, "bold"))
            style.map(button, background=[("pressed", p["accent_pressed"]), ("active", p["accent_hover"])])
        style.configure("Section.TLabel", font=(UI_FONT, 11, "bold"))
        style.configure("Help.TLabel", font=(UI_FONT, 9), foreground=muted)
        style.configure("Tooltip.TLabel", background=field, foreground=text, padding=(10, 7),
                        relief="solid", borderwidth=1, bordercolor=field_border)
        style.configure("Difference.TLabel", font=(UI_FONT, 10, "bold"), foreground=value)
        style.configure("CardCaption.TLabel", font=(UI_FONT, 9), background=layer, foreground=muted)
        style.configure("CardValue.TLabel", font=(UI_FONT, 16, "bold"), background=layer, foreground=value)
        style.configure("DateValue.TLabel", font=(UI_FONT, 16, "bold"), background=layer, foreground=p["date"])
        style.configure("TNotebook", background=chrome, bordercolor=edge, lightcolor=edge, darkcolor=edge)
        style.configure("TNotebook.Tab", bordercolor=edge, lightcolor=edge, darkcolor=edge,
                        padding=(20, 9), relief="flat", font=(UI_FONT, 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", accent), ("active", layer), ("!selected", p["tab"])],
                  foreground=[("selected", on_accent), ("!selected", p["tab_text"])],
                  padding=[("selected", (20, 9)), ("!selected", (20, 9))],
                  lightcolor=[("selected", accent), ("!selected", edge)])

        images = self.theme_images[self.active_theme] = {}
        images["scrollbar"] = [
            ImageTk.PhotoImage(Image.new("RGB", size, p[color]), master=self.root)
            for size, color in (((9, 1), "scroll_track"), ((9, 18), "scroll_thumb"), ((9, 18), "scroll_hover"))
        ]
        track, thumb, hover_thumb = images["scrollbar"]
        style.element_create("Season.Scrollbar.trough", "image", track, sticky="nswe")
        style.element_create("Season.Scrollbar.thumb", "image", thumb, ("pressed", hover_thumb),
                             ("active", hover_thumb), sticky="nswe")
        style.layout(SeasonPicker.scrollbar_style, [
            ("Season.Scrollbar.trough", {"sticky": "ns", "children": [
                ("Season.Scrollbar.thumb", {"sticky": "nswe", "expand": "1"}),
            ]}),
        ])

        checkmarks = images["checkmarks"] = []
        for selected in (False, True):
            mark = Image.new("RGBA", (19, 18))
            draw = ImageDraw.Draw(mark)
            draw.rounded_rectangle((0, 2, 14, 16), radius=3, fill=accent if selected else field,
                                   outline=p["marker"] if selected else field_border)
            if selected:
                draw.line(((3, 9), (6, 12), (11, 6)), fill=on_accent, width=2, joint="curve")
            checkmarks.append(ImageTk.PhotoImage(mark, master=self.root))
        indicator = "Harbor.Checkbutton.indicator"
        style.element_create(indicator, "image", checkmarks[0], ("selected", checkmarks[1]))
        style.layout("Settings.TCheckbutton", [
            ("Checkbutton.padding", {"sticky": "nswe", "children": [
                (indicator, {"side": "left"}),
                ("Checkbutton.focus", {"side": "left", "children": [
                    ("Checkbutton.label", {"sticky": "w"}),
                ]}),
            ]}),
        ])

        images["help"] = [self.make_help_icon(highlighted) for highlighted in (False, True)]
        normal, highlight = images["help"]
        style.element_create("Help.Button.icon", "image", normal, ("active", highlight), ("focus", highlight))
        style.layout("Help.TButton", [("Help.Button.icon", {"sticky": ""})])
        style.configure("Help.TButton", background=panel, borderwidth=0, padding=0)

        images["toggle"] = [self.draw_theme_icon(hovered) for hovered in (False, True)]
        style.layout("Theme.TButton", [("Button.label", {"sticky": "nswe"})])
        style.configure("Theme.TButton", background=p["header"], padding=0, borderwidth=0)

    def make_help_icon(self, highlighted):
        p = self.palette
        icon = Image.new("RGBA", (60, 60))
        draw = ImageDraw.Draw(icon)
        draw.ellipse((4, 4, 55, 55), fill=p["field_hover" if highlighted else "field"],
                     outline=p["marker" if highlighted else "field_border"], width=3)
        color = p["value"]
        draw.arc((21, 14, 39, 32), 180, 450, fill=color, width=4)
        draw.line((30, 30, 30, 36), fill=color, width=4)
        draw.ellipse((28, 41, 32, 45), fill=color)
        return ImageTk.PhotoImage(icon.resize((20, 20), Image.Resampling.LANCZOS), master=self.root)

    def draw_theme_icon(self, hovered):
        p = self.palette
        icon = Image.new("RGBA", (80, 80))
        draw = ImageDraw.Draw(icon)
        draw.ellipse((2, 2, 77, 77), fill=p["field_hover" if hovered else "field"],
                     outline=p["marker" if hovered else "switch_border"], width=2)
        if self.active_theme == "light":
            color = p["value"]
            draw.ellipse((31, 31, 49, 49), outline=color, width=3)
            for n in range(8):
                angle = n * pi / 4
                dx, dy = cos(angle), sin(angle)
                draw.line((40 + 15 * dx, 40 + 15 * dy, 40 + 22 * dx, 40 + 22 * dy), fill=color, width=3)
        else:
            crescent = Image.new("L", icon.size, 0)
            cut = ImageDraw.Draw(crescent)
            cut.ellipse((23, 23, 56, 56), fill=255)
            cut.ellipse((33, 17, 62, 47), fill=0)
            icon.paste(p["date"], (0, 0, 80, 80), crescent)
        return icon.resize((40, 40), Image.Resampling.LANCZOS)

    def build_inputs(self):
        self.inputs.columnconfigure(0, weight=1)
        self.inputs.columnconfigure(1, weight=1)
        backdrop = self.backdrops[self.inputs]
        weights = GlassPanel(self.inputs, backdrop, padding=14)
        weights.grid(row=0, column=0, sticky="new", padx=(0, 8))
        self.progress_panel = GlassPanel(self.inputs, backdrop, padding=12)
        self.progress_panel.grid(row=0, column=1, sticky="new", padx=(8, 0))
        ttk.Label(weights, text="科研權重與限制", style="PanelTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        ttk.Label(self.progress_panel, text="目前進度與目標", style="PanelTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        season_font = (UI_FONT, 11, "bold")
        label_width = tkfont.Font(root=self.root, font=season_font).measure("期數")
        self.progress_panel.columnconfigure(0, minsize=label_width + 12)
        self.progress_panel.columnconfigure(1, weight=1)
        surface = self.progress_panel.surface
        self.season_label = surface.create_text(0, 0, text="期數", font=season_font,
                                                fill=self.palette["text"], anchor="w")
        self.season_picker = SeasonPicker(self.progress_panel, self.season, self.change_season, self.palette)
        self.season_picker.grid(row=1, column=1, sticky="ew", pady=(0, 8))
        self.season_picker.bind("<Configure>", self.align_season_label, add="+")
        surface.bind("<Configure>", self.align_season_label, add="+")
        self.progress_body = ttk.Frame(self.progress_panel)
        self.progress_body.grid(row=2, column=0, columnspan=2, sticky="ew")
        weights.columnconfigure((0, 1), weight=1, uniform="weights")
        self.numbers = {}
        for index, (key, label, help_text) in enumerate(NUMERIC_FIELDS):
            column, row = divmod(index, 4)
            field = ttk.Frame(weights, padding=(5, 4))
            field.grid(row=row + 1, column=column, sticky="ew", padx=(0, 9) if column == 0 else (9, 0), pady=2)
            self.numbers[key] = variable = tk.StringVar()
            ttk.Entry(field, textvariable=variable, width=8, justify="right").pack(side="right", padx=(7, 0))
            ttk.Label(field, text=label).pack(side="left")
            HelpTip(field, help_text).pack(side="left", padx=(5, 0))
        ttk.Separator(weights).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 10))
        self.switches = {}
        for index, (key, label, help_text) in enumerate(SWITCHES):
            row, column = divmod(index, 2)
            field = ttk.Frame(weights, padding=(5, 2))
            field.grid(row=row + 6, column=column, sticky="w", padx=(0, 9) if column == 0 else (9, 0), pady=2)
            self.switches[key] = variable = tk.BooleanVar()
            ttk.Checkbutton(field, text=label, variable=variable, style="Settings.TCheckbutton").pack(side="left")
            HelpTip(field, help_text).pack(side="left", padx=(4, 0))
        ttk.Separator(weights).grid(row=9, column=0, columnspan=2, sticky="ew", pady=(12, 10))
        footer = ttk.Frame(weights, padding=(5, 0))
        footer.grid(row=10, column=0, columnspan=2, sticky="ew")
        self.fallback = tk.StringVar()
        ttk.Label(footer, text="ALAS 保底").pack(side="left")
        HelpTip(footer, "清單都無法選時，可用最短或最省規則跨期選擇。").pack(side="left", padx=(5, 8))
        self.fallback_picker = Dropdown(footer, self.fallback, FALLBACK, self.palette, width=13, menu_width=155)
        self.fallback_picker.pack(side="left")
        ttk.Button(footer, text="還原權重預設", command=self.restore_weights).pack(side="right", padx=(10, 0))

    def align_season_label(self, _):
        panel, picker = self.progress_panel, self.season_picker
        surface = panel.surface
        x = panel.grid_bbox(0, 1)[0] + 2 - surface.winfo_x()
        y = picker.winfo_y() + picker.winfo_height() / 2 - surface.winfo_y()
        surface.coords(self.season_label, x, y)

    def build_progress(self):
        progress = self.progress_body
        for widget in progress.winfo_children():
            widget.destroy()
        data = model.SEASONS[self.season]
        progress.columnconfigure(0, weight=1)
        for j, label in enumerate(("科研艦", "開發等級", "持有藍圖", "目標", "藍圖差額")):
            ttk.Label(progress, text=label, style="Section.TLabel").grid(row=0, column=j, sticky="w", padx=2)
        self.ship_fields = {}
        self.ship_differences = {}
        for r, ship in enumerate(data["ships"], 1):
            name_cell = ttk.Frame(progress)
            name_cell.grid(row=r, column=0, sticky="w", pady=3, padx=2)
            rainbow = ship["rarity"] == "dr"
            rarity = ttk.Label(name_cell, text="（彩）" if rainbow else "（金）",
                               style="Rainbow.TLabel" if rainbow else "Gold.TLabel")
            ttk.Label(name_cell, text=ship["name"], wraplength=128 - rarity.winfo_reqwidth(),
                      justify="left").pack(side="left", anchor="s")
            rarity.pack(side="left", anchor="s")
            choices = tuple(model.ship_goals(ship["rarity"], self.season))
            self.ship_fields[ship["id"]], self.ship_differences[ship["id"]] = self.progress_fields(
                progress, r, SHIP_COLUMNS, goal_choices=choices)
        row = len(data["ships"]) + 1
        self.gear_fields = {}
        self.gear_difference = None
        if data["gear"]:
            ttk.Separator(progress).grid(row=row, column=0, columnspan=5, sticky="ew", pady=9)
            for j, label in enumerate((f"彩裝（{data['gear']['short']}）", "持有裝備", "持有圖紙", "目標件數", "圖紙差額")):
                ttk.Label(progress, text=label, style="Section.TLabel", wraplength=128).grid(
                    row=row + 1, column=j, sticky="w", padx=2)
            self.gear_fields, self.gear_difference = self.progress_fields(progress, row + 2, GEAR_COLUMNS)
            row += 3
        ttk.Label(progress, text="截止日期").grid(row=row, column=0, sticky="w", padx=3, pady=(10, 0))
        ttk.Entry(progress, textvariable=self.deadline, width=16).grid(
            row=row, column=1, columnspan=4, sticky="w", padx=3, pady=(10, 0))
        notes = "天運已預扣定向追趕與藍圖補完。\n本級進度每 10 點可折算 1 張持有藍圖。"
        if data["gear"]:
            notes += "\n裝備目標包含已持有件數。"
        ttk.Label(progress, text=notes, wraplength=372, justify="left").grid(
                      row=row + 1, column=0, columnspan=5, sticky="w", padx=3, pady=8)
        ttk.Label(progress, text="科研項目依所選期數。刷新機率與日均以第 5 期資料估算。",
                  style="Help.TLabel", wraplength=365, justify="left").grid(
                      row=row + 2, column=0, columnspan=5, sticky="w", padx=3)
        if self.season in self.drafts:
            ships, gear = self.drafts[self.season]
            for sid, fields in self.ship_fields.items():
                for name, variable in fields.items():
                    variable.set(ships[sid][name])
            for name, variable in self.gear_fields.items():
                variable.set(gear[name])
        else:
            self.fill_progress(season_progress(self.profile, self.season))
        for fields in (*self.ship_fields.values(), self.gear_fields):
            for variable in fields.values():
                variable.trace_add("write", self.update_differences)
        self.update_differences()

    def change_season(self, season):
        if season == self.season:
            return
        ships = {sid: {key: var.get() for key, var in fields.items()} for sid, fields in self.ship_fields.items()}
        gear = {key: var.get() for key, var in self.gear_fields.items()}
        self.drafts[self.season] = ships, gear
        self.season = season
        self.build_progress()
        self.compute(switch=False, save=False)

    def progress_fields(self, pane, row, keys, *, goal_choices=()):
        result = {}
        for i, name in enumerate(keys, 1):
            var = tk.StringVar()
            result[name] = var
            if name == "goal" and goal_choices:
                control = Dropdown(pane, var, goal_choices, self.palette, width=5, menu_width=75)
            else:
                control = ttk.Entry(pane, textvariable=var, width=7, justify="right")
            control.grid(row=row, column=i, sticky="w", padx=2, pady=3)
        difference = tk.StringVar()
        ttk.Label(pane, textvariable=difference, style="Difference.TLabel", anchor="e", width=5).grid(
            row=row, column=4, sticky="ew", padx=2, pady=3)
        return result, difference

    def build_ranking(self):
        panel = GlassPanel(self.ranking, self.backdrops[self.ranking], padding=12)
        panel.pack(fill="both", expand=True)
        table_toolbar = ttk.Frame(panel)
        table_toolbar.pack(fill="x", pady=(0, 8))
        ttk.Label(table_toolbar, textvariable=self.filter_summary).pack(side="left")
        ttk.Button(table_toolbar, text="匯出優先級 CSV", command=self.save_csv).pack(side="right")
        spec = [("rank", "順位", 61), ("project", "科研項目", 178), ("filter", "ALAS 條件", 213),
                ("hours", "時數", 54), ("coins", "物資", 72), ("cube", "魔方", 55), ("part", "部件", 56),
                ("stage", "刷新策略", 116)]
        self.table = ResultTable(panel, spec, ("score", "分數", 108), self.palette, rows=9, scrolling=True)
        self.table.pack(fill="both", expand=True)
        info = ttk.Frame(panel)
        info.pack(fill="x", pady=(12, 7))
        ttk.Label(info, text="自訂科研過濾器", style="Section.TLabel").pack(side="left")
        self.copy_button = ttk.Button(info, text="複製", style="Copy.TButton", command=self.copy_filter)
        self.copy_button.pack(side="left", padx=(10, 0))
        ttk.Button(info, text="儲存純文字", command=self.save_filter).pack(side="right")
        filter_box = ttk.Frame(panel)
        filter_box.pack(fill="x", pady=(0, 6))
        self.filter_text = tk.Text(filter_box, height=5, wrap="word", padx=10, pady=8,
                                   highlightthickness=1, borderwidth=0, font=("Consolas", 10))
        self.color_filter()
        self.filter_scroll = ttk.Scrollbar(filter_box, orient="vertical", command=self.filter_text.yview)
        self.filter_text.configure(yscrollcommand=self.update_filter_scroll)
        self.filter_text.pack(side="left", fill="x", expand=True)
        ttk.Label(panel, text="貼到 ALAS 的「自訂科研過濾器」。若有資源限制，ALAS 的物資、魔方與部件開關也要一致。",
                  style="Help.TLabel", wraplength=930).pack(anchor="w")

    def color_filter(self):
        p = self.palette
        self.filter_text.configure(background=p["field"], foreground=p["value"], selectbackground=p["accent"],
                                   selectforeground=p["on_accent"], highlightbackground=p["field_border"],
                                   highlightcolor=p["marker"])

    def update_filter_scroll(self, first, last):
        self.filter_scroll.set(first, last)
        if float(first) == 0 and float(last) == 1:
            self.filter_scroll.pack_forget()
        elif not self.filter_scroll.winfo_manager():
            self.filter_scroll.pack(side="right", fill="y", before=self.filter_text)

    def build_forecast(self):
        panel = GlassPanel(self.forecast, self.backdrops[self.forecast], padding=12)
        panel.pack(fill="x")
        cols = [("name", "艦船／裝備", 278), ("remaining", "還缺圖紙", 100), ("rate", "估計日均", 111),
                ("target", "截止日前需要日均", 156), ("date", "估計達標日", 135)]
        self.forecast_table = ResultTable(panel, cols, ("status", "截止日判定", 112), self.palette, rows=1)
        self.forecast_table.pack(fill="x")
        cards = ttk.Frame(panel)
        cards.pack(fill="x", pady=(14, 9))
        self.forecast_cards = []
        for index, title in enumerate(FORECAST_CARDS):
            cards.columnconfigure(index, weight=1, uniform="metrics")
            card = ttk.Frame(cards, style="Card.TFrame", padding=(12, 8))
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 8) if index + 1 < len(FORECAST_CARDS) else 0)
            ttk.Label(card, text=title, style="CardCaption.TLabel").pack(anchor="w")
            variable = tk.StringVar(value="—")
            self.forecast_cards.append(variable)
            ttk.Label(card, textvariable=variable, style="DateValue.TLabel" if index == 0 else "CardValue.TLabel").pack(anchor="w")
        ttk.Label(panel, textvariable=self.forecast_summary, style="Help.TLabel", justify="left",
                  wraplength=930).pack(anchor="w", pady=(0, 5))
        ttk.Label(panel, text="刷新與掉落採用舊期近似分布，定向項目的實際出現率會隨艦船進度改變。",
                  style="Help.TLabel", wraplength=950).pack(anchor="w")

    def restore_weights(self):
        self.fill_settings(asdict(model.Settings()))
        self.status.set("已帶入預設。按「產生推薦」套用。")

    def fill_settings(self, settings):
        for key, _, _ in NUMERIC_FIELDS:
            value = settings[key]
            self.numbers[key].set(str(value).removesuffix(".0").upper())
        for key, _, _ in SWITCHES:
            self.switches[key].set(settings[key])
        self.fallback.set(next((k for k, v in FALLBACK.items() if v == settings["fallback"]), "只選本期"))

    def fill_progress(self, profile):
        for ship in model.SEASONS[self.season]["ships"]:
            sid = ship["id"]
            saved = profile["ships"][sid]
            for key, var in self.ship_fields[sid].items():
                value = (model.ship_goal_selection(ship["rarity"], saved[key], self.season)
                         if key == "goal" else str(saved[key]))
                var.set(value)
        for key, var in self.gear_fields.items():
            var.set(str(profile["gear"][key]))

    def read_ship(self, ship):
        fields = self.ship_fields[ship["id"]]
        goal = model.ship_goals(ship["rarity"], self.season).get(fields["goal"].get())
        if goal is None:
            raise ValueError(f"請選擇「{ship['name']}」的目標。")
        return model.ShipProgress(whole(fields["level"].get(), f"{ship['name']}的開發等級"),
                                  whole(fields["blueprints"].get(), f"{ship['name']}的持有藍圖"), goal)

    def read_gear(self):
        if not self.gear_fields:
            return None
        return model.GearProgress(**{key: whole(var.get(), "裝備進度") for key, var in self.gear_fields.items()})

    def update_differences(self, *_):
        for ship in model.SEASONS[self.season]["ships"]:
            field = self.ship_differences[ship["id"]]
            try:
                field.set(f"{model.ship_deficit(ship['rarity'], self.read_ship(ship)):,}")
            except ValueError:
                field.set("—")
        if self.gear_difference is not None:
            try:
                self.gear_difference.set(f"{model.gear_deficit(self.read_gear()):,}")
            except ValueError:
                self.gear_difference.set("—")

    def read(self):
        settings_values = {key: (whole if key == "cutoff" else decimal)(self.numbers[key].get(), label)
                           for key, label, _ in NUMERIC_FIELDS}
        settings_values.update({key: var.get() for key, var in self.switches.items()})
        settings_values["fallback"] = FALLBACK[self.fallback.get()]
        settings = model.Settings(**settings_values)
        ships = {ship["id"]: self.read_ship(ship) for ship in model.SEASONS[self.season]["ships"]}
        gear = self.read_gear()
        try:
            deadline = date.fromisoformat(self.deadline.get().strip().replace("/", "-"))
        except ValueError as error:
            raise ValueError("請用 YYYY-MM-DD 格式輸入有效的截止日期。") from error
        return settings, ships, gear, deadline

    def compute(self, switch=True, *, save=True):
        try:
            settings, ships, gear, deadline = self.read()
            result = model.simulate(settings, ships, gear, deadline, season=self.season)
        except (ValueError, OverflowError) as exc:
            if save:
                messagebox.showerror(APP_NAME, str(exc), parent=self.root)
            else:
                self.result = None
                for table in (self.table, self.forecast_table):
                    table.clear()
                self.forecast_table.resize_rows(1)
                for variable in self.forecast_cards:
                    variable.set("—")
                self.filter_summary.set(f"第 {self.season} 期尚未產生推薦。")
                self.forecast_summary.set("")
                self.show_filter("")
                self.status.set(str(exc))
            return
        self.result = result
        self.render(settings, deadline)
        if save:
            self.profile["settings"] = asdict(settings)
            self.profile["deadline"] = deadline.isoformat()
            self.profile["seasons"][str(self.season)] = {
                "ships": {sid: asdict(progress) for sid, progress in ships.items()},
                "gear": asdict(gear) if gear is not None else None,
            }
            try:
                write_profile(self.profile)
                self.status.set(f"已儲存第 {self.season} 期的進度與設定。")
            except OSError as exc:
                self.status.set(f"計算完成。本機設定未儲存（{exc}）。")
        else:
            self.status.set(f"已載入第 {self.season} 期進度。")
        if switch:
            self.notebook.select(self.ranking)

    def show_filter(self, text):
        self.filter_text.configure(state="normal")
        self.filter_text.delete("1.0", "end")
        self.filter_text.insert("1.0", text)
        self.filter_text.configure(state="disabled")

    def render(self, settings, deadline):
        r = self.result
        self.table.clear()
        self.forecast_table.clear()
        self.forecast_table.resize_rows(len(r.estimates))
        for index, row in enumerate(r.rows):
            opt = row.option
            stage = "刷新前" if row.rank <= settings.cutoff else "刷新後備選"
            tone = "cyan" if row.score > 0 else "negative" if row.score < 0 else "muted"
            self.table.add((row.rank, opt.label, opt.selector, f"{opt.hours:g}", f"{opt.coins:,}",
                            opt.cubes, opt.parts, stage), f"{row.score:,.1f}", tone, alternate=index % 2 == 1)
        rank_count = r.rows[-1].rank if r.rows else 0
        self.filter_summary.set(
            f"第 {self.season} 期・{rank_count} 個名次・{len(r.rows)} 條推薦規則・刷新前接受前 {min(settings.cutoff, rank_count)} 名"
            if r.filter_string else "目前設定沒有需要匯出的過濾器。")
        self.show_filter(r.filter_string)

        for i, entry in enumerate(r.estimates):
            state = ("已達標" if entry.remaining == 0 else "無法估算" if entry.finish is None
                     else "期限內" if entry.finish <= deadline else "預估逾期")
            tone = {"已達標": "positive", "期限內": "on_time", "預估逾期": "negative"}.get(state, "muted")
            self.forecast_table.add((entry.name, entry.remaining, f"{entry.daily:.3f}",
                                     f"{entry.needed_daily:.3f}" if entry.needed_daily is not None else "—",
                                     entry.finish.isoformat() if entry.finish is not None else "—"),
                                    state, tone, alternate=i % 2 == 1)
        finishes = [e.finish for e in r.estimates]
        overall = max(finishes).isoformat() if finishes and all(finishes) else "無法估算"
        for variable, value in zip(self.forecast_cards, (overall, f"{r.daily_research:.1f} 項", f"{r.daily_coins:,.0f}",
                                                        f"{r.daily_cubes:.1f}", f"{r.daily_parts:.1f}")):
            variable.set(value)
        warning = "" if r.converged else "\n校正時順位循環變動，採用最後一輪的估算。"
        self.forecast_summary.set(
            f"截止日 {deadline.isoformat()}　每日心智單元 {r.daily_mind:.1f}　"
            f"原表參考性價比 {r.score_reference:,.2f}　刷新後 {r.score_after_refresh:,.2f}　"
            f"估計使用刷新 {r.refresh_used:.1%}　過濾失敗 {r.refresh_failure:.2%}" + warning)

    def copy_filter(self):
        if self.result is None or not self.result.filter_string:
            self.status.set("目前沒有可複製的過濾器。")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.result.filter_string)
        self.status.set("已複製 ALAS 自訂科研過濾器。")

    def save_filter(self):
        if self.result is None or not self.result.filter_string:
            self.status.set("目前沒有可儲存的過濾器。")
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="儲存過濾器",
                                            initialfile="ALAS-filter.txt", defaultextension=".txt",
                                            filetypes=[("文字檔", "*.txt")])
        if path:
            try:
                Path(path).write_text(self.result.filter_string+"\n", encoding="utf-8")
                self.status.set("已儲存過濾器。")
            except OSError as exc:
                messagebox.showerror(APP_NAME, str(exc), parent=self.root)

    def save_csv(self):
        if self.result is None:
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="匯出優先級",
                                            initialfile="科研優先級.csv", defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            try:
                model.export_csv(self.result, path)
                self.status.set("已匯出優先級 CSV。")
            except OSError as exc:
                messagebox.showerror(APP_NAME, str(exc), parent=self.root)


def main():
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--check", action="store_true", help="驗證本機資料與過濾器輸出，不啟動視窗")
    parser.add_argument("--season", type=int, choices=sorted(model.SEASONS), default=model.LATEST_SEASON,
                        help="指定 --check 要驗證的科研期數")
    args = parser.parse_args()
    if args.check:
        profile = load_profile()
        current = season_progress(profile, args.season)
        ships = {k: model.ShipProgress(**v) for k, v in current["ships"].items()}
        gear = model.GearProgress(**current["gear"]) if current["gear"] is not None else None
        result = model.simulate(model.Settings(**profile["settings"]), ships, gear,
                                date.fromisoformat(current["deadline"]), season=args.season)
        print(result.filter_string or "目前沒有需要匯出的過濾器。")
        return
    root = tk.Tk()
    root.iconphoto(True, tk.PhotoImage(file=APP_ICON))
    ResearchApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
