"""
PPT Digital Human - Presentation Window
Full-screen presentation mode with embedded PPT preview + digital human avatar
+ TTS narration, all synchronized to the same current_slide index.
"""
import os
import random
import sys
import threading
import time

# Try customtkinter
try:
    import customtkinter as ctk
    CTK = True
    # CTkToplevel's internal titlebar styling withdraws/reverts the window
    # and breaks -fullscreen (also causes Windows access violations after
    # repeated create/destroy); disable it before any CTkToplevel is created.
    ctk.CTkToplevel._deactivate_windows_window_header_manipulation = True
except ImportError:
    import tkinter as ctk
    CTK = False

import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.avatar import AvatarWidget
from core.tts_engine import TTSEngine
from core.presenter import PPTPresenter
from core.ppt_preview import PPTPreview
from core.theme import (
    COLOR_BG, COLOR_PANEL, COLOR_BORDER,
    COLOR_TEXT, COLOR_TEXT_BRIGHT, COLOR_TEXT_DIM, COLOR_TEXT_MUTED,
    COLOR_ACCENT, COLOR_SUCCESS, COLOR_SUCCESS_HOVER,
    COLOR_DANGER, COLOR_DANGER_HOVER, FONT_FAMILY,
)
from config import load_config, save_config


class PresentationWindow:
    """Full-screen presentation window with digital human."""

    def __init__(self, parent, slides_data, scripts, ppt_path=None):
        """
        Args:
            parent: Parent tkinter window
            slides_data: List of slide dicts from ppt_parser
            scripts: List of {"index": int, "script": str} dicts
            ppt_path: Path to PPT file (optional, for COM control + preview)
        """
        self.parent = parent
        self.slides = slides_data
        self.scripts = {s["index"]: s["script"] for s in scripts}
        self.ppt_path = ppt_path
        self.current_slide = 0
        self.is_playing = False
        self._config = load_config()
        self.auto_advance = self._config.get("auto_advance", True)
        self.external_play = self._config.get("external_ppt_play", False)
        self._preview_ready = False
        self._ppt_photo = None      # keep PhotoImage reference alive
        self._poll_job = None       # external-slide polling job id
        self._last_external_index = None
        self._gesture_job = None    # random-gesture scheduler job id
        self._closed = False
        self._current_boundaries = []  # word timestamps of the playing script
        self._subtitle_job = None      # pending subtitle refresh job id
        self._gap_points = []          # pause positions that trigger a nod
        self._next_gap_i = 0
        self._last_gesture_ms = -1e9

        # Fullscreen / PPT fullscreen preview / floating avatar state
        self._is_fullscreen = True
        self._ppt_fullscreen_win = None
        self._ppt_fs_label = None
        self._ppt_fs_info = None
        self._ppt_fs_photo = None
        self._avatar_win = None
        self._avatar_visible = True
        self._avatar_drag = None

        # Initialize engines
        self.tts = TTSEngine()
        self.presenter = PPTPresenter()
        self.preview = PPTPreview()

        # Build window
        self._build_window()

        # Start background export of PPT/PDF preview images
        if self.ppt_path:
            ext = os.path.splitext(self.ppt_path)[1].lower()
            self._is_pdf = (ext == ".pdf")
            if self._is_pdf:
                # PDF: render directly with PyMuPDF (no LibreOffice needed)
                threading.Thread(target=self._export_preview, daemon=True).start()
            elif self.preview.is_available():
                threading.Thread(target=self._export_preview, daemon=True).start()
            else:
                self._preview_ready = False
        else:
            self._is_pdf = False
            self._preview_ready = False

    # ============================================
    # Window construction
    # ============================================

    def _build_window(self):
        """Build the full-screen presentation window."""
        # Create window
        if CTK:
            self.window = ctk.CTkToplevel(self.parent)
        else:
            self.window = tk.Toplevel(self.parent)

        self.window.title("数字人演讲模式")
        self.window.configure(bg=COLOR_BG)

        # Full screen (Esc exits fullscreen first, then closes the window).
        # CTkToplevel may still interfere with the -fullscreen attribute during
        # its first few hundred ms, so re-assert it on <Map> and on a few
        # delayed callbacks until the window has fully settled.
        self._keep_fullscreen()
        self.window.bind("<Map>", self._keep_fullscreen)
        self.window.after(50, self._keep_fullscreen)
        self.window.after(200, self._keep_fullscreen)
        self.window.after(500, self._keep_fullscreen)
        # TEMP diagnostic: log real window state to locate the fullscreen issue
        self._fs_diag("build-end")
        self.window.after(1000, lambda: self._fs_diag("after-1s"))
        self.window.after(3000, lambda: self._fs_diag("after-3s"))
        self.window.bind("<Escape>", self._on_escape)
        self.window.bind("<F11>", lambda e: self.toggle_fullscreen())
        self.window.bind("<p>", lambda e: self.open_ppt_fullscreen())
        self.window.bind("<P>", lambda e: self.open_ppt_fullscreen())
        self.window.bind("<space>", lambda e: self.toggle_play())
        self.window.bind("<Right>", lambda e: self.next_slide())
        self.window.bind("<Left>", lambda e: self.prev_slide())

        # Focus the presentation window; no grab_set so the floating avatar
        # window stays interactive (drag, hide/show button)
        self.window.focus_force()

        # Layout: left = embedded PPT preview, right = avatar + script
        self.left_frame = tk.Frame(self.window, bg=COLOR_BG)
        self.left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True,
                             padx=(20, 10), pady=20)

        # Real-time subtitle bar (packed BOTTOM first, spans the width)
        self.subtitle_label = tk.Label(self.left_frame, text="",
            font=(FONT_FAMILY, 15), bg=COLOR_BG, fg=COLOR_TEXT_BRIGHT,
            wraplength=900, justify=tk.CENTER)
        self.subtitle_label.pack(side=tk.BOTTOM, pady=(8, 0))

        self.right_frame = tk.Frame(self.window, bg=COLOR_BG, width=340)
        self.right_frame.pack(side=tk.RIGHT, fill=tk.Y, padx=(10, 20), pady=20)
        self.right_frame.pack_propagate(False)

        # --- Left: Embedded PPT preview ---
        self.ppt_label = tk.Label(self.left_frame,
            text="正在加载PPT预览...", bg=COLOR_PANEL,
            fg=COLOR_TEXT_DIM, font=(FONT_FAMILY, 12))
        self.ppt_label.pack(fill=tk.BOTH, expand=True)
        # Click the preview to open the fullscreen PPT preview
        self.ppt_label.bind("<Button-1>", self.open_ppt_fullscreen)

        # Slide info label (over the preview area)
        self.slide_info_label = tk.Label(self.left_frame,
            text="", font=(FONT_FAMILY, 12),
            bg=COLOR_BG, fg=COLOR_ACCENT)
        self.slide_info_label.pack(pady=(8, 0))

        # Status label
        self.status_label = tk.Label(self.right_frame,
            text="就绪", font=(FONT_FAMILY, 11),
            bg=COLOR_BG, fg=COLOR_TEXT_DIM)
        self.status_label.pack(pady=5)

        # Slide title
        self.title_label = tk.Label(self.right_frame,
            text="", font=(FONT_FAMILY, 16, "bold"),
            bg=COLOR_BG, fg=COLOR_TEXT_BRIGHT, wraplength=380, justify=tk.LEFT)
        self.title_label.pack(anchor="w", pady=(5, 10))

        # Script text (scrollable)
        if CTK:
            self.script_box = ctk.CTkTextbox(self.right_frame,
                font=(FONT_FAMILY, 13),
                text_color=COLOR_TEXT,
                fg_color=COLOR_PANEL,
                wrap="word", height=360)
            self.script_box.pack(fill=tk.BOTH, expand=True)
        else:
            self.script_frame = tk.Frame(self.right_frame, bg=COLOR_PANEL)
            self.script_frame.pack(fill=tk.BOTH, expand=True)
            self.script_scroll = tk.Scrollbar(self.script_frame)
            self.script_scroll.pack(side=tk.RIGHT, fill=tk.Y)
            self.script_box = tk.Text(self.script_frame,
                font=(FONT_FAMILY, 13),
                bg=COLOR_PANEL, fg=COLOR_TEXT,
                wrap="word", yscrollcommand=self.script_scroll.set,
                relief=tk.FLAT, padx=15, pady=15)
            self.script_scroll.config(command=self.script_box.yview)
            self.script_box.pack(fill=tk.BOTH, expand=True)

        self.script_box.configure(state="disabled")

        # Controls bar
        self.controls_frame = tk.Frame(self.right_frame, bg=COLOR_BG)
        self.controls_frame.pack(fill=tk.X, pady=(12, 0))

        if CTK:
            self.btn_prev = ctk.CTkButton(self.controls_frame,
                text="上一页", command=self.prev_slide,
                width=90, height=36)
            self.btn_prev.pack(side=tk.LEFT, padx=4)

            self.btn_play = ctk.CTkButton(self.controls_frame,
                text="开始演讲", command=self.toggle_play,
                width=110, height=36, fg_color=COLOR_SUCCESS, hover_color=COLOR_SUCCESS_HOVER)
            self.btn_play.pack(side=tk.LEFT, padx=4)

            self.btn_next = ctk.CTkButton(self.controls_frame,
                text="下一页", command=self.next_slide,
                width=90, height=36)
            self.btn_next.pack(side=tk.LEFT, padx=4)

            self.btn_avatar = ctk.CTkButton(self.controls_frame,
                text="隐藏数字人", command=self._toggle_avatar_window,
                width=100, height=36)
            self.btn_avatar.pack(side=tk.RIGHT, padx=4)

            self.btn_close = ctk.CTkButton(self.controls_frame,
                text="退出", command=self.close,
                width=70, height=36, fg_color=COLOR_DANGER, hover_color=COLOR_DANGER_HOVER)
            self.btn_close.pack(side=tk.RIGHT, padx=4)
        else:
            self.btn_prev = tk.Button(self.controls_frame,
                text="上一页", command=self.prev_slide,
                font=(FONT_FAMILY, 10), width=8)
            self.btn_prev.pack(side=tk.LEFT, padx=4)

            self.btn_play = tk.Button(self.controls_frame,
                text="开始演讲", command=self.toggle_play,
                font=(FONT_FAMILY, 10), width=10,
                bg=COLOR_SUCCESS, fg="white")
            self.btn_play.pack(side=tk.LEFT, padx=4)

            self.btn_next = tk.Button(self.controls_frame,
                text="下一页", command=self.next_slide,
                font=(FONT_FAMILY, 10), width=8)
            self.btn_next.pack(side=tk.LEFT, padx=4)

            self.btn_avatar = tk.Button(self.controls_frame,
                text="隐藏数字人", command=self._toggle_avatar_window,
                font=(FONT_FAMILY, 10), width=9)
            self.btn_avatar.pack(side=tk.RIGHT, padx=4)

            self.btn_close = tk.Button(self.controls_frame,
                text="退出", command=self.close,
                font=(FONT_FAMILY, 10), width=6,
                bg=COLOR_DANGER, fg="white")
            self.btn_close.pack(side=tk.RIGHT, padx=4)

        # Keyboard hint
        self.hint_label = tk.Label(self.right_frame,
            text="空格=播放/暂停  ←→=翻页  P=PPT全屏  F11=窗口切换  Esc=退出",
            font=(FONT_FAMILY, 9),
            bg=COLOR_BG, fg=COLOR_TEXT_MUTED)
        self.hint_label.pack(side=tk.BOTTOM, pady=(8, 0))

        # Floating avatar window (draggable, position remembered)
        self._build_avatar_window()

        # Display first slide
        self._update_display()

        # Open PPT in external presentation mode (optional, off by default —
        # the embedded preview already shows slides and the CLI presenter
        # cannot be remote-controlled)
        if self.ppt_path and self.external_play:
            threading.Thread(target=self._open_ppt, daemon=True).start()

    # ============================================
    # Fullscreen / windowed switching
    # ============================================

    def _fs_diag(self, tag):
        """TEMP diagnostic: log real window state to locate the fullscreen issue."""
        try:
            with open("_fs_diag.log", "a", encoding="utf-8") as f:
                f.write("{} state={} fs={} geom={} screen={}x{} parent_state={} is_fs={}\n".format(
                    tag, self.window.state(),
                    self.window.attributes("-fullscreen"),
                    self.window.winfo_geometry(),
                    self.window.winfo_screenwidth(),
                    self.window.winfo_screenheight(),
                    self.parent.state(), self._is_fullscreen))
        except Exception:
            pass

    def _keep_fullscreen(self, event=None):
        """Re-assert fullscreen unless the user switched to windowed mode."""
        if self._is_fullscreen and not self._closed:
            self.window.attributes("-fullscreen", True)

    def _on_escape(self, event=None):
        """Esc: close PPT fullscreen first, then exit fullscreen, then close."""
        if self._ppt_fullscreen_win is not None:
            self._close_ppt_fullscreen()
            return
        if self._is_fullscreen:
            self.toggle_fullscreen()
            return
        self.close()

    def toggle_fullscreen(self):
        """Toggle between fullscreen and windowed (1280x800 centered) mode."""
        self._is_fullscreen = not self._is_fullscreen
        if self._is_fullscreen:
            self.window.attributes("-fullscreen", True)
        else:
            self.window.attributes("-fullscreen", False)
            w, h = 1280, 800
            sw = self.window.winfo_screenwidth()
            sh = self.window.winfo_screenheight()
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2)
            self.window.geometry(f"{w}x{h}+{x}+{y}")
        self._fs_diag("toggle")
        # Show the current mode in the hint bar so windowed mode is obvious
        if hasattr(self, "hint_label"):
            if self._is_fullscreen:
                self.hint_label.configure(text=(
                    "空格=播放/暂停 ←→=翻页 P=PPT全屏 F11=窗口切换 Esc=退出"))
            else:
                self.hint_label.configure(text=(
                    "窗口模式：按 F11 返回全屏，Esc 关闭"))
        # Re-render the preview at the new panel size once layout settles
        if self._preview_ready:
            self.window.after(250, self._update_ppt_preview)

    # ============================================
    # PPT fullscreen preview
    # ============================================

    def open_ppt_fullscreen(self, event=None):
        """Open the current slide in a fullscreen preview window."""
        if not self._preview_ready or self._ppt_fullscreen_win is not None:
            return
        win = tk.Toplevel(self.window)
        win.attributes("-fullscreen", True)
        win.configure(bg="black")
        win.bind("<Escape>", lambda e: self._close_ppt_fullscreen())
        win.bind("<Right>", lambda e: self._fs_next())
        win.bind("<Left>", lambda e: self._fs_prev())

        label = tk.Label(win, bg="black")
        label.pack(fill=tk.BOTH, expand=True)
        info = tk.Label(win, text="", bg="black", fg="white",
                        font=(FONT_FAMILY, 12))
        info.pack(side=tk.BOTTOM, pady=10)

        self._ppt_fullscreen_win = win
        self._ppt_fs_label = label
        self._ppt_fs_info = info
        # Render as soon as the fullscreen window is mapped (short black gap)
        self.window.after(50, self._update_ppt_fullscreen)

    def _update_ppt_fullscreen(self, _retry=0):
        """Render the current slide into the fullscreen preview window."""
        if self._ppt_fullscreen_win is None or not self._preview_ready:
            return
        try:
            win = self._ppt_fullscreen_win
            win.update_idletasks()
            lw = win.winfo_width()
            lh = win.winfo_height()
            if lw < 200 or lh < 200:
                if _retry < 5:
                    self.window.after(200 * (_retry + 1),
                                      lambda: self._update_ppt_fullscreen(_retry + 1))
                return
            slide = self.slides[self.current_slide]
            idx = slide["index"]
            self.preview._cache.pop(idx, None)
            self.preview._cache.pop(f"photo_{idx}", None)
            photo = self.preview.get_slide_photoimage(idx, lw, lh - 40,
                                                      master=self._ppt_fs_label)
            if photo is not None:
                self._ppt_fs_photo = photo
                self._ppt_fs_label.config(image=photo, text="")
            self._ppt_fs_info.config(
                text=f"第 {self.current_slide + 1} / {len(self.slides)} 页  |  ← → 翻页  |  Esc 退出")
        except Exception:
            pass

    def _fs_next(self):
        """Next slide inside the fullscreen PPT preview."""
        self.next_slide()
        self._update_ppt_fullscreen()

    def _fs_prev(self):
        """Previous slide inside the fullscreen PPT preview."""
        self.prev_slide()
        self._update_ppt_fullscreen()

    def _close_ppt_fullscreen(self):
        """Close the fullscreen PPT preview window (Esc)."""
        if self._ppt_fullscreen_win is not None:
            try:
                self._ppt_fullscreen_win.destroy()
            except Exception:
                pass
        self._ppt_fullscreen_win = None
        self._ppt_fs_label = None
        self._ppt_fs_info = None
        self._ppt_fs_photo = None

    # ============================================
    # Floating avatar window
    # ============================================

    def _build_avatar_window(self):
        """Build the draggable floating avatar window (always on top)."""
        self._avatar_win = tk.Toplevel(self.window)
        self._avatar_win.overrideredirect(True)
        self._avatar_win.attributes("-topmost", True)
        self._avatar_win.configure(bg=COLOR_BG)

        # Drag handle at the top
        self._avatar_handle = tk.Frame(self._avatar_win, bg=COLOR_BORDER,
                                       height=12, cursor="fleur")
        self._avatar_handle.pack(fill=tk.X, side=tk.TOP)
        self._avatar_handle.bind("<Button-1>", self._drag_start)
        self._avatar_handle.bind("<B1-Motion>", self._drag_move)
        self._avatar_handle.bind("<ButtonRelease-1>", self._drag_end)

        self.avatar = AvatarWidget(self._avatar_win, size=280,
                                   bg_color=COLOR_BG, accent=COLOR_ACCENT)
        self.avatar.pack(padx=10, pady=(8, 4))

        self._avatar_close = tk.Label(self._avatar_win, text="✕ 隐藏数字人",
                                      bg=COLOR_BG, fg=COLOR_TEXT_DIM,
                                      font=(FONT_FAMILY, 9),
                                      cursor="hand2")
        self._avatar_close.pack(pady=(0, 8))
        self._avatar_close.bind("<Button-1>",
                                lambda e: self._toggle_avatar_window())

        # Restore saved position, default to bottom-right corner
        w, h = 320, 400
        pos = self._config.get("avatar_window_pos")
        x = y = None
        if isinstance(pos, str) and "," in pos:
            try:
                x, y = (int(v.strip()) for v in pos.split(","))
            except (ValueError, TypeError):
                x = y = None
        if x is None or y is None:
            sw = self._avatar_win.winfo_screenwidth()
            sh = self._avatar_win.winfo_screenheight()
            x = max(0, sw - w - 40)
            y = max(0, sh - h - 80)
        self._avatar_win.geometry(f"{w}x{h}+{x}+{y}")

    def _toggle_avatar_window(self):
        """Show or hide the floating avatar window."""
        if self._avatar_win is None:
            return
        if self._avatar_visible:
            self._avatar_win.withdraw()
            self._avatar_visible = False
        else:
            self._avatar_win.deiconify()
            self._avatar_visible = True
        text = "隐藏数字人" if self._avatar_visible else "显示数字人"
        self.btn_avatar.configure(text=text)

    def _drag_start(self, event):
        """Record the drag offset when the mouse presses the handle."""
        self._avatar_drag = (event.x_root - self._avatar_win.winfo_x(),
                             event.y_root - self._avatar_win.winfo_y())

    def _drag_move(self, event):
        """Move the floating avatar window while dragging."""
        if self._avatar_drag:
            x = event.x_root - self._avatar_drag[0]
            y = event.y_root - self._avatar_drag[1]
            self._avatar_win.geometry(f"+{x}+{y}")

    def _drag_end(self, event):
        """Persist the position when the drag ends."""
        if self._avatar_drag:
            self._avatar_drag = None
            self._save_avatar_pos()

    def _save_avatar_pos(self):
        """Save the floating avatar position to config."""
        try:
            x = self._avatar_win.winfo_x()
            y = self._avatar_win.winfo_y()
            cfg = load_config()
            cfg["avatar_window_pos"] = f"{x},{y}"
            save_config(cfg)
        except Exception:
            pass

    # ============================================
    # PPT preview export
    # ============================================

    def _export_preview(self):
        """Export all slides to PNG in background thread."""
        try:
            if self._is_pdf:
                self.preview.export_pdf(self.ppt_path)
            else:
                self.preview.export_all(self.ppt_path)
            if self._closed:
                return
            self._preview_ready = True
            self.window.after(0, self._update_ppt_preview)
        except Exception:
            self._preview_ready = False
            self.window.after(0, lambda: self.ppt_label.config(
                text="预览不可用，已切换文字模式"))

    def _update_ppt_preview(self, _retry=0):
        """Refresh the embedded PPT preview image for the current slide."""
        if not self._preview_ready:
            return

        # Force layout so winfo_width/height return real values
        self.window.update_idletasks()
        lw = self.left_frame.winfo_width()
        lh = self.left_frame.winfo_height()

        # If still too small, retry up to 5 times with increasing delay
        if lw < 200 or lh < 200:
            if _retry < 5:
                self.window.after(200 * (_retry + 1),
                                  lambda: self._update_ppt_preview(_retry + 1))
            return

        slide = self.slides[self.current_slide]
        idx = slide["index"]

        # Clear cached image so it re-renders at current panel size
        self.preview._cache.pop(idx, None)
        self.preview._cache.pop(f"photo_{idx}", None)

        # Use a PhotoImage sized to the left panel
        width = max(320, min(1920, lw))
        height = max(180, min(1080, lh - 60))
        photo = self.preview.get_slide_photoimage(idx, width, height,
                                                  master=self.ppt_label)
        if photo is not None:
            self._ppt_photo = photo
            self.ppt_label.config(image=photo, text="")
        else:
            self.ppt_label.config(text=f"第 {self.current_slide + 1} 页预览加载中...")

    def _open_ppt(self):
        """Open PPT in presentation mode (background thread)."""
        time.sleep(0.5)  # Wait for window to render
        self.presenter.open_presentation(self.ppt_path)
        # Start polling external slide index (双向同步)
        self.window.after(500, self._poll_external_slide)

    def _poll_external_slide(self):
        """Poll the external presentation slide index and sync the preview.

        Note: without Office COM, get_current_slide() always returns 1, so
        external sync is disabled; navigation uses the embedded preview.
        """
        if self._closed:
            return
        try:
            ext_idx = self.presenter.get_current_slide()
            if ext_idx is not None and ext_idx != self._last_external_index:
                self._last_external_index = ext_idx
                local = ext_idx - 1  # 1-based -> 0-based
                if 0 <= local < len(self.slides) and local != self.current_slide:
                    self.current_slide = local
                    self._update_display()
        except Exception:
            pass
        self._poll_job = self.window.after(500, self._poll_external_slide)

    # ============================================
    # Display update
    # ============================================

    def _update_display(self):
        """Update the display for current slide (preview + script + info)."""
        if self.current_slide >= len(self.slides):
            return

        slide = self.slides[self.current_slide]
        script = self.scripts.get(slide["index"], "")

        # Update labels
        self.slide_info_label.config(
            text=f"第 {self.current_slide + 1} / {len(self.slides)} 页"
        )

        title = slide.get("title") or f"第 {slide['index']} 页"
        self.title_label.config(text=title)

        # Update script
        self.script_box.configure(state="normal")
        self.script_box.delete("1.0", tk.END)
        self.script_box.insert("1.0", script)
        self.script_box.configure(state="disabled")

        # Update embedded PPT preview
        if self._preview_ready:
            self._update_ppt_preview()

    # ============================================
    # Playback control
    # ============================================

    def toggle_play(self):
        """Toggle play/pause narration."""
        if self.is_playing:
            self._stop_playback()
        else:
            self._start_playback()

    def _start_playback(self):
        """Start narrating the current slide."""
        if self.current_slide >= len(self.slides):
            return

        self.is_playing = True
        # Wave hello when starting the first slide; the gesture auto-returns
        # to the speaking state (do NOT set_state here — that would cancel it)
        if self.current_slide == 0:
            if not self.avatar.play_gesture("wave", return_state="speaking"):
                self.avatar.set_state("speaking")
        else:
            self.avatar.set_state("speaking")
        self.status_label.config(text="正在演讲...")
        self.btn_play.configure(text="暂停")

        slide = self.slides[self.current_slide]
        script = self.scripts.get(slide["index"], "")

        # Occasional gestures keep the avatar lively during long speeches
        self._schedule_random_gesture()

        # Prefetch the next slide's audio so auto-advance plays instantly
        if self.current_slide + 1 < len(self.slides):
            next_script = self.scripts.get(
                self.slides[self.current_slide + 1]["index"], "")
            if next_script.strip():
                self.tts.prefetch(next_script)

        if not script.strip():
            self._on_speech_complete()
            return

        # Synthesize with word-level timestamps, then play with real-time
        # lip-sync + subtitles driven by the actual playback position
        def on_tts_ready(result):
            if result:
                audio_path, boundaries = result
                self._current_boundaries = boundaries or []
                self._gap_points = self._compute_gap_points(
                    self._current_boundaries)
                self._next_gap_i = 0
                self._last_gesture_ms = -1e9
                self.tts.play_audio(
                    audio_path,
                    on_complete=self._on_speech_complete,
                    progress_callback=self._on_play_progress)
            else:
                self._on_speech_complete()

        self.avatar.start_audio_sync()
        self.subtitle_label.config(text="正在合成语音...")
        self.tts.synthesize_with_boundaries_async(script, on_tts_ready)

    def _on_play_progress(self, pos_ms):
        """Playback progress (~30Hz, worker thread): drive mouth + subtitles."""
        try:
            self.window.after(0, self._apply_progress, pos_ms)
        except Exception:
            pass

    def _apply_progress(self, pos_ms):
        """Apply playback position on the UI thread: mouth level + subtitle."""
        if self._closed or not self.is_playing:
            return
        bounds = self._current_boundaries
        level = self.tts._level_at(bounds, self._boundary_starts(), pos_ms)
        self.avatar.set_audio_level(level)

        # Nod at sentence pauses so gestures follow the speech rhythm
        self._maybe_gesture_at_gaps(pos_ms)

        if self._subtitle_job:
            try:
                self.window.after_cancel(self._subtitle_job)
            except Exception:
                pass
        self._subtitle_job = self.window.after(0, self._update_subtitle, pos_ms)

    def _boundary_starts(self):
        """Cached list of word start times (ms) for the current script."""
        cached = getattr(self, "_boundary_starts_cache", None)
        key = getattr(self, "_boundary_starts_key", None)
        if cached is not None and key == id(self._current_boundaries):
            return cached
        starts = [b["start_ms"] for b in self._current_boundaries]
        self._boundary_starts_cache = starts
        self._boundary_starts_key = id(self._current_boundaries)
        return starts

    @staticmethod
    def _compute_gap_points(boundaries, min_gap_ms=380):
        """Positions of long pauses between words (sentence breaks).

        These drive the mid-speech nods so body motion is tied to the
        actual narration rhythm instead of random timers.
        """
        points = []
        for i in range(len(boundaries) - 1):
            end = boundaries[i]["start_ms"] + boundaries[i]["duration_ms"]
            gap = boundaries[i + 1]["start_ms"] - end
            if gap >= min_gap_ms:
                points.append(end + gap * 0.4)
        return points

    def _maybe_gesture_at_gaps(self, pos_ms):
        """Trigger a nod when playback crosses a sentence pause."""
        while (self._next_gap_i < len(self._gap_points)
               and pos_ms >= self._gap_points[self._next_gap_i]):
            point = self._gap_points[self._next_gap_i]
            self._next_gap_i += 1
            # Throttle: at most one gesture per ~2.5s of speech
            if point - self._last_gesture_ms >= 2500:
                self._last_gesture_ms = point
                self.avatar.play_gesture("nod", return_state="speaking")
                break

    def _update_subtitle(self, pos_ms):
        """Show the words currently being spoken as a live subtitle."""
        if self._closed:
            return
        bounds = self._current_boundaries
        if not bounds:
            return
        i = self._word_index_at(pos_ms)
        if i < 0:
            self.subtitle_label.config(text="")
            return
        start = max(0, i - 3)
        end = min(len(bounds), i + 4)
        text = "".join(b["text"] for b in bounds[start:end])
        if len(text) > 28:
            text = text[-28:]
        self.subtitle_label.config(text=text)

    def _word_index_at(self, pos_ms):
        """Index of the word being spoken at pos_ms (-1 before start)."""
        import bisect
        starts = self._boundary_starts()
        if not starts:
            return -1
        i = bisect.bisect_right(starts, pos_ms) - 1
        if i >= 0:
            b = self._current_boundaries[i]
            if pos_ms <= b["start_ms"] + b["duration_ms"] + 150:
                return i
        return i if pos_ms >= starts[0] else -1

    def _stop_playback(self):
        """Stop current narration."""
        self.is_playing = False
        if self._gesture_job:
            try:
                self.window.after_cancel(self._gesture_job)
            except Exception:
                pass
            self._gesture_job = None
        self.tts.stop()
        self.avatar.stop_audio_sync()
        self.avatar.set_state("idle")
        self.subtitle_label.config(text="")
        self.status_label.config(text="已暂停")
        self.btn_play.configure(text="继续演讲")

    def _on_speech_complete(self):
        """Called when TTS playback for current slide is done."""
        self.avatar.stop_audio_sync()
        self.avatar.set_state("idle")
        self.is_playing = False
        self.subtitle_label.config(text="")

        if self.auto_advance and self.current_slide < len(self.slides) - 1:
            self.status_label.config(text="自动翻页中...")
            self.window.after(1000, self.next_slide_auto)
        else:
            if self.current_slide >= len(self.slides) - 1:
                self.status_label.config(text="演讲完毕")
                self.btn_play.configure(text="重新开始")
            else:
                self.status_label.config(text="就绪")
                self.btn_play.configure(text="开始演讲")

    def next_slide_auto(self):
        """Auto-advance to next slide and continue playing."""
        self.next_slide()
        self._start_playback()

    def _schedule_random_gesture(self):
        """Schedule a random nod gesture 10~18s into the narration."""
        if self._gesture_job:
            try:
                self.window.after_cancel(self._gesture_job)
            except Exception:
                pass
            self._gesture_job = None
        if self._closed or not self.is_playing:
            return
        delay = random.randint(10000, 18000)
        self._gesture_job = self.window.after(delay, self._random_gesture)

    def _random_gesture(self):
        """Play a mid-speech gesture, then resume speaking animation.

        Only used as a fallback when no word boundaries are available;
        with boundaries the nodding follows the actual speech pauses.
        """
        if self._closed or not self.is_playing:
            return
        if not self._gap_points:
            gesture = random.choice(("nod", "nod", "wave"))
            self.avatar.play_gesture(gesture, return_state="speaking")
        self._schedule_random_gesture()

    def next_slide(self):
        """Go to next slide."""
        if self.current_slide < len(self.slides) - 1:
            self._stop_playback()
            self.current_slide += 1
            self._update_display()
            self.presenter.next_slide()
            self.avatar.play_gesture("nod")  # 翻页点头（结束自动回 idle）

    def prev_slide(self):
        """Go to previous slide."""
        if self.current_slide > 0:
            self._stop_playback()
            self.current_slide -= 1
            self._update_display()
            self.presenter.prev_slide()
            self.avatar.play_gesture("nod")  # 翻页点头（结束自动回 idle）

    def goto_slide(self, index):
        """Jump to a specific slide."""
        if 0 <= index < len(self.slides):
            self._stop_playback()
            self.current_slide = index
            self._update_display()
            self.presenter.goto_slide(index + 1)

    def close(self):
        """Close presentation window."""
        self._closed = True
        if self._poll_job:
            try:
                self.window.after_cancel(self._poll_job)
            except Exception:
                pass
        if self._gesture_job:
            try:
                self.window.after_cancel(self._gesture_job)
            except Exception:
                pass
        self._close_ppt_fullscreen()
        if self._avatar_win is not None:
            try:
                self._avatar_win.destroy()
            except Exception:
                pass
            self._avatar_win = None
        self._stop_playback()
        self.tts.cleanup()
        self.presenter.close()
        self.preview.cleanup()
        try:
            self.window.destroy()
        except Exception:
            pass
        # Restore the main window hidden by _start_presentation
        try:
            self.parent.deiconify()
        except Exception:
            pass

    def destroy(self):
        """Alias for close."""
        self.close()
