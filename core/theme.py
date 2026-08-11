"""
UI Theme - central color and font constants.

All UI widgets should reference these constants instead of raw hex
strings so the whole app can be re-themed from one place.

Note: config.py keeps its own literal defaults (avatar_color etc.) because
they are persisted data, not code-level styling.
"""
# --- Backgrounds ---
COLOR_BG = "#0d1117"           # main window / presentation background
COLOR_PANEL = "#161b22"        # entry / textbox / panel background
COLOR_BORDER = "#21262d"       # frames, borders, drag handle
COLOR_DIALOG_BG = "#1a1a2e"    # settings dialog background

# --- Text ---
COLOR_TEXT = "#c9d1d9"         # primary text
COLOR_TEXT_BRIGHT = "#e6edf3"  # titles / bright text
COLOR_TEXT_DIM = "#8899aa"     # secondary / status text
COLOR_TEXT_MUTED = "#484f58"   # hints

# --- Accent & status ---
COLOR_ACCENT = "#4A90D9"          # accent blue (highlights, links)
COLOR_SUCCESS = "#238636"         # success / primary action green
COLOR_SUCCESS_HOVER = "#2ea043"   # hover for success buttons
COLOR_DANGER = "#da3633"          # danger / destructive actions
COLOR_DANGER_HOVER = "#f85149"    # hover for danger buttons

# --- Typography ---
FONT_FAMILY = "Microsoft YaHei UI"
