
"""Traditional Chinese desktop interface for the research recommender."""
import argparse
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont

from PIL import Image, ImageOps, ImageTk

import research as model

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else model.ROOT
APP_ICON = model.ROOT / "assets" / "app.png"
BACKGROUND_IMAGE = model.ROOT / "assets" / "harbor.png"
PROFILE_DIR = APP_DIR / ".local"
PROFILE = PROFILE_DIR / "profile.json"
APP_NAME = "科研推薦器"

NAVY = "#0B2B46"
INK = "#173951"
MUTED = "#426079"
PAPER = "#F4FAFF"
ICE = "#E2F0FB"
EDGE = "#B2CBE0"
BLUE = "#1767A3"
WHITE = "#FFFFFF"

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


def write_profile(profile):
    PROFILE_DIR.mkdir(exist_ok=True)
    stage = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=PROFILE_DIR, prefix="profile-", suffix=".tmp", encoding="utf-8", delete=False
        ) as handle:
            stage = Path(handle.name)
            json.dump(profile, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        stage.replace(PROFILE)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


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
    def __init__(self, parent, artwork, *, header=False):
        super().__init__(parent, background=NAVY, highlightthickness=0, borderwidth=0,
                         height=84 if header else 1)
        self.artwork = artwork
        self.header = header
        self.photo = None
        self.image_id = self.create_image(0, 0, anchor="nw")
        self.bind("<Configure>", self.resize)

    def resize(self, event):
        size = (event.width, event.height)
        image = ImageOps.fit(self.artwork, size, Image.Resampling.LANCZOS,
                             centering=(0.5, 0.49 if self.header else 0.61))
        if self.header:
            width = min(event.width, 620)
            shade = Image.new("RGB", (width, event.height), NAVY)
            ramp = Image.frombytes("L", (256, 1), bytes(min(238, 2 * n) for n in range(255, -1, -1)))
            image.paste(shade, (0, 0), ramp.resize(shade.size, Image.Resampling.BILINEAR))
        self.photo = ImageTk.PhotoImage(image, master=self)
        self.itemconfigure(self.image_id, image=self.photo)


class Dropdown(ttk.Button):
    def __init__(self, parent, variable, values, *, width, menu_width=0, on_select=None):
        super().__init__(parent, style="Dropdown.TButton", command=self.open, width=width)
        self.variable = variable
        self.values = tuple(values)
        self.menu_width = menu_width
        self.on_select = on_select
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

    def open(self):
        if self.popup:
            self.close()
            return
        root = self.winfo_toplevel()
        popup = self.popup = tk.Frame(root, background=EDGE, padx=1, pady=1)
        width = min(max(self.menu_width, self.winfo_width()), root.winfo_width())
        canvas = tk.Canvas(popup, highlightthickness=0, background=PAPER)
        options = ttk.Frame(canvas)
        window = canvas.create_window(0, 0, window=options, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        options.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        buttons = []
        selected_value = self.variable.get()
        for value in self.values:
            button = ttk.Button(options, text=self.caption(value, width - 44),
                                style="SelectedDropdown.TButton" if value == selected_value else "DropdownItem.TButton",
                                command=lambda choice=value: self.select(choice))
            button.pack(fill="x", padx=3, pady=2)
            buttons.append(button)
        full_height = sum(button.winfo_reqheight() + 4 for button in buttons) + 2
        height = min(full_height, 278, root.winfo_height())
        if full_height > height:
            scrollbar = ttk.Scrollbar(popup, orient="vertical", command=canvas.yview)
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
        selected = buttons[self.values.index(selected_value)] if selected_value in self.values else buttons[0]
        selected.focus_set()
        canvas.yview_moveto(selected.winfo_y() / max(1, options.winfo_height()))

        def move(step):
            current = root.focus_get()
            index = buttons.index(current) if current in buttons else buttons.index(selected)
            candidate = buttons[max(0, min(len(buttons) - 1, index + step))]
            candidate.focus_set()
            if candidate.winfo_y() < canvas.canvasy(0):
                canvas.yview_moveto(candidate.winfo_y() / options.winfo_height())
            elif candidate.winfo_y() + candidate.winfo_height() > canvas.canvasy(canvas.winfo_height()):
                canvas.yview_moveto((candidate.winfo_y() + candidate.winfo_height() - canvas.winfo_height())
                                    / options.winfo_height())
            return "break"

        def choose_focused(_):
            current = root.focus_get()
            if current in buttons:
                current.invoke()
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

    def destroy(self):
        self.close(restore_focus=False)
        self.variable.trace_remove("write", self.trace_id)
        super().destroy()


class SeasonPicker(Dropdown):
    def __init__(self, parent, season, on_select):
        variable = tk.IntVar(parent, value=season)
        super().__init__(parent, variable, sorted(model.SEASONS, reverse=True), width=0,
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

        self.configure_style()
        with Image.open(BACKGROUND_IMAGE) as original:
            artwork = original.convert("RGB")
        top = HarborBackground(root, artwork, header=True)
        top.pack(fill="x")
        top.create_text(25, 12, text="科研推薦器", anchor="nw", fill=WHITE,
                        font=("Microsoft JhengHei UI", 19, "bold"))
        top.create_text(26, 51, text="輸入進度與偏好，產生 ALAS 自訂科研過濾器", anchor="nw", fill="#E3F2FF",
                        font=("Microsoft JhengHei UI", 10))

        footer = ttk.Frame(root, padding=(16, 0, 16, 10), style="Footer.TFrame")
        footer.pack(side="bottom", fill="x")
        ttk.Label(footer, textvariable=self.status, style="Footer.TLabel").pack(fill="x", pady=(0, 5))
        self.compute_button = ttk.Button(footer, text="產生推薦", style="Accent.TButton", command=self.compute)
        self.compute_button.pack(fill="x")

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(12, 7))
        self.inputs = ttk.Frame(self.notebook, padding=14)
        self.ranking = ttk.Frame(self.notebook, padding=14)
        self.forecast = ttk.Frame(self.notebook, padding=14)
        for page in (self.inputs, self.ranking, self.forecast):
            HarborBackground(page, artwork).place(relwidth=1, relheight=1, bordermode="ignore")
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

    def configure_style(self):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.root.configure(background=NAVY)
        self.root.option_add("*Font", ("Microsoft JhengHei UI", 10))
        style.configure("TFrame", background=PAPER)
        style.configure("Footer.TFrame", background=NAVY)
        style.configure("Footer.TLabel", background=NAVY, foreground="#E3F2FF")
        style.configure("TLabelframe", background=PAPER, bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
        style.configure("TLabelframe.Label", background=PAPER, foreground=INK,
                        font=("Microsoft JhengHei UI", 12, "bold"))
        style.configure("TLabel", background=PAPER, foreground=INK)
        style.configure("TSeparator", background=EDGE)
        style.configure("TCheckbutton", background=PAPER, foreground=INK)
        style.map("TCheckbutton", background=[("active", PAPER)])
        style.configure("TEntry", foreground=INK, fieldbackground=WHITE,
                        bordercolor=EDGE, lightcolor=WHITE, darkcolor=WHITE)
        style.map("TEntry", bordercolor=[("focus", BLUE)])
        style.configure("TButton", background=ICE, foreground=INK, bordercolor=EDGE)
        style.map("TButton", background=[("pressed", EDGE), ("active", "#D3E8F9")])
        style.layout("Dropdown.TButton", style.layout("TMenubutton"))
        style.configure("Dropdown.TButton", anchor="w", justify="left", padding=(4, 2), background=ICE,
                        foreground=INK, bordercolor=EDGE)
        style.configure("DropdownItem.TButton", anchor="w", justify="left", padding=(8, 4))
        style.configure("SelectedDropdown.TButton", anchor="w", justify="left", padding=(8, 4),
                        background=BLUE, foreground=WHITE)
        style.map("SelectedDropdown.TButton", background=[("active", "#1A74B6")])
        style.configure("Treeview", rowheight=26, background=WHITE, fieldbackground=WHITE,
                        bordercolor=EDGE, foreground=INK, font=("Microsoft JhengHei UI", 10))
        style.configure("Treeview.Heading", background=ICE, foreground=INK, bordercolor=EDGE,
                        font=("Microsoft JhengHei UI", 10, "bold"))
        style.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", WHITE)])
        style.configure("Accent.TButton", background=BLUE, foreground=WHITE, padding=(18, 12),
                        bordercolor="#4D9AD0", lightcolor=BLUE, darkcolor=BLUE,
                        font=("Microsoft JhengHei UI", 12, "bold"))
        style.map("Accent.TButton", background=[("pressed", "#104E80"), ("active", "#1A74B6")])
        style.configure("Section.TLabel", font=("Microsoft JhengHei UI", 11, "bold"), foreground=INK)
        style.configure("Help.TLabel", font=("Microsoft JhengHei UI", 9), foreground=MUTED)
        style.configure("Difference.TLabel", font=("Microsoft JhengHei UI", 10, "bold"), foreground=BLUE)
        style.configure("TNotebook", background=NAVY, bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
        style.configure("TNotebook.Tab", bordercolor=EDGE, padding=(16, 7))
        style.map("TNotebook.Tab", background=[("selected", PAPER), ("active", ICE), ("!selected", "#D0E4F5")],
                  foreground=[("selected", "#125782"), ("!selected", INK)])
        if "vista" in style.theme_names():
            indicator = "Settings.Checkbutton.indicator"
            if indicator not in style.element_names():
                style.element_create(indicator, "from", "vista", "Checkbutton.indicator")
            style.layout("Settings.TCheckbutton", [
                ("Checkbutton.padding", {"sticky": "nswe", "children": [
                    (indicator, {"side": "left"}),
                    ("Checkbutton.focus", {"side": "left", "children": [
                        ("Checkbutton.label", {"sticky": "w"}),
                    ]}),
                ]}),
            ])

    def build_inputs(self):
        self.inputs.columnconfigure(0, weight=2)
        self.inputs.columnconfigure(1, weight=1)
        weights = ttk.LabelFrame(self.inputs, text="科研權重與限制", padding=8)
        weights.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.progress_panel = ttk.LabelFrame(self.inputs, text="目前進度與目標", padding=10)
        self.progress_panel.grid(row=0, column=1, sticky="new", padx=(10, 0))
        self.progress_panel.columnconfigure(1, weight=1)
        ttk.Label(self.progress_panel, text="期數", style="Section.TLabel").grid(row=0, column=0, padx=(2, 10), sticky="w")
        self.season_picker = SeasonPicker(self.progress_panel, self.season, self.change_season)
        self.season_picker.grid(row=0, column=1, sticky="ew", pady=(0, 5))
        self.progress_body = ttk.Frame(self.progress_panel)
        self.progress_body.grid(row=1, column=0, columnspan=2, sticky="ew")
        weights.columnconfigure(2, weight=1)
        self.numbers = {}
        for row, (key, label, help_text) in enumerate(NUMERIC_FIELDS):
            var = tk.StringVar()
            self.numbers[key] = var
            ttk.Label(weights, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Entry(weights, textvariable=var, width=13).grid(row=row, column=1, sticky="w", padx=(8, 10), pady=2)
            ttk.Label(weights, text=help_text, style="Help.TLabel", wraplength=290, justify="left").grid(
                row=row, column=2, sticky="w", pady=2)
        switch_start = len(NUMERIC_FIELDS) + 1
        ttk.Separator(weights).grid(row=switch_start - 1, column=0, columnspan=3, sticky="ew", pady=5)
        self.switches = {}
        for row, (key, label, help_text) in enumerate(SWITCHES, switch_start):
            var = tk.BooleanVar()
            self.switches[key] = var
            ttk.Checkbutton(weights, text=label, variable=var, style="Settings.TCheckbutton").grid(
                row=row, column=0, columnspan=2, sticky="w", pady=1)
            ttk.Label(weights, text=help_text, style="Help.TLabel", wraplength=290, justify="left").grid(
                row=row, column=2, sticky="w", pady=1)
        i = switch_start + len(SWITCHES)
        self.fallback = tk.StringVar()
        ttk.Label(weights, text="ALAS 保底").grid(row=i, column=0, sticky="w", pady=(5, 0))
        self.fallback_picker = Dropdown(weights, self.fallback, FALLBACK, width=13, menu_width=155)
        self.fallback_picker.grid(row=i, column=1, sticky="w", padx=(8, 10), pady=(5, 0))
        ttk.Label(weights, text="清單都無法選時，可用最短或最省規則跨期選擇。", style="Help.TLabel",
                  wraplength=290, justify="left").grid(row=i, column=2, sticky="w", pady=(5, 0))
        ttk.Button(weights, text="還原權重預設", command=self.restore_weights).grid(
            row=i + 1, column=0, columnspan=2, sticky="w", pady=(5, 0))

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
            ttk.Label(progress, text=ship["name"] + ("（彩）" if ship["rarity"] == "dr" else "（金）"),
                      wraplength=128).grid(
                row=r, column=0, sticky="w", pady=4, padx=2)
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
                control = Dropdown(pane, var, goal_choices, width=5, menu_width=75)
            else:
                control = ttk.Entry(pane, textvariable=var, width=7, justify="right")
            control.grid(row=row, column=i, sticky="w", padx=2, pady=4)
        difference = tk.StringVar()
        ttk.Label(pane, textvariable=difference, style="Difference.TLabel", anchor="e", width=5).grid(
            row=row, column=4, sticky="ew", padx=2, pady=4)
        return result, difference

    def create_table(self, parent, specs, rows):
        frame = ttk.Frame(parent)
        table = ttk.Treeview(frame, columns=[x[0] for x in specs], show="headings", height=rows)
        for key, label, width in specs:
            table.heading(key, text=label)
            table.column(key, width=width, stretch=key in ("project", "filter", "name"),
                         anchor="w" if key in ("name", "project", "filter", "stage", "status") else "e")
        y = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=y.set)
        table.pack(side="left", fill="both", expand=True)
        y.pack(side="right", fill="y")
        table.tag_configure("alt", background="#EDF6FD")
        table.tag_configure("late", foreground="#9F3927")
        return frame, table

    def build_ranking(self):
        panel = ttk.Frame(self.ranking, padding=10)
        panel.pack(fill="both", expand=True)
        spec = [("rank","順位",48),("project","科研項目",157),("filter","ALAS 條件",184),
                ("hours","時數",50),("coins","物資",62),("cube","魔方",42),("part","部件",48),
                ("score","分數",90),("stage","刷新策略",122)]
        frame, self.table = self.create_table(panel, spec, 10)
        frame.pack(fill="both", expand=True)
        table_toolbar = ttk.Frame(panel)
        table_toolbar.pack(fill="x", pady=(6, 8))
        ttk.Label(table_toolbar, textvariable=self.filter_summary).pack(side="left")
        ttk.Button(table_toolbar, text="匯出優先級 CSV", command=self.save_csv).pack(side="right")
        info = ttk.Frame(panel)
        info.pack(fill="x")
        ttk.Label(info, text="自訂科研過濾器", style="Section.TLabel").pack(side="left")
        ttk.Button(info, text="複製", command=self.copy_filter).pack(side="right", padx=(8, 0))
        ttk.Button(info, text="儲存純文字", command=self.save_filter).pack(side="right")
        self.filter_text = tk.Text(panel, height=6, wrap="word", padx=8, pady=6,
                                   background=WHITE, foreground=INK, highlightbackground=EDGE,
                                   highlightthickness=1, borderwidth=0, font=("Consolas", 10))
        self.filter_text.pack(fill="x", pady=(6, 6))
        ttk.Label(panel, text="貼到 ALAS 的「自訂科研過濾器」。若有資源限制，ALAS 的物資、魔方與部件開關也要一致。",
                  style="Help.TLabel", wraplength=930).pack(anchor="w")

    def build_forecast(self):
        panel = ttk.Frame(self.forecast, padding=10)
        panel.pack(fill="x")
        cols = [("name","艦船／裝備",250),("remaining","還缺圖紙",90),("rate","估計日均",100),
                ("target","截止日前需要日均",137),("date","估計達標日",119),("status","截止日判定",104)]
        max_targets = max(len(data["ships"]) + bool(data["gear"]) for data in model.SEASONS.values())
        f, self.forecast_table = self.create_table(panel, cols, max_targets)
        f.pack(fill="x")
        ttk.Label(panel, textvariable=self.forecast_summary, justify="left",
                  wraplength=940).pack(anchor="w", pady=14)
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
                    table.delete(*table.get_children())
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
        for table in (self.table, self.forecast_table):
            table.delete(*table.get_children())
        for row in r.rows:
            opt = row.option
            stage = "刷新前" if row.rank <= settings.cutoff else "刷新後備選"
            self.table.insert("", "end",
                values=(row.rank,opt.label,opt.selector,f"{opt.hours:g}",f"{opt.coins:,}",opt.cubes,opt.parts,
                        f"{row.score:,.1f}",stage), tags=("alt",) if row.rank % 2 == 0 else ())
        rank_count = r.rows[-1].rank if r.rows else 0
        self.filter_summary.set(
            f"第 {self.season} 期・{rank_count} 個名次・{len(r.rows)} 條推薦規則・刷新前接受前 {min(settings.cutoff, rank_count)} 名"
            if r.filter_string else "目前設定沒有需要匯出的過濾器。")
        self.show_filter(r.filter_string)

        for i, entry in enumerate(r.estimates):
            state = ("已達標" if entry.remaining == 0 else "無法估算" if entry.finish is None
                     else "期限內" if entry.finish <= deadline else "預估逾期")
            tags = (("alt",) if i % 2 else ()) + (("late",) if state in ("無法估算","預估逾期") else ())
            self.forecast_table.insert("", "end",
                values=(entry.name,entry.remaining,f"{entry.daily:.3f}",
                        f"{entry.needed_daily:.3f}" if entry.needed_daily is not None else "—",
                        entry.finish.isoformat() if entry.finish is not None else "—",state),tags=tags)
        finishes = [e.finish for e in r.estimates]
        overall = max(finishes).isoformat() if all(finishes) else "有目標無法估算"
        warning = "" if r.converged else "\n校正時順位循環變動，採用最後一輪的估算。"
        self.forecast_summary.set(
            f"截止日 {deadline.isoformat()}　整體估計 {overall}\n"
            f"原表參考性價比 {r.score_reference:,.2f}　刷新後 {r.score_after_refresh:,.2f}　"
            f"估計使用刷新 {r.refresh_used:.1%}　過濾失敗 {r.refresh_failure:.2%}\n"
            f"每日估計 {r.daily_research:.1f} 項　物資 {r.daily_coins:,.0f}　魔方 {r.daily_cubes:.1f}　"
            f"部件 {r.daily_parts:.1f}　心智單元 {r.daily_mind:.1f}" + warning)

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
