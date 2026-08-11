"""
Settings Dialog - API key and TTS configuration.

Extracted from main.py so the main application file stays focused on the
main window logic. All widget creation goes through core.ui_widgets so
CustomTkinter and tkinter share one UI definition.
"""
import os
import sys

import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import load_config, save_config, TTS_VOICES
from core.tts_engine import TTSEngine
from core.theme import (
    COLOR_DIALOG_BG, COLOR_ACCENT, COLOR_SUCCESS, COLOR_DANGER, FONT_FAMILY,
)
from core.ui_widgets import (
    make_toplevel, make_label, make_entry, make_frame, make_optionmenu,
    make_button, make_slider, make_checkbox,
)


class SettingsDialog:
    """Settings dialog for API key and TTS configuration."""

    VOICE_PREVIEW_TEXT = "你好，我是数字人讲解员，很高兴为你服务。"

    def __init__(self, parent):
        self.config = load_config()
        self._preview_engine = None
        self._build_dialog(parent)

    def _build_dialog(self, parent):
        self.dialog = make_toplevel(parent, "设置", 500, 680,
                                    bg=COLOR_DIALOG_BG)
        self.dialog.grab_set()
        self.dialog.focus_force()
        self._build_ui()

    def _build_ui(self):
        """Build the dialog UI (one definition for CTK and tk)."""
        make_label(self.dialog, "设置",
                   font=(FONT_FAMILY, 18, "bold"),
                   fg=COLOR_ACCENT, bg=COLOR_DIALOG_BG).pack(pady=20)

        # API Key
        make_label(self.dialog, "OpenAI API Key:",
                   font=(FONT_FAMILY, 12), bg=COLOR_DIALOG_BG).pack(
            anchor="w", padx=30, pady=(10, 2))
        self.api_key_entry = make_entry(self.dialog, show="*",
                                        placeholder="sk-...", width=440)
        self.api_key_entry.insert(0, self.config.get("openai_api_key", ""))
        self.api_key_entry.pack(padx=30)

        # Base URL
        make_label(self.dialog, "API Base URL:",
                   font=(FONT_FAMILY, 12), bg=COLOR_DIALOG_BG).pack(
            anchor="w", padx=30, pady=(10, 2))
        self.base_url_entry = make_entry(
            self.dialog, placeholder="https://api.openai.com/v1", width=440)
        self.base_url_entry.insert(0, self.config.get("openai_base_url", ""))
        self.base_url_entry.pack(padx=30)

        # Model
        make_label(self.dialog, "模型:",
                   font=(FONT_FAMILY, 12), bg=COLOR_DIALOG_BG).pack(
            anchor="w", padx=30, pady=(10, 2))
        self.model_entry = make_entry(self.dialog, width=440)
        self.model_entry.insert(0, self.config.get("openai_model", "gpt-4o-mini"))
        self.model_entry.pack(padx=30)

        # TTS Voice
        make_label(self.dialog, "语音角色:",
                   font=(FONT_FAMILY, 12), bg=COLOR_DIALOG_BG).pack(
            anchor="w", padx=30, pady=(10, 2))
        voice_names = list(TTS_VOICES.keys())
        current_voice = self.config.get("tts_voice", "zh-CN-XiaoxiaoNeural")
        current_idx = 0
        for i, v in enumerate(TTS_VOICES.values()):
            if v == current_voice:
                current_idx = i
                break
        voice_row = make_frame(self.dialog, bg=COLOR_DIALOG_BG)
        voice_row.pack(padx=30, fill=tk.X)
        self.voice_var = tk.StringVar(
            value=voice_names[current_idx] if voice_names else "")
        self.voice_menu = make_optionmenu(voice_row, voice_names,
                                          self.voice_var, width=330)
        self.voice_menu.pack(side=tk.LEFT)
        make_button(voice_row, "试听", self._preview_voice,
                    width=100).pack(side=tk.LEFT, padx=(10, 0))

        # Speech rate slider (-50% ~ +50%)
        self.rate_var = tk.IntVar(value=self._parse_percent(
            self.config.get("tts_rate", "+0%")))
        self.rate_label = make_label(self.dialog,
            text=f"语速: {self.rate_var.get():+d}%",
            font=(FONT_FAMILY, 12), bg=COLOR_DIALOG_BG)
        self.rate_label.pack(anchor="w", padx=30, pady=(12, 0))
        self.rate_slider = make_slider(self.dialog, -50, 50, self.rate_var,
            command=lambda v: self.rate_label.configure(
                text=f"语速: {int(float(v)):+d}%"),
            bg=COLOR_DIALOG_BG)
        self.rate_slider.pack(padx=30, fill=tk.X)

        # Volume slider (-50% ~ +50%)
        self.volume_var = tk.IntVar(value=self._parse_percent(
            self.config.get("tts_volume", "+0%")))
        self.volume_label = make_label(self.dialog,
            text=f"音量: {self.volume_var.get():+d}%",
            font=(FONT_FAMILY, 12), bg=COLOR_DIALOG_BG)
        self.volume_label.pack(anchor="w", padx=30, pady=(8, 0))
        self.volume_slider = make_slider(self.dialog, -50, 50, self.volume_var,
            command=lambda v: self.volume_label.configure(
                text=f"音量: {int(float(v)):+d}%"),
            bg=COLOR_DIALOG_BG)
        self.volume_slider.pack(padx=30, fill=tk.X)

        # Auto advance
        self.auto_var = tk.BooleanVar(value=self.config.get("auto_advance", True))
        make_checkbox(self.dialog, "讲解完自动翻页", self.auto_var,
                      bg=COLOR_DIALOG_BG).pack(padx=30, pady=(15, 5), anchor="w")

        # External PPT playback (optional)
        self.external_var = tk.BooleanVar(
            value=self.config.get("external_ppt_play", False))
        make_checkbox(self.dialog,
                      "演讲时同时打开外部 PPT 放映（LibreOffice/PowerPoint）",
                      self.external_var, bg=COLOR_DIALOG_BG).pack(
            padx=30, pady=(0, 5), anchor="w")

        # Avatar rendering mode
        self.avatar_vec_var = tk.BooleanVar(
            value=self.config.get("avatar_vector_mode", True))
        make_checkbox(self.dialog,
                      "数字人矢量分层动画（眼/嘴/手臂独立动画，更流畅；关闭则使用图片素材）",
                      self.avatar_vec_var, bg=COLOR_DIALOG_BG).pack(
            padx=30, pady=(0, 5), anchor="w")

        # Buttons
        btn_frame = make_frame(self.dialog, bg=COLOR_DIALOG_BG)
        btn_frame.pack(pady=20)
        make_button(btn_frame, "保存", self._save,
                    fg=COLOR_SUCCESS, width=100).pack(side=tk.LEFT, padx=10)
        make_button(btn_frame, "取消", self._cancel,
                    fg=COLOR_DANGER, width=100).pack(side=tk.LEFT, padx=10)

    @staticmethod
    def _parse_percent(pct_str):
        """Parse a TTS percent string like '+10%' / '-20%' into an int."""
        try:
            return int(str(pct_str).strip().rstrip("%").replace("+", ""))
        except (TypeError, ValueError):
            return 0

    def _preview_voice(self):
        """Synthesize & play a short sample with the selected voice."""
        voice_name = self.voice_var.get()
        voice = TTS_VOICES.get(voice_name, "zh-CN-XiaoxiaoNeural")
        rate = f"{int(self.rate_var.get()):+d}%"
        volume = f"{int(self.volume_var.get()):+d}%"

        if self._preview_engine is None:
            self._preview_engine = TTSEngine()
        self._preview_engine.stop()
        self._preview_engine.synthesize_async(
            self.VOICE_PREVIEW_TEXT,
            lambda path: self._preview_engine.play_audio(path),
            voice=voice, rate=rate, volume=volume)

    def _cancel(self):
        """Cancel: stop any preview audio and close."""
        if self._preview_engine is not None:
            self._preview_engine.stop()
        self.dialog.destroy()

    def _save(self):
        """Save settings."""
        if self._preview_engine is not None:
            self._preview_engine.stop()
        self.config["openai_api_key"] = self.api_key_entry.get().strip()
        self.config["openai_base_url"] = self.base_url_entry.get().strip()
        self.config["openai_model"] = self.model_entry.get().strip()
        voice_name = self.voice_var.get()
        if voice_name in TTS_VOICES:
            self.config["tts_voice"] = TTS_VOICES[voice_name]
        self.config["tts_rate"] = f"{int(self.rate_var.get()):+d}%"
        self.config["tts_volume"] = f"{int(self.volume_var.get()):+d}%"
        self.config["auto_advance"] = self.auto_var.get()
        self.config["external_ppt_play"] = self.external_var.get()
        self.config["avatar_vector_mode"] = self.avatar_vec_var.get()
        save_config(self.config)
        self.dialog.destroy()
