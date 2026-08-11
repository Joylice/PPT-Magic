"""
UI Widget Factory - single API over CustomTkinter and tkinter.

Main window, dialogs and widgets are created through these helpers so the
app has exactly one place mapping CTK parameters (fg_color, text_color,
hover_color, pixel widths) onto their tkinter equivalents (bg, fg,
character widths). Widths are given in pixels; the tkinter fallback
converts them to character units (~10px per char).

Usage: callers never branch on CTK themselves for widget creation.
"""
try:
    import customtkinter as ctk
    CTK = True
except ImportError:
    import tkinter as ctk
    CTK = False
import tkinter as tk

from core.theme import (
    COLOR_BG, COLOR_PANEL, COLOR_BORDER, COLOR_DIALOG_BG,
    COLOR_TEXT, COLOR_TEXT_DIM, FONT_FAMILY,
)


def _tk_chars(px):
    """Convert pixel width to tkinter character units (~10px/char)."""
    return max(1, (px or 0) // 10)


def make_root(title, width, height, min_width=None, min_height=None,
              bg=COLOR_BG):
    """Create the main application window (CTk or Tk)."""
    if CTK:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        root = ctk.CTk()
        root.configure(fg_color=bg)
    else:
        root = tk.Tk()
        root.configure(bg=bg)
    root.title(title)
    root.geometry(f"{width}x{height}")
    if min_width and min_height:
        root.minsize(min_width, min_height)
    return root


def make_toplevel(parent, title, width, height, bg=COLOR_BG, resizable=False):
    """Create a centered dialog window."""
    if CTK:
        win = ctk.CTkToplevel(parent)
        win.configure(fg_color=bg)
    else:
        win = tk.Toplevel(parent)
        win.configure(bg=bg)
    win.title(title)
    win.geometry(f"{width}x{height}")
    win.resizable(resizable, resizable)
    win.update_idletasks()
    x = max(0, (win.winfo_screenwidth() - width) // 2)
    y = max(0, (win.winfo_screenheight() - height) // 2)
    win.geometry(f"+{x}+{y}")
    return win


def make_frame(parent, bg=COLOR_BG, height=None, width=None):
    """Frame. CTK: fg_color=bg; tk: bg=bg. 'transparent' only for CTK."""
    if CTK:
        kwargs = {"fg_color": bg}
        if height is not None:
            kwargs["height"] = height
        if width is not None:
            kwargs["width"] = width
        return ctk.CTkFrame(parent, **kwargs)
    return tk.Frame(parent, bg=COLOR_BG if bg == "transparent" else bg,
                    height=height, width=width)


def make_label(parent, text, font=None, fg=COLOR_TEXT, bg=None):
    """Label. CTK: text_color=fg (bg ignored, transparent); tk: fg/bg."""
    if CTK:
        return ctk.CTkLabel(parent, text=text, font=font, text_color=fg)
    return tk.Label(parent, text=text, font=font, fg=fg,
                    bg=bg or COLOR_BG)


def make_button(parent, text, command=None, fg=None, hover=None,
                width=None, height=None, font=None, disabled=False):
    """Button. fg=None -> default theme color; colored (COLOR_SUCCESS /
    COLOR_DANGER) buttons get white text in the tkinter fallback."""
    if CTK:
        kwargs = dict(text=text, command=command, font=font,
                      fg_color=fg, hover_color=hover,
                      state="disabled" if disabled else "normal")
        if width is not None:
            kwargs["width"] = width
        if height is not None:
            kwargs["height"] = height
        return ctk.CTkButton(parent, **kwargs)
    kwargs = dict(text=text, command=command, relief=tk.FLAT,
                  font=font or (FONT_FAMILY, 10),
                  state="disabled" if disabled else "normal")
    if width:
        kwargs["width"] = _tk_chars(width)
    if fg is None:
        kwargs["bg"] = COLOR_BORDER
        kwargs["fg"] = COLOR_TEXT
    else:
        kwargs["bg"] = fg
        kwargs["fg"] = "white"
    return tk.Button(parent, **kwargs)


def make_entry(parent, show=None, placeholder=None, width=None, font=None):
    """Entry. CTK: placeholder_text; tk: no placeholder support."""
    if CTK:
        kwargs = dict(show=show, placeholder_text=placeholder, font=font)
        if width is not None:
            kwargs["width"] = width
        return ctk.CTkEntry(parent, **kwargs)
    return tk.Entry(parent, show=show, bg=COLOR_PANEL, fg=COLOR_TEXT,
                    relief=tk.FLAT, font=font)


def make_checkbox(parent, text, variable, bg=COLOR_BG, font=None):
    """Checkbox. tk: Checkbutton styled to match the dark theme."""
    if CTK:
        return ctk.CTkCheckBox(parent, text=text, variable=variable, font=font)
    return tk.Checkbutton(parent, text=text, variable=variable,
                          bg=bg, fg=COLOR_TEXT, selectcolor=COLOR_PANEL,
                          activebackground=bg, activeforeground=COLOR_TEXT,
                          font=font or (FONT_FAMILY, 11),
                          relief=tk.FLAT, highlightthickness=0)


def make_slider(parent, from_, to, variable, command=None, bg=COLOR_BG,
                font=None):
    """Slider. CTK: stepped IntVar-compatible; tk: Scale styled dark."""
    if CTK:
        return ctk.CTkSlider(parent, from_=from_, to=to,
                             number_of_steps=100, variable=variable,
                             command=command)
    return tk.Scale(parent, from_=from_, to=to, orient=tk.HORIZONTAL,
                    variable=variable, command=command, showvalue=0,
                    bg=bg, fg=COLOR_TEXT, troughcolor=COLOR_PANEL,
                    highlightthickness=0, relief=tk.FLAT,
                    font=font or (FONT_FAMILY, 10))


def make_optionmenu(parent, values, variable, width=None):
    """Option menu. tk: OptionMenu styled dark."""
    if CTK:
        kwargs = dict(values=list(values), variable=variable)
        if width is not None:
            kwargs["width"] = width
        return ctk.CTkOptionMenu(parent, **kwargs)
    menu = tk.OptionMenu(parent, variable, *values)
    menu.config(bg=COLOR_BORDER, fg=COLOR_TEXT,
                activebackground=COLOR_BORDER, activeforeground=COLOR_TEXT,
                relief=tk.FLAT, highlightthickness=0)
    return menu


def make_scrollbar(parent, command):
    """Scrollbar. CTK: CTkScrollbar; tk: Scrollbar."""
    if CTK:
        return ctk.CTkScrollbar(parent, command=command)
    return tk.Scrollbar(parent, command=command)


def make_text(parent, font=None, fg=COLOR_TEXT, bg=COLOR_PANEL, wrap="word",
              padx=10, pady=10):
    """Text widget. tk.Text in both backends (works inside CTK windows)."""
    return tk.Text(parent, font=font, fg=fg, bg=bg, wrap=wrap,
                   relief=tk.FLAT, padx=padx, pady=pady,
                   highlightthickness=0)
