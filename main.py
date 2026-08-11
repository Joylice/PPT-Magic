"""
PPT Digital Human - Main Application
A desktop app for PPT-based digital human presentation.

Features:
1. Upload PPT and parse slides
2. Generate narration scripts with LLM
3. Edit scripts per slide
4. Start presentation with TTS + digital human avatar
"""
import os
import sys
import threading
import json
import time

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# Ensure project path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from config import (
    load_config, save_config, TTS_VOICES,
    BASE_DIR as CONFIG_BASE_DIR
)
from core.ppt_parser import parse_pptx, get_ppt_summary
from core.pdf_parser import parse_pdf, get_pdf_summary
from core.script_generator import generate_all_scripts, generate_script
from core.ppt_preview import PPTPreview
from core.tts_engine import TTSEngine
from core.avatar import AvatarWidget
from core.utils import _sanitize_error
from core.theme import (
    COLOR_BG, COLOR_PANEL, COLOR_TEXT, COLOR_TEXT_DIM,
    COLOR_ACCENT, COLOR_SUCCESS, COLOR_SUCCESS_HOVER, FONT_FAMILY,
)
from core.ui_widgets import (
    make_root, make_frame, make_label, make_button,
    make_scrollbar, make_text,
)
from settings_dialog import SettingsDialog
from presentation_window import PresentationWindow


