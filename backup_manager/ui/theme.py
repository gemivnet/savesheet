"""The look of the app: the Stylesheet design system set on ttk.

Values are copied from gemivnet/stylesheet v2.0.0 (tokens.json), light, with the marine
accent. Only the ones the app uses are here; change them there first.

ttk draws no rounded corners and no shadows, so those are left out. A white card on the
tinted ground is what sets a card apart.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont, ttk

SURFACE = "#ffffff"
GROUND = "#ebeff6"  # page with 2.5% of the accent
SUNKEN = "#eaeef5"
LINE_STRONG = "#7c879b"  # edge of anything a person can type in or tick
CONTROL_EDGE = "#d3dae6"  # the ring of shadow-control, around a quiet button
INK = "#172033"
INK_2 = "#434d61"
MUTED = "#566073"
GOOD_INK = "#0b6b2b"
WARN_INK, WARN_SOFT = "#7a4f00", "#fdf0d9"
BAD_INK, BAD_SOFT = "#a81f1f", "#fdeceb"
INFO_INK = "#17529e"
ACCENT = "#0066cc"
ACCENT_HOVER = "#005cb8"  # accent, a tenth darker
ON_ACCENT = "#ffffff"
ACCENT_INK = "#0066cc"
ACCENT_SOFT = "#e0edf9"  # accent-ink 12% over surface

SPACE_1, SPACE_2, SPACE_3, SPACE_4 = 4, 8, 12, 16
CONTROL_SM, CONTROL_MD = 32, 40

# text-body (15px) and text-small (13px), in points so that they follow the screen's scaling.
TEXT_PT, SMALL_PT = 11, 10
SANS = ("Segoe UI", "Roboto", "DejaVu Sans")
MONO = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono")
STRONG = "SheetStrong"  # named fonts, made by apply()
SMALL = "SheetSmall"
LABEL = "SheetLabel"


def apply(root: tk.Tk) -> None:
    """Set fonts, ttk styles and the defaults of the plain tk widgets. Call before building any."""
    have = set(tkfont.families(root))

    def pick(name: str, wanted: tuple[str, ...], size: int) -> None:
        font = tkfont.nametofont(name, root)
        family = next((f for f in wanted if f in have), None)
        if family:
            font.configure(family=family)
        font.configure(size=size)

    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
        pick(name, SANS, TEXT_PT)
    pick("TkHeadingFont", SANS, SMALL_PT)
    pick("TkFixedFont", MONO, SMALL_PT)
    tkfont.nametofont("TkHeadingFont", root).configure(weight="bold")

    body = tkfont.nametofont("TkDefaultFont", root).actual()
    fonts = []
    for name, size, weight in ((STRONG, TEXT_PT, "bold"), (SMALL, SMALL_PT, "normal"),
                               (LABEL, SMALL_PT, "bold")):
        fonts.append(tkfont.Font(root, name=name, exists=False,
                                 **{**body, "size": size, "weight": weight}))
    root._sheet_fonts = fonts  # a named font is deleted when its object is

    root.configure(background=GROUND)
    _ttk_styles(root)
    _tk_defaults(root)


def _ttk_styles(root: tk.Tk) -> None:
    s = ttk.Style(root)
    s.theme_use("clam")  # the one built-in theme that takes these colors, on Windows too

    # Sizes are in the design system's pixels; this turns them into the screen's.
    scale = root.winfo_fpixels("1i") / 96

    def px(value: int) -> int:
        return round(value * scale)

    def line(font: str) -> int:
        return tkfont.nametofont(font, root).metrics("linespace")

    def pad(height: int, font: str, edge: int) -> int:
        """Padding above and below that makes a control `height` tall."""
        return max(0, (px(height) - line(font) - edge) // 2)

    s.configure(".", background=SURFACE, foreground=INK, bordercolor=LINE_STRONG,
                lightcolor=SURFACE, darkcolor=SURFACE, troughcolor=SURFACE, focuscolor=ACCENT_INK,
                selectbackground=ACCENT_SOFT, selectforeground=INK, insertcolor=INK,
                fieldbackground=SURFACE, font="TkDefaultFont")
    s.map(".", foreground=[("disabled", MUTED)])

    # A plain TFrame is a white card or a dialog; Ground is what the cards lie on.
    s.configure("Ground.TFrame", background=GROUND)
    s.configure("Ground.TLabel", background=GROUND)
    s.configure("Label.TLabel", font=LABEL, foreground=INK_2)
    s.configure("Title.TLabel", font=STRONG)
    s.configure("Hint.TLabel", font=SMALL, foreground=MUTED)

    # Tags: a soft fill and no edge.
    s.configure("Tag.TLabel", font=LABEL, foreground=INK_2, background=SUNKEN,
                padding=(px(SPACE_2), px(2)))
    s.configure("Warn.Tag.TLabel", foreground=WARN_INK, background=WARN_SOFT)

    # Quiet button: white, with the thin ring of shadow-control.
    s.configure("TButton", background=SURFACE, font=STRONG, width=0, anchor="center",
                padding=(px(SPACE_3), pad(CONTROL_MD, STRONG, 4)), relief="raised",
                bordercolor=CONTROL_EDGE, lightcolor=SURFACE, darkcolor=SURFACE,
                focuscolor=SURFACE)
    s.map("TButton",
          background=[("disabled", SUNKEN), ("pressed", SUNKEN), ("active", SUNKEN)],
          foreground=[("disabled", LINE_STRONG)],
          focuscolor=[("pressed", SUNKEN), ("active", SUNKEN)],
          bordercolor=[("disabled", CONTROL_EDGE), ("focus", ACCENT_INK)],
          relief=[("pressed", "raised"), ("disabled", "raised")],
          lightcolor=[("focus", ACCENT_INK), ("disabled", SUNKEN), ("pressed", SUNKEN), ("active", SUNKEN)],
          darkcolor=[("focus", ACCENT_INK), ("disabled", SUNKEN), ("pressed", SUNKEN), ("active", SUNKEN)])

    s.configure("Small.TButton", padding=(px(SPACE_3), pad(CONTROL_SM, STRONG, 4)))

    # One per view: the button that does what the view is for.
    s.configure("Primary.TButton", background=ACCENT, foreground=ON_ACCENT, bordercolor=ACCENT,
                lightcolor=ACCENT, darkcolor=ACCENT, focuscolor=ACCENT)
    s.map("Primary.TButton",
          background=[("pressed", ACCENT_HOVER), ("active", ACCENT_HOVER)],
          foreground=[("disabled", MUTED)],
          focuscolor=[("pressed", ACCENT_HOVER), ("active", ACCENT_HOVER)],
          bordercolor=[("focus", ACCENT)],
          lightcolor=[("focus", ON_ACCENT), ("active", ACCENT_HOVER)],
          darkcolor=[("focus", ON_ACCENT), ("active", ACCENT_HOVER)])

    for field in ("TEntry", "TCombobox"):
        s.configure(field, padding=(px(SPACE_3), pad(CONTROL_MD, "TkTextFont", 4)))
        s.map(field, bordercolor=[("focus", ACCENT_INK)], lightcolor=[("focus", ACCENT_INK)],
              fieldbackground=[("readonly", SURFACE)], foreground=[("readonly", INK)])
    s.configure("TCombobox", arrowcolor=MUTED, background=SURFACE, arrowsize=px(SPACE_4))
    s.map("TCombobox", selectbackground=[("readonly", SURFACE)], selectforeground=[("readonly", INK)])

    for toggle in ("TCheckbutton", "TRadiobutton"):
        s.configure(toggle, padding=(0, px(SPACE_1)), indicatorbackground=SURFACE,
                    indicatorforeground=ON_ACCENT, indicatorsize=px(SPACE_4),
                    upperbordercolor=LINE_STRONG, lowerbordercolor=LINE_STRONG,
                    indicatormargin=(0, 0, px(SPACE_2), 0))
        s.map(toggle, background=[("active", SURFACE)],
              indicatorbackground=[("selected", ACCENT_INK), ("pressed", SUNKEN)],
              upperbordercolor=[("selected", ACCENT_INK)], lowerbordercolor=[("selected", ACCENT_INK)])

    # A thin thumb, no arrows and no edges.
    s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    s.configure("Vertical.TScrollbar", background=CONTROL_EDGE, troughcolor=SURFACE,
                bordercolor=SURFACE, lightcolor=CONTROL_EDGE, darkcolor=CONTROL_EDGE,
                gripcount=0, arrowsize=px(SPACE_2))
    # With nothing to scroll, ttk disables the bar: then it is not drawn at all.
    thumb = [("disabled", SURFACE), ("active", LINE_STRONG)]
    s.map("Vertical.TScrollbar", background=thumb, lightcolor=thumb, darkcolor=thumb)

    # A table: no outline and no grid, only its headings in small muted type.
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                rowheight=line("TkDefaultFont") + px(SPACE_3))
    s.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", INK)])
    s.configure("Treeview.Heading", background=SURFACE, foreground=MUTED, bordercolor=SURFACE,
                lightcolor=SURFACE, darkcolor=SURFACE, relief="flat",
                padding=(px(SPACE_2), px(SPACE_1)))
    s.map("Treeview.Heading", background=[("active", SUNKEN)])


def _tk_defaults(root: tk.Tk) -> None:
    """The widgets ttk has no style for. Set as option defaults, so each new one picks them up."""
    defaults = {
        "Toplevel.background": SURFACE,
        "Canvas.background": SURFACE,
        "Text.background": SURFACE,
        "Text.foreground": INK,
        "Text.insertBackground": INK,
        "Text.selectBackground": ACCENT_SOFT,
        "Text.selectForeground": INK,
        "Text.font": "TkFixedFont",
        "Text.relief": "flat",
        "Text.borderWidth": 0,
        "Text.highlightThickness": 1,
        "Text.highlightBackground": LINE_STRONG,
        "Text.highlightColor": ACCENT_INK,
        "Text.padX": SPACE_2,
        "Text.padY": SPACE_2,
        "Menu.background": SURFACE,
        "Menu.foreground": INK,
        "Menu.activeBackground": ACCENT_SOFT,
        "Menu.activeForeground": INK,
        "Menu.disabledForeground": MUTED,
        "Menu.relief": "solid",
        "Menu.borderWidth": 1,
        "Menu.activeBorderWidth": 0,
        "TCombobox*Listbox.background": SURFACE,
        "TCombobox*Listbox.foreground": INK,
        "TCombobox*Listbox.selectBackground": ACCENT_SOFT,
        "TCombobox*Listbox.selectForeground": INK,
    }
    for key, value in defaults.items():
        root.option_add(f"*{key}", value)


# Text that only shows output (the log, test results): nothing to type in, so no edge.
OUTPUT_TEXT = {"highlightthickness": 0}
# The same inside a dialog, which is white itself: a sunken well marks where it is.
WELL_TEXT = {**OUTPUT_TEXT, "background": SUNKEN}
