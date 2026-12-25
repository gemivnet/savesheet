"""The look of the app: the Stylesheet design system set on ttk.

Values are copied from gemivnet/stylesheet v1.0.1 (tokens.json), style crisp-light with the
marine accent. Only the ones the app uses are here; change them there first.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont, ttk

PAGE = "#f5f5f7"
SURFACE = "#ffffff"
SUNKEN = "#eeeef0"
LINE = "#e5e5ea"  # decoration only
LINE_STRONG = "#7f7f86"  # edge of anything a person can press or type in
INK = "#1d1d1f"
INK_2 = "#3a3a3c"
MUTED = "#5e5e63"
GOOD_INK = "#1e6b34"
WARN_INK = "#9a3d00"
BAD_INK = "#b0001a"
INFO_INK = "#0058b0"
ACCENT = "#0066cc"
ON_ACCENT = "#ffffff"
ACCENT_INK = "#0066cc"
ACCENT_SOFT = "#e0edf9"  # accent-ink 12% over surface

SPACE_1, SPACE_2, SPACE_3 = 4, 8, 12

# The system's 13px text, in points so that it follows the screen's scaling.
TEXT_PT = 10
SANS = ("Segoe UI", "Roboto", "DejaVu Sans")
MONO = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono")
STRONG = "SheetStrong"  # a named font, made by apply()


def apply(root: tk.Tk) -> None:
    """Set fonts, ttk styles and the defaults of the plain tk widgets. Call before building any."""
    have = set(tkfont.families(root))

    def pick(name: str, wanted: tuple[str, ...]) -> None:
        font = tkfont.nametofont(name, root)
        family = next((f for f in wanted if f in have), None)
        if family:
            font.configure(family=family)
        font.configure(size=TEXT_PT)

    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
        pick(name, SANS)
    pick("TkFixedFont", MONO)
    tkfont.nametofont("TkHeadingFont", root).configure(weight="normal")
    body = tkfont.nametofont("TkDefaultFont", root)
    strong = tkfont.Font(root, name=STRONG, exists=False, **body.actual())
    strong.configure(weight="bold")
    root._sheet_strong = strong  # a named font is deleted when its object is

    root.configure(background=PAGE)
    _ttk_styles(root, body.metrics("linespace"))
    _tk_defaults(root)


def _ttk_styles(root: tk.Tk, line: int) -> None:
    s = ttk.Style(root)
    s.theme_use("clam")  # the one built-in theme that takes these colors, on Windows too

    s.configure(".", background=SURFACE, foreground=INK, bordercolor=LINE_STRONG,
                lightcolor=SURFACE, darkcolor=SURFACE, troughcolor=SUNKEN, focuscolor=ACCENT_INK,
                selectbackground=ACCENT_SOFT, selectforeground=INK, insertcolor=INK,
                fieldbackground=SURFACE, font="TkDefaultFont")
    s.map(".", foreground=[("disabled", MUTED)])

    s.configure("Page.TFrame", background=PAGE)
    s.configure("Page.TLabel", background=PAGE, foreground=MUTED)

    s.configure("TButton", background=SURFACE, font=STRONG, padding=(10, 4), width=0,
                anchor="center", relief="raised")
    s.map("TButton",
          background=[("disabled", SURFACE), ("pressed", SUNKEN), ("active", SUNKEN)],
          bordercolor=[("disabled", LINE), ("focus", ACCENT_INK)],
          relief=[("pressed", "raised"), ("disabled", "raised")],
          lightcolor=[("focus", ACCENT_INK), ("disabled", SURFACE), ("pressed", SUNKEN), ("active", SUNKEN)],
          darkcolor=[("focus", ACCENT_INK), ("disabled", SURFACE), ("pressed", SUNKEN), ("active", SUNKEN)])

    s.configure("Small.TButton", padding=(SPACE_2, 1))

    # One per view: the button that does what the view is for.
    s.configure("Primary.TButton", background=ACCENT, foreground=ON_ACCENT, bordercolor=ACCENT,
                lightcolor=ACCENT, darkcolor=ACCENT)
    s.map("Primary.TButton",
          background=[("pressed", ACCENT), ("active", ACCENT)],
          bordercolor=[("focus", ACCENT)],
          lightcolor=[("focus", ON_ACCENT), ("active", ON_ACCENT)],
          darkcolor=[("focus", ON_ACCENT), ("active", ON_ACCENT)])

    for field in ("TEntry", "TCombobox"):
        s.configure(field, padding=(SPACE_2, 5))
        s.map(field, bordercolor=[("focus", ACCENT_INK)], lightcolor=[("focus", ACCENT_INK)],
              fieldbackground=[("readonly", SURFACE)], foreground=[("readonly", INK)])
    s.configure("TCombobox", arrowcolor=MUTED, background=SURFACE)
    s.map("TCombobox", selectbackground=[("readonly", SURFACE)], selectforeground=[("readonly", INK)])

    for toggle in ("TCheckbutton", "TRadiobutton"):
        s.configure(toggle, padding=(0, 2), indicatorbackground=SURFACE, indicatorforeground=ON_ACCENT,
                    upperbordercolor=LINE_STRONG, lowerbordercolor=LINE_STRONG,
                    indicatormargin=(0, 0, SPACE_2, 0))
        s.map(toggle, background=[("active", SURFACE)],
              indicatorbackground=[("selected", ACCENT_INK), ("pressed", SUNKEN)],
              upperbordercolor=[("selected", ACCENT_INK)], lowerbordercolor=[("selected", ACCENT_INK)])

    s.configure("TScrollbar", background=LINE, troughcolor=SUNKEN, bordercolor=LINE,
                lightcolor=LINE, darkcolor=LINE, arrowcolor=MUTED, gripcount=0)
    s.map("TScrollbar", background=[("active", SUNKEN)])

    # A panel with its title above the card.
    s.configure("TLabelframe", bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE,
                labeloutside=True, labelmargins=(0, 0, 0, SPACE_1), padding=SPACE_1)
    s.configure("TLabelframe.Label", font=STRONG, background=SURFACE)
    # On the page, only the title strip is page colored: the caller fills the card with a frame.
    s.configure("Page.TLabelframe", background=PAGE, padding=1)
    s.configure("Page.TLabelframe.Label", background=PAGE)

    s.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, bordercolor=LINE,
                lightcolor=SURFACE, darkcolor=SURFACE, rowheight=line + 4)
    s.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", INK)])
    s.configure("Treeview.Heading", background=SURFACE, foreground=INK_2, bordercolor=LINE,
                lightcolor=SURFACE, darkcolor=SURFACE, relief="flat", padding=(SPACE_2, SPACE_1))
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
        "Text.padY": SPACE_1,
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


# Text that only shows output (the log, test results): a well, not something to type in.
OUTPUT_TEXT = {"background": SUNKEN, "highlightbackground": LINE}