class App:
    """Main Application."""

    def __init__(self):
        self.slides = []
        self.scripts = []
        self.ppt_path = None
        self.project_path = None
        self.current_slide_idx = 0
        self.is_generating = False
        self._dirty = False
        self.presentation_window = None
        self.preview = None
        self._preview_ready = False
        self._thumb_photo = None  # keep PhotoImage reference alive
        self._preview_tts = None      # TTS engine for script audition
        self._preview_playing = False

        self._build_window()

    def _build_window(self):
        """Build the main application window."""
        self.root = make_root("PPT 数字人汇报系统", 1100, 700, 900, 600)

        self._build_ui()

        # Maximize to fill the screen (keeps the title bar and taskbar)
        self.root.update_idletasks()
        self.root.state("zoomed")

        # Confirm saving unsaved scripts on close
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        """Build the main window UI (one definition for CTK and tk)."""
        # ===== Top Bar =====
        top_bar = make_frame(self.root, bg=COLOR_PANEL, height=56)
        top_bar.pack(fill=tk.X)
        top_bar.pack_propagate(False)

        make_label(top_bar, "PPT 数字人汇报系统",
                   font=(FONT_FAMILY, 16, "bold"),
                   fg=COLOR_ACCENT, bg=COLOR_PANEL).pack(side=tk.LEFT, padx=20)

        make_button(top_bar, "导入PPT", self._upload_ppt,
                    width=100, height=32).pack(side=tk.LEFT, padx=5)

        self.btn_generate = make_button(top_bar, "生成讲解稿",
            self._generate_scripts, width=120, height=32, disabled=True)
        self.btn_generate.pack(side=tk.LEFT, padx=5)

        self.btn_present = make_button(top_bar, "开始演讲",
            self._start_presentation, width=120, height=32,
            fg=COLOR_SUCCESS, hover=COLOR_SUCCESS_HOVER, disabled=True)
        self.btn_present.pack(side=tk.LEFT, padx=5)

        self.btn_save_project = make_button(top_bar, "保存项目",
            self._save_project, width=90, height=32, disabled=True)
        self.btn_save_project.pack(side=tk.LEFT, padx=5)

        make_button(top_bar, "打开项目", self._load_project,
                    width=90, height=32).pack(side=tk.LEFT, padx=5)

        make_button(top_bar, "设置", self._open_settings,
                    width=80, height=32).pack(side=tk.RIGHT, padx=15)

        # ===== Main Content =====
        content = make_frame(self.root, bg=COLOR_BG)
        content.pack(fill=tk.BOTH, expand=True)

        # Left: Slide list
        left_panel = make_frame(content, bg=COLOR_PANEL, width=280)
        left_panel.pack(side=tk.LEFT, fill=tk.Y)
        left_panel.pack_propagate(False)

        make_label(left_panel, "幻灯片列表",
                   font=(FONT_FAMILY, 14, "bold"),
                   fg=COLOR_TEXT, bg=COLOR_PANEL).pack(pady=10)

        # File info
        self.file_label = make_label(left_panel, "未导入PPT文件",
                                     fg=COLOR_TEXT_DIM,
                                     font=(FONT_FAMILY, 11),
                                     bg=COLOR_PANEL)
        self.file_label.pack(pady=(0, 10))

        # Digital human preview (packed BOTTOM first so it stays anchored)
        self.avatar = AvatarWidget(left_panel, size=220,
                                   bg_color=COLOR_PANEL, accent=COLOR_ACCENT)
        self.avatar.pack(side=tk.BOTTOM, pady=(0, 10))

        # Slide listbox
        list_frame = make_frame(left_panel, bg="transparent")
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5)

        self.slide_listbox = tk.Listbox(list_frame,
            font=(FONT_FAMILY, 11),
            bg=COLOR_PANEL, fg=COLOR_TEXT,
            selectbackground=COLOR_ACCENT,
            selectforeground="white",
            relief=tk.FLAT, highlightthickness=0,
            activestyle="none")
        self.slide_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = make_scrollbar(list_frame, self.slide_listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.slide_listbox.config(yscrollcommand=scrollbar.set)

        self.slide_listbox.bind("<<ListboxSelect>>", self._on_slide_select)

        # Right: Script editor
        right_panel = make_frame(content, bg=COLOR_BG)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        # Slide title display
        self.title_display = make_label(right_panel, "请导入PPT文件后开始",
            font=(FONT_FAMILY, 16),
            fg=COLOR_TEXT, bg=COLOR_BG)
        self.title_display.pack(anchor="w", padx=20, pady=15)

        # Slide content preview
        self.content_frame = make_frame(right_panel, bg=COLOR_PANEL)
        self.content_frame.pack(fill=tk.X, padx=20, pady=(0, 10))

        # Thumbnail preview area (shows PPT page image when available)
        self.thumb_label = tk.Label(self.content_frame,
            text="PPT 预览加载中...", bg=COLOR_PANEL,
            fg=COLOR_TEXT_DIM, font=(FONT_FAMILY, 11))
        self.thumb_label.pack(fill=tk.X, padx=15, pady=(10, 0))

        # Script editor toolbar
        script_bar = make_frame(right_panel, bg="transparent")
        script_bar.pack(fill=tk.X, padx=20, pady=(10, 5))
        make_label(script_bar, "讲解稿（可编辑）",
                   font=(FONT_FAMILY, 13),
                   fg=COLOR_TEXT, bg=COLOR_BG).pack(side=tk.LEFT)
        self.char_count_label = make_label(script_bar, "0 字",
            font=(FONT_FAMILY, 11), fg=COLOR_TEXT_DIM, bg=COLOR_BG)
        self.char_count_label.pack(side=tk.LEFT, padx=10)
        self.btn_regen_one = make_button(script_bar, "重新生成此页",
            self._regen_current_script, width=110, height=26, disabled=True)
        self.btn_regen_one.pack(side=tk.RIGHT, padx=(6, 0))
        self.btn_preview_script = make_button(script_bar, "试听",
            self._preview_script, width=70, height=26, disabled=True)
        self.btn_preview_script.pack(side=tk.RIGHT)

        # Script editor (tk.Text in both backends, shared scrollbar wiring)
        editor_holder = make_frame(right_panel, bg=COLOR_BG)
        editor_holder.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 15))

        self.script_editor = make_text(editor_holder,
            font=(FONT_FAMILY, 13),
            fg=COLOR_TEXT, bg=COLOR_PANEL, wrap="word")
        self.script_editor.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        editor_scroll = make_scrollbar(editor_holder,
                                       self.script_editor.yview)
        editor_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.script_editor.config(yscrollcommand=editor_scroll.set)
        self.script_editor.bind("<KeyRelease>",
                                lambda e: self._update_char_count())

        # Save script button
        self.btn_save_script = make_button(right_panel, "保存讲解稿",
            self._save_current_script, width=120, height=32, disabled=True)
        self.btn_save_script.pack(anchor="e", padx=20, pady=(0, 10))

        # Status bar
        self.status_bar = make_label(self.root, "就绪",
                                     fg=COLOR_TEXT_DIM,
                                     font=(FONT_FAMILY, 11),
                                     bg=COLOR_BG)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=5)

    # ===== Event Handlers =====

    def _upload_ppt(self):
        """Handle PPT/PDF upload."""
        file_path = filedialog.askopenfilename(
            title="选择演示文件",
            filetypes=[
                ("演示文稿", "*.pptx *.pdf"),
                ("PowerPoint 演示文稿", "*.pptx"),
                ("PDF 文档", "*.pdf"),
            ]
        )
        if not file_path:
            return
    
        ext = os.path.splitext(file_path)[1].lower()
        is_pdf = ext == ".pdf"
    
        self._set_status("正在解析PDF..." if is_pdf else "正在解析 PPT...")
    
        def worker():
            try:
                if is_pdf:
                    self.slides = parse_pdf(file_path)
                else:
                    self.slides = parse_pptx(file_path)
                self.ppt_path = file_path

                # Pre-fill scripts with empty content (before any UI callback
                # so _select_slide always sees a consistent scripts list)
                self.scripts = [{"index": s["index"], "script": ""} for s in self.slides]
                self.project_path = None
                self._dirty = False

                filename = os.path.basename(file_path)
                self._set_status(f"已加载: {filename} ({len(self.slides)}页)")

                # Update file label
                file_text = f"{filename}\n{len(self.slides)} 页"
                self.root.after(0, lambda: self.file_label.configure(text=file_text))

                # Update slide list
                self.root.after(0, self._update_slide_list)

                # Enable buttons
                self.root.after(0, self._enable_controls)

                # Start PPT preview export in background
                self._start_preview_export(file_path)

                # Select first slide
                self.root.after(0, lambda: self._select_slide(0))

            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror(
                    "错误", f"文件解析失败:\n{_sanitize_error(e)}"))
                self._set_status("文件解析失败")

        threading.Thread(target=worker, daemon=True).start()

    def _start_preview_export(self, file_path):
        """Start background export of PPT/PDF slide thumbnails."""
        try:
            if self.preview is not None:
                self.preview.cleanup()
            self.preview = PPTPreview()
            self._preview_ready = False

            ext = os.path.splitext(file_path)[1].lower()
            is_pdf = ext == ".pdf"

            # PDF files can be rendered directly via PyMuPDF (no LibreOffice needed)
            if is_pdf:
                def export_worker():
                    try:
                        self.preview.export_pdf(file_path)
                        self._preview_ready = True
                        self.root.after(0, self._update_thumbnail)
                    except Exception as e:
                        self._preview_ready = False
                        msg = _sanitize_error(e)
                        print(f"[Preview Export Error] {msg}")
                        self.root.after(0, lambda: self.thumb_label.configure(
                            text=f"PDF预览导出失败：{msg}"))

                threading.Thread(target=export_worker, daemon=True).start()
                return

            # PPTX requires LibreOffice for conversion
            if not self.preview.is_available():
                self.root.after(0, lambda: self.thumb_label.configure(
                    text="PPT预览不可用（需安装 LibreOffice），显示文字摘要"))
                return

            def export_worker():
                try:
                    self.preview.export_all(file_path)
                    self._preview_ready = True
                    self.root.after(0, self._update_thumbnail)
                except Exception as e:
                    self._preview_ready = False
                    msg = _sanitize_error(e)
                    print(f"[Preview Export Error] {msg}")
                    self.root.after(0, lambda: self.thumb_label.configure(
                        text=f"PPT预览导出失败：{msg}"))

            threading.Thread(target=export_worker, daemon=True).start()
        except Exception:
            self._preview_ready = False

    def _update_thumbnail(self):
        """Refresh the current slide thumbnail in the main window."""
        if not self._preview_ready or not self.slides:
            return
        slide = self.slides[self.current_slide_idx]
        try:
            photo = self.preview.get_slide_photoimage(
                slide["index"], width=560, height=315, master=self.thumb_label)
            if photo is not None:
                self._thumb_photo = photo
                self.thumb_label.configure(image=photo, text="")
        except Exception:
            pass

    def _update_slide_list(self):
        """Update the slide listbox."""
        self.slide_listbox.delete(0, tk.END)
        for slide in self.slides:
            title = slide.get("title") or f"第 {slide['index']} 页"
            display = f"{slide['index']}. {title}"
            self.slide_listbox.insert(tk.END, display)

    def _enable_controls(self):
        """Enable buttons after PPT is loaded."""
        self.btn_generate.configure(state="normal")
        self.btn_present.configure(state="normal")
        self.btn_save_script.configure(state="normal")
        self.btn_save_project.configure(state="normal")
        self.btn_regen_one.configure(state="normal")
        self.btn_preview_script.configure(state="normal")

    def _on_slide_select(self, event=None):
        """Handle slide list selection."""
        selection = self.slide_listbox.curselection()
        if not selection:
            return
        idx = selection[0]
        self._select_slide(idx)

    def _select_slide(self, idx):
        """Select and display a slide."""
        if idx < 0 or idx >= len(self.slides):
            return

        # Save current script if needed
        self._save_current_script_silent()

        self.current_slide_idx = idx
        slide = self.slides[idx]

        # Update title
        title = slide.get("title") or f"第 {slide['index']} 页"
        self.title_display.configure(text=title)

        # Update thumbnail preview
        self._update_thumbnail()

        # Update script editor
        script = ""
        for s in self.scripts:
            if s["index"] == slide["index"]:
                script = s["script"]
                break

        self.script_editor.delete("1.0", tk.END)
        self.script_editor.insert("1.0", script)
        self._update_char_count()

        # Select in listbox
        self.slide_listbox.selection_clear(0, tk.END)
        self.slide_listbox.selection_set(idx)

    def _generate_scripts(self):
        """Generate narration scripts for all slides."""
        if not self.slides:
            return

        api_key = load_config().get("openai_api_key", "")
        if not api_key:
            result = messagebox.askyesno("提示",
                "未配置 OpenAI API Key，将使用内置模板生成讲解稿。\n\n是否继续？\n\n（建议在设置中配置API Key以获得更好的效果）")
            if not result:
                return

        self.is_generating = True
        self._set_status("正在生成讲解稿...")
        self.avatar.set_state("thinking")

        self.btn_generate.configure(state="disabled", text="生成中...")

        total = len(self.slides)

        def progress_callback(current, total_slides):
            self.root.after(0, lambda: self._set_status(
                f"正在生成讲解稿: {current}/{total_slides} 页"))

        def worker():
            try:
                results = generate_all_scripts(self.slides, progress_callback)
                self.scripts = results
                self._dirty = True
                self.root.after(0, lambda: self._set_status("讲解稿生成完毕"))
                self.root.after(0, lambda: self.avatar.set_state("idle"))
                self.root.after(0, lambda: self._select_slide(self.current_slide_idx))

                self.root.after(0, lambda: self.btn_generate.configure(
                    state="normal", text="重新生成"))

            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror(
                    "错误", f"生成失败:\n{_sanitize_error(e)}"))
                self.root.after(0, lambda: self.avatar.set_state("idle"))
                self._set_status("生成失败")
            finally:
                self.is_generating = False

        threading.Thread(target=worker, daemon=True).start()

    def _save_current_script(self):
        """Save the current script from editor."""
        self._save_current_script_silent()
        self._set_status("讲解稿已保存")

    def _save_current_script_silent(self):
        """Save script without status update."""
        if not self.slides or self.current_slide_idx >= len(self.slides):
            return

        text = self.script_editor.get("1.0", tk.END).strip()

        slide_idx = self.slides[self.current_slide_idx]["index"]

        for s in self.scripts:
            if s["index"] == slide_idx:
                if s["script"] != text:
                    self._dirty = True
                s["script"] = text
                break

    # ===== Project save / load =====

    def _save_project(self, path=None):
        """Save slides + scripts to a JSON project file."""
        if not self.slides:
            return
        self._save_current_script_silent()

        if path is None:
            path = self.project_path
        if path is None:
            base = os.path.splitext(os.path.basename(self.ppt_path or "项目"))[0]
            path = filedialog.asksaveasfilename(
                title="保存项目", defaultextension=".json",
                initialfile=f"{base}.ppdh.json",
                filetypes=[("数字人项目文件", "*.json")])
            if not path:
                return

        data = {
            "app": "ppt_digital_human",
            "version": 1,
            "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ppt_path": self.ppt_path,
            "slides": self.slides,
            "scripts": self.scripts,
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as e:
            messagebox.showerror("错误", f"项目保存失败:\n{_sanitize_error(e)}")
            return

        self.project_path = path
        self._dirty = False
        self._set_status(f"项目已保存: {os.path.basename(path)}")

    def _load_project(self):
        """Open a saved project (slides + scripts)."""
        path = filedialog.askopenfilename(
            title="打开项目",
            filetypes=[("数字人项目文件", "*.json")])
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            slides = data["slides"]
            scripts = data["scripts"]
            if (not isinstance(slides, list) or not isinstance(scripts, list)
                    or not slides):
                raise ValueError("项目文件内容不完整")
        except Exception as e:
            messagebox.showerror("错误", f"打开项目失败:\n{_sanitize_error(e)}")
            return

        # Resolve the PPT file (may have been moved since saving)
        ppt_path = data.get("ppt_path")
        if not ppt_path or not os.path.exists(ppt_path):
            messagebox.showinfo("提示",
                "项目关联的 PPT 文件不在原位置，请重新选择该 PPT 文件以恢复预览。")
            ppt_path = filedialog.askopenfilename(
                title="选择PPT文件",
                filetypes=[("PowerPoint 演示文稿", "*.pptx")])
            if not ppt_path:
                return

        self.slides = slides
        self.scripts = scripts
        self.ppt_path = ppt_path
        self.project_path = path
        self.current_slide_idx = 0
        self._dirty = False

        filename = os.path.basename(ppt_path)
        self._set_status(f"已打开项目: {os.path.basename(path)}")
        self.file_label.configure(text=f"{filename}\n{len(self.slides)} 页")
        self._update_slide_list()
        self._enable_controls()
        self._start_preview_export(ppt_path)
        self._select_slide(0)

    # ===== Single-slide regeneration & script audition =====

    def _regen_current_script(self):
        """Regenerate the narration script for the current slide only."""
        if not self.slides or self.is_generating:
            return

        slide = self.slides[self.current_slide_idx]
        total = len(self.slides)
        self.is_generating = True
        self._set_btn_text(self.btn_regen_one, "生成中...")
        self._set_status(f"正在重新生成第 {slide['index']} 页讲解稿...")
        self.avatar.set_state("thinking")

        def worker():
            try:
                script = generate_script(
                    slide.get("raw_text", ""), slide["index"], total)
                for s in self.scripts:
                    if s["index"] == slide["index"]:
                        s["script"] = script
                        break
                self._dirty = True

                def refresh():
                    # Only refresh the editor if this slide is still selected
                    if (self.slides
                            and self.slides[self.current_slide_idx]["index"]
                            == slide["index"]):
                        self.script_editor.delete("1.0", tk.END)
                        self.script_editor.insert("1.0", script)
                        self._update_char_count()
                    self.avatar.set_state("idle")
                    self._set_status(
                        f"第 {slide['index']} 页讲解稿已重新生成")

                self.root.after(0, refresh)
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror(
                    "错误", f"生成失败:\n{_sanitize_error(e)}"))
                self.root.after(0, lambda: self.avatar.set_state("idle"))
                self._set_status("生成失败")
            finally:
                self.is_generating = False
                self.root.after(0, lambda: self._set_btn_text(
                    self.btn_regen_one, "重新生成此页"))

        threading.Thread(target=worker, daemon=True).start()

    def _preview_script(self):
        """Audition (play/stop) the current slide's script with TTS."""
        if self._preview_playing:
            if self._preview_tts is not None:
                self._preview_tts.stop()
            self._preview_playing = False
            self._set_btn_text(self.btn_preview_script, "试听")
            self._set_status("试听已停止")
            self.avatar.set_state("idle")
            return

        if not self.slides:
            return
        self._save_current_script_silent()

        slide_idx = self.slides[self.current_slide_idx]["index"]
        script = ""
        for s in self.scripts:
            if s["index"] == slide_idx:
                script = s["script"]
                break
        if not script.strip():
            self._set_status("当前页讲解稿为空，无法试听")
            return

        if self._preview_tts is None:
            self._preview_tts = TTSEngine()
        self._preview_playing = True
        self._preview_boundaries = []
        self._preview_gap_points = []   # sentence pauses -> nod
        self._preview_next_gap_i = 0
        self._preview_last_gesture_ms = -1e9
        self._set_btn_text(self.btn_preview_script, "停止试听")
        self._set_status("正在合成试听音频...")
        self.avatar.set_state("thinking")

        def on_done():
            def reset():
                self._preview_playing = False
                self._set_btn_text(self.btn_preview_script, "试听")
                self.avatar.stop_audio_sync()
                self.avatar.set_state("idle")
            self.root.after(0, reset)

        def on_progress(pos_ms):
            """Real-audio lip-sync + pause-driven nods for the avatar."""
            if not self._preview_playing:
                return
            try:
                starts = [b["start_ms"] for b in self._preview_boundaries]
                level = self._preview_tts._level_at(
                    self._preview_boundaries, starts, pos_ms)
                self._maybe_preview_nod(pos_ms)
                self.root.after(0, self.avatar.set_audio_level, level)
            except Exception:
                pass

        def on_ready(result):
            if result:
                audio_path, boundaries = result
                self._preview_boundaries = boundaries or []
                self._preview_gap_points = (
                    PresentationWindow._compute_gap_points(
                        self._preview_boundaries))
                self._preview_next_gap_i = 0
                self._preview_last_gesture_ms = -1e9
                def start_playing():
                    self._set_status("试听播放中...")
                    self.avatar.start_audio_sync()
                    if not self.avatar.play_gesture(
                            "wave", return_state="speaking"):
                        self.avatar.set_state("speaking")
                self.root.after(0, start_playing)
                self._preview_tts.play_audio(
                    audio_path, on_complete=on_done,
                    progress_callback=on_progress)
            else:
                self.root.after(0, lambda: self._set_status("试听合成失败"))
                on_done()

        self._preview_tts.synthesize_with_boundaries_async(script, on_ready)

    def _maybe_preview_nod(self, pos_ms):
        """Nod when the audition crosses a sentence pause (UI thread)."""
        while (self._preview_next_gap_i < len(self._preview_gap_points)
               and pos_ms >= self._preview_gap_points[self._preview_next_gap_i]):
            point = self._preview_gap_points[self._preview_next_gap_i]
            self._preview_next_gap_i += 1
            if point - self._preview_last_gesture_ms >= 2500:
                self._preview_last_gesture_ms = point
                self.root.after(0, self.avatar.play_gesture,
                                "nod", "speaking")
                break

    def _format_slide_content(self, slide):
        """Format slide content for clean display in the content preview box."""
        title = slide.get("title", "")
        content = slide.get("content", [])
        notes = slide.get("notes", "")
        image_count = slide.get("image_count", 0)
        has_chart = slide.get("has_chart", False)
        has_table = slide.get("has_table", False)

        lines = []
        if title:
            lines.append(title)
            lines.append("")
        if content:
            for item in content:
                lines.append(f"  {item}")
        if has_table:
            lines.append("  [包含表格]")
        if has_chart:
            lines.append("  [包含图表]")
        if image_count > 0:
            lines.append(f"  [包含 {image_count} 张图片]")
        if notes:
            lines.append("")
            lines.append(f"备注: {notes}")
        if not lines:
            return "无内容"
        return "\n".join(lines)

    def _update_char_count(self):
        """Refresh the character count label for the script editor."""
        try:
            text = self.script_editor.get("1.0", tk.END).strip()
            self.char_count_label.configure(text=f"{len(text)} 字")
        except Exception:
            pass

    def _set_btn_text(self, btn, text):
        """Set button text regardless of CTK/tk."""
        try:
            btn.configure(text=text)
        except Exception:
            pass

    def _on_close(self):
        """Window close: prompt to save unsaved scripts."""
        if self._preview_tts is not None:
            self._preview_tts.stop()

        has_scripts = any(s["script"].strip() for s in self.scripts)
        if has_scripts and self._dirty:
            answer = messagebox.askyesnocancel("退出",
                "讲解稿尚未保存到项目文件，是否保存后退出？")
            if answer is None:  # cancel
                return
            if answer:  # yes -> save then exit
                self._save_project()
                # user may have cancelled the save dialog
                if self._dirty:
                    return
        self.root.destroy()

    def _start_presentation(self):
        """Start presentation mode."""
        self._save_current_script_silent()

        # Check if any scripts are empty
        empty_count = sum(1 for s in self.scripts if not s["script"].strip())
        if empty_count == len(self.scripts):
            result = messagebox.askyesno("提示",
                "所有讲解稿为空，是否先自动生成？\n\n点击'是'生成讲解稿，点击'否'直接开始演讲（无语音）")
            if result:
                self._generate_scripts()
                return

        try:
            # Create presentation window while the parent is still visible so
            # CTkToplevel initialises normally, then hide the main window so
            # the fullscreen presentation is the only visible surface
            # (the presentation window restores it on close).
            self.presentation_window = PresentationWindow(
                parent=self.root,
                slides_data=self.slides,
                scripts=self.scripts,
                ppt_path=self.ppt_path
            )
            self.root.withdraw()
        except Exception:
            self.root.deiconify()
            raise

    def _open_settings(self):
        """Open settings dialog."""
        SettingsDialog(self.root)

    def _set_status(self, text):
        """Update status bar."""
        self.status_bar.configure(text=text)

    def run(self):
        """Run the application."""
        self.root.mainloop()


def main():
    """Entry point."""
    app = App()
    app.run()


if __name__ == "__main__":
    main()
