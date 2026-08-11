"""
Digital Human Avatar - Cartoon Q-version avatar widget.

Two rendering modes:
1. Vector mode (default, layered): the character is drawn procedurally
   with independent parts - body, arms, head, antenna, eyes (blink +
   gaze), brows, mouth (visemes) - so every part animates separately,
   like a video-stream puppet rig.
2. Photo mode: loads a transparent PNG base image (assets/avatar_q.png)
   and overlays state animations via whole-image swaps (mouth frames,
   squash blink). Falls back to a legacy canvas-drawn face if the PNG
   asset is missing.
"""
import math
import os
import random
import sys
import threading
import time

from PIL import Image, ImageTk

# Try to use customtkinter, fall back to tkinter
try:
    import customtkinter as ctk
    CTK_AVAILABLE = True
except ImportError:
    import tkinter as ctk
    CTK_AVAILABLE = False

import tkinter as tk

from core.theme import COLOR_DIALOG_BG, COLOR_ACCENT, FONT_FAMILY
from core.avatar_renderer import VectorAvatarRenderer

# Default avatar asset (transparent PNG), looked up relative to project root.
# avatar_v2 (new chibi) preferred; avatar_q (legacy) as fallback.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_AVATAR_PATH = os.path.join(PROJECT_ROOT, "assets", "avatar_v2.png")
LEGACY_AVATAR_PATH = os.path.join(PROJECT_ROOT, "assets", "avatar_q.png")

# Speaking mouth frames (same character, mouth opening levels).
# avatar_v2 frames preferred when the v2 avatar is loaded; legacy frames
# (from the old avatar) used as fallback.
DEFAULT_MOUTH_PATTERN = "avatar_mouth_{}.png"
MOUTH_V2_PATTERN = "avatar_v2_mouth_{}.png"
MOUTH_FRAME_NAMES = ("0_closed", "1_small", "2_medium", "3_open")

# Gesture frames (one-shot body actions). "nod" has no dedicated asset
# and is rendered from the base image with a vertical bob.
GESTURE_FILES = {
    "wave": os.path.join(PROJECT_ROOT, "assets", "avatar_wave.png"),
    "nod": None,
}


class AvatarWidget(tk.Canvas):
    """
    A canvas-based animated avatar widget backed by a Q-version PNG image.

    States:
        - idle    : PNG with breathing scale animation
        - speaking: PNG with animated mouth frames (lip-sync) + waveform rings
        - thinking: PNG + rotating dots
        - gesture : one-shot body action (wave/nod), then returns to idle

    New APIs:
        - set_speaking_level(level): 0.0~1.0 -> picks mouth frame
        - play_gesture(name):         play a one-shot body action
    """

    def __init__(self, parent, size=200, bg_color=COLOR_DIALOG_BG, accent=COLOR_ACCENT,
                 image_path=None, render_mode=None, **kwargs):
        super().__init__(parent, width=size, height=size, bg=bg_color, highlightthickness=0, **kwargs)
        self.size = size
        self.center = size // 2
        self.bg_color = bg_color
        self.accent = accent
        self.state = "idle"

        # Rendering mode: "vector" = layered procedural rig (default),
        # "photo" = PNG whole-image swaps
        if render_mode is None:
            try:
                from config import load_config
                render_mode = ("vector" if load_config().get(
                    "avatar_vector_mode", True) else "photo")
            except Exception:
                render_mode = "vector"
        self.render_mode = "vector" if render_mode == "vector" else "photo"
        self._animation_id = None
        self._frame = 0
        self._speaking_bars = []
        self._image = None
        self._image_photo = None
        self._image_id = None
        self._breath_frames = []   # pre-rendered PhotoImage frames for breathing
        self._mouth_photos = []    # 4 lip-sync frames (PhotoImage)
        self._gesture_photos = {}  # {name: PhotoImage}
        self._gesture = None       # currently playing gesture name
        self._gesture_frames = 0   # gesture animation counter
        self._gesture_return_state = "idle"  # state after a gesture ends
        self._gesture_duration = 30          # gesture length in frames

        # Blink (subtle body squash) scheduling
        self._blink_photo = None
        self._blink_countdown = random.randint(30, 100)
        self._blink_frames_left = 0
        self._blink_job = None

        # Real-audio lip-sync drive (video-stream style): when audio_sync
        # is on, the mouth follows the actual playback position instead
        # of the pseudo speech envelope.
        self._audio_sync = False
        self._sync_level = 0.0
        self._sync_last_update = 0.0

        # Vector-mode part animation state
        self._vector_renderer = VectorAvatarRenderer() if self.render_mode == "vector" else None
        self._vec_photo = None
        self._vec_blink_countdown = random.randint(75, 240)  # frames
        self._vec_blink_t = -1                               # -1 = not blinking
        self._vec_gaze_x = 0.0
        self._vec_gaze_y = 0.0
        self._vec_gaze_tx = 0.0
        self._vec_gaze_ty = 0.0
        self._vec_gaze_countdown = random.randint(120, 300)

        if self.render_mode == "vector":
            # Layered rig: draw the first frame, all states animate
            self._image = None
            self._image_id = self.create_image(
                self.center, self.center, anchor="center")
            self._animate_vector_loop()
            return

        # Load PNG base image (may be None on failure -> legacy drawing)
        self._load_base_image(image_path)
        self._load_mouth_frames()
        self._load_gestures()
        self._build_blink_photo()

        # Draw initial avatar
        if self._image is None:
            self._draw_idle()
        else:
            self._blink_scheduler()

    # ============================================
    # Image loading
    # ============================================

    def _load_base_image(self, image_path=None):
        """Load the Q-version PNG and pre-render breathing frames."""
        path = image_path or DEFAULT_AVATAR_PATH
        if not path or not os.path.exists(path):
            # Fall back to legacy avatar if the new one is missing
            path = LEGACY_AVATAR_PATH
        if not path or not os.path.exists(path):
            return
        self._loaded_image_path = path
        try:
            img = Image.open(path).convert("RGBA")

            # Fit into canvas with padding
            pad = max(4, int(self.size * 0.04))
            fit = self.size - pad * 2
            img = self._fit_image(img, fit, fit)

            # Static base image (no breathing frames — idle is still,
            # avoiding the "heartbeat" jump on state switches)
            self._image = img
            self._image_photo = ImageTk.PhotoImage(img)
            self._breath_frames = [self._image_photo]  # keep API stable

            self._image_id = self.create_image(
                self.center, self.center, image=self._image_photo, anchor="center")
        except Exception:
            self._image = None
            self._image_photo = None
            self._breath_frames = []

    def _load_mouth_frames(self):
        """Load the 4 lip-sync mouth frames (same character, mouth varies)."""
        if self._image is None:
            return
        self._mouth_photos = []

        # Prefer v2 mouth frames when the v2 avatar is in use
        used_patterns = (
            MOUTH_V2_PATTERN if self._image_path_uses_v2() else DEFAULT_MOUTH_PATTERN,
        )
        if self._image_path_uses_v2():
            patterns = (MOUTH_V2_PATTERN, DEFAULT_MOUTH_PATTERN)
        else:
            patterns = (DEFAULT_MOUTH_PATTERN,)

        for pattern in patterns:
            for name in MOUTH_FRAME_NAMES:
                path = os.path.join(PROJECT_ROOT, "assets", pattern.format(name))
                if not os.path.exists(path):
                    continue
                try:
                    img = Image.open(path).convert("RGBA")
                    pad = max(4, int(self.size * 0.04))
                    fit = self.size - pad * 2
                    img = self._fit_image(img, fit, fit)
                    self._mouth_photos.append(ImageTk.PhotoImage(img))
                except Exception:
                    continue
            if len(self._mouth_photos) >= 4:
                break

        # If no mouth frames loaded, fall back to base image cycling
        if not self._mouth_photos and self._image_photo is not None:
            self._mouth_photos = [self._image_photo] * 4

    def _image_path_uses_v2(self):
        """Whether the currently loaded base image is avatar_v2."""
        return os.path.basename(getattr(self, "_loaded_image_path", "")) == os.path.basename(DEFAULT_AVATAR_PATH)

    def _load_gestures(self):
        """Load one-shot gesture frames (wave etc.)."""
        if self._image is None:
            return
        self._gesture_photos = {}
        for name, path in GESTURE_FILES.items():
            if not path or not os.path.exists(path):
                continue
            try:
                img = Image.open(path).convert("RGBA")
                pad = max(4, int(self.size * 0.04))
                fit = self.size - pad * 2
                img = self._fit_image(img, fit, fit)
                self._gesture_photos[name] = ImageTk.PhotoImage(img)
            except Exception:
                continue

    def _mouth_frame_index(self):
        """Pick the mouth frame index from the current speaking level."""
        level = getattr(self, "_speaking_level", 0.5)
        if len(self._mouth_photos) <= 1:
            return 0
        idx = int(round(level * (len(self._mouth_photos) - 1)))
        return max(0, min(len(self._mouth_photos) - 1, idx))

    def _build_blink_photo(self):
        """Pre-render a visibly squashed base image used for the blink."""
        if self._image is None:
            return
        try:
            w, h = self._image.size
            squashed = self._image.resize(
                (w, max(1, int(h * 0.94))), Image.LANCZOS)
            self._blink_photo = ImageTk.PhotoImage(squashed)
        except Exception:
            self._blink_photo = None

    def _blink_scheduler(self):
        """Lightweight loop that triggers a blink every ~3-10s.

        In static states (idle) it swaps the image itself; in animated
        states (speaking/thinking) the frame renderer consumes
        ``_blink_frames_left`` instead.
        """
        try:
            alive = self.winfo_exists()
        except tk.TclError:
            alive = False
        if not alive:
            return

        if self._image is not None and self._blink_frames_left <= 0:
            self._blink_countdown -= 1
            if self._blink_countdown <= 0:
                self._blink_countdown = random.randint(30, 100)
                self._blink_frames_left = 4
                if self.state == "idle":
                    self._set_image(self._blink_photo or self._image_photo)
                    self.after(160, self._restore_idle_image)

        self._blink_job = self.after(100, self._blink_scheduler)

    def _restore_idle_image(self):
        """Restore the base image after an idle blink."""
        try:
            if not self.winfo_exists() or self.state != "idle":
                return
        except tk.TclError:
            return
        if self._image_photo is not None:
            self._set_image(self._image_photo)

    def _speech_envelope(self):
        """Pseudo speech amplitude (0..1) that mimics natural mouth motion.

        Layered incommensurate oscillators + phrase/word gaps, so mouth
        frames vary organically instead of a mechanical sine beat.
        """
        f = self._frame
        # Brief pause between "phrases" (~every 4.6s at 30fps)
        if (f % 140) < 14:
            return 0.0
        a = (math.sin(f * 0.55) + 1) / 2
        b = (math.sin(f * 0.21 + 1.3) + 1) / 2
        c = (math.sin(f * 0.09 + 0.6) + 1) / 2
        level = 0.5 * a + 0.3 * b + 0.2 * c
        # Occasional short gaps between words
        if (f * 7) % 97 < 7:
            level *= 0.2
        return max(0.0, min(1.0, level))

    @staticmethod
    def _fit_image(img, max_w, max_h):
        """Scale image to fit within max_w x max_h preserving aspect ratio."""
        w, h = img.size
        ratio = min(max_w / w, max_h / h)
        if ratio >= 1.0:
            return img
        new_w = max(1, int(w * ratio))
        new_h = max(1, int(h * ratio))
        return img.resize((new_w, new_h), Image.LANCZOS)

    # ============================================
    # Legacy canvas face (fallback when PNG missing)
    # ============================================

    def _draw_idle(self):
        """Draw idle state - a calm circle with breathing effect."""
        self.delete("all")

        for i in range(3):
            r = self.center - 10 - i * 15
            alpha = 30 - i * 8
            color = self._hex_with_alpha(self.accent, alpha)
            self._draw_circle(self.center, self.center, r, outline=color, width=2)

        inner_r = self.center - 35
        self._draw_circle(self.center, self.center, inner_r,
                          fill=self._hex_with_alpha(self.accent, 30),
                          outline=self.accent, width=2)

        eye_offset = 20
        eye_y = self.center - 15
        self._draw_circle(self.center - eye_offset, eye_y, 4, fill=self.accent)
        self._draw_circle(self.center + eye_offset, eye_y, 4, fill=self.accent)

        smile_r = 25
        self.create_arc(
            self.center - smile_r, self.center + 5,
            self.center + smile_r, self.center + 55,
            start=200, extent=140,
            style="arc", outline=self.accent, width=2
        )
        self.create_text(self.center, self.size - 15,
                         text="数字人", fill=self.accent,
                         font=(FONT_FAMILY, 10))

        self._animate_idle()

    def _draw_speaking(self):
        """Draw speaking state - animated waveform bars (legacy fallback)."""
        self.delete("all")

        pulse = (math.sin(self._frame * 0.15) + 1) / 2
        ring_r = self.center - 10 + pulse * 8
        ring_alpha = int(80 + pulse * 60)
        self._draw_circle(self.center, self.center, ring_r,
                          outline=self._hex_with_alpha(self.accent, ring_alpha),
                          width=2)

        num_bars = 12
        inner_r = self.center - 40
        bar_max_h = 25
        for i in range(num_bars):
            angle = (i / num_bars) * 2 * math.pi + self._frame * 0.05
            wave = (math.sin(self._frame * 0.2 + i * 0.5) + 1) / 2
            bar_h = 8 + wave * bar_max_h
            x1 = self.center + math.cos(angle) * inner_r
            y1 = self.center + math.sin(angle) * inner_r
            x2 = self.center + math.cos(angle) * (inner_r + bar_h)
            y2 = self.center + math.sin(angle) * (inner_r + bar_h)
            alpha = int(100 + wave * 155)
            self.create_line(x1, y1, x2, y2,
                             fill=self._hex_with_alpha(self.accent, alpha),
                             width=3, capstyle="round")

        self._draw_circle(self.center, self.center, inner_r - 15,
                          fill=self._hex_with_alpha(self.accent, 40),
                          outline=self.accent, width=2)

        eye_offset = 20
        eye_y = self.center - 15
        self._draw_circle(self.center - eye_offset, eye_y, 4, fill=self.accent)
        self._draw_circle(self.center + eye_offset, eye_y, 4, fill=self.accent)

        mouth_w = 12 + pulse * 8
        mouth_h = 6 + pulse * 12
        self.create_oval(
            self.center - mouth_w, self.center + 15,
            self.center + mouth_w, self.center + 15 + mouth_h * 2,
            fill=self.accent, outline=""
        )
        self.create_text(self.center, self.size - 15,
                         text="正在演讲...", fill=self.accent,
                         font=(FONT_FAMILY, 10))

    def _draw_thinking(self):
        """Draw thinking state - rotating dots (legacy fallback)."""
        self.delete("all")

        self._draw_circle(self.center, self.center, self.center - 35,
                          outline=self._hex_with_alpha(self.accent, 50), width=2)

        for i in range(3):
            angle = self._frame * 0.08 + i * (2 * math.pi / 3)
            r = self.center - 55
            x = self.center + math.cos(angle) * r
            y = self.center + math.sin(angle) * r
            dot_r = 5
            alpha = 100 + i * 50
            self._draw_circle(int(x), int(y), dot_r,
                              fill=self._hex_with_alpha(self.accent, alpha))

        self._draw_circle(self.center, self.center, self.center - 75,
                          fill=self._hex_with_alpha(self.accent, 30),
                          outline=self.accent, width=2)
        self._draw_circle(self.center - 15, self.center - 10, 3, fill=self.accent)
        self._draw_circle(self.center + 15, self.center - 10, 3, fill=self.accent)

        self.create_text(self.center, self.size - 15,
                         text="生成讲解稿中...", fill=self.accent,
                         font=(FONT_FAMILY, 10))

    # ============================================
    # Image-based state rendering (smooth, no full redraw)
    # ============================================

    def _set_image(self, photo, x=None, y=None):
        """Update the persistent base-image canvas item (no delete/recreate)."""
        if self._image_id is None or not self.winfo_exists():
            self._image_id = self.create_image(
                x if x is not None else self.center,
                y if y is not None else self.center,
                image=photo, anchor="center")
        else:
            try:
                self.itemconfig(self._image_id, image=photo)
                self.coords(self._image_id,
                            x if x is not None else self.center,
                            y if y is not None else self.center)
            except tk.TclError:
                self._image_id = self.create_image(
                    x if x is not None else self.center,
                    y if y is not None else self.center,
                    image=photo, anchor="center")

    def _render_image_state(self):
        """Render base image + overlays with minimal canvas churn."""
        if not self._image_photo:
            return

        # Remove only overlay items (tag "fx"), keep the base image
        self.delete("fx")

        # Blink consumed by the frame loop (speaking/thinking)
        blinking = False
        if self._blink_frames_left > 0 and self._blink_photo is not None:
            self._blink_frames_left -= 1
            blinking = True

        if self.state == "idle":
            # Static — blink handled by _blink_scheduler
            self._set_image(self._image_photo)
        elif self.state == "speaking":
            pulse = (math.sin(self._frame * 0.2) + 1) / 2
            # Lip-sync mouth frame: real-audio level when audio-sync is
            # active, otherwise the pseudo-speech envelope
            if blinking:
                photo = self._blink_photo
            elif self._mouth_photos:
                if self._audio_sync and self._sync_is_fresh():
                    level = self._sync_level
                else:
                    env = self._speech_envelope()
                    external = getattr(self, "_speaking_level", 0.5)
                    level = max(0.0, min(1.0, env * 0.8 + external * 0.2))
                self._speaking_level = level
                idx = self._mouth_frame_index()
                photo = self._mouth_photos[idx]
            else:
                photo = self._image_photo
            # Body bob + gentle sway while talking
            sway_x = int(math.sin(self._frame * 0.07) * 3)
            bob_y = int(math.sin(self._frame * 0.16) * 5)
            self._set_image(photo, x=self.center + sway_x,
                            y=self.center + bob_y)
            self._draw_wave_rings(pulse)
        elif self.state == "thinking":
            self._set_image(self._blink_photo if blinking else self._image_photo)
            self._draw_thinking_dots()
        elif self.state == "gesture":
            self._render_gesture()

    def _render_gesture(self):
        """Render a one-shot gesture with a swing/bob animation."""
        gesture_name = self._gesture or "wave"
        photo = self._gesture_photos.get(gesture_name)
        if photo is None:
            photo = self._image_photo

        if gesture_name == "nod":
            # Vertical bob (nodding) — rendered from the base image
            dy = abs(math.sin(self._frame * 0.35)) * 10
            self._set_image(photo, x=self.center, y=int(self.center + dy))
        else:
            # Gentle side-to-side swing while gesturing
            swing = math.sin(self._frame * 0.18) * 7
            self._set_image(photo, x=int(self.center + swing), y=self.center)

        # Status hint
        hint = {"wave": "大家好！", "nod": "好的！"}.get(gesture_name, "")
        if hint:
            self.create_text(self.center, self.size - 15,
                             text=hint, fill=self.accent,
                             font=(FONT_FAMILY, 10), tags=("fx",))

    def _draw_wave_rings(self, pulse):
        """Waveform rings around the avatar image (tagged 'fx')."""
        num_rings = 3
        for i in range(num_rings):
            phase = (self._frame * 0.07 + i / num_rings) % 1.0
            r = int(self.size * 0.38 + phase * self.size * 0.14)
            alpha = int(120 * (1 - phase))
            ring_alpha = max(10, min(120, alpha))
            self._draw_circle(self.center, self.center, r,
                              outline=self._hex_with_alpha(self.accent, ring_alpha),
                              width=2, tags=("fx",))

    def _draw_thinking_dots(self):
        """3 rotating dots around the avatar image (tagged 'fx')."""
        for i in range(3):
            angle = self._frame * 0.1 + i * (2 * math.pi / 3)
            r = self.center - int(self.size * 0.42)
            x = self.center + math.cos(angle) * r
            y = self.center + math.sin(angle) * r
            alpha = 100 + i * 50
            self._draw_circle(int(x), int(y), 5,
                              fill=self._hex_with_alpha(self.accent, alpha),
                              tags=("fx",))

    # ============================================
    # Animation loops (33ms ~30fps, smooth)
    # ============================================

    FRAME_MS = 33

    # ============================================
    # Vector (layered rig) animation loop
    # ============================================

    def _animate_vector_loop(self):
        """Single loop driving every part of the layered rig (all states)."""
        if self.render_mode != "vector":
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return

        self._frame += 1
        self._vec_update_blink()
        self._vec_update_gaze()
        params = self._vec_params()

        try:
            frame = self._vector_renderer.draw(self.size, params)
            self._vec_photo = ImageTk.PhotoImage(frame)
            if self._image_id is None:
                self._image_id = self.create_image(
                    self.center, self.center, image=self._vec_photo,
                    anchor="center")
            else:
                self.itemconfig(self._image_id, image=self._vec_photo)
        except tk.TclError:
            return

        # Gesture ends after its duration, back to the return state
        if self.state == "gesture" and self._frame >= self._gesture_duration:
            self.state = self._gesture_return_state
            self._frame = 0

        self._animation_id = self.after(self.FRAME_MS, self._animate_vector_loop)

    def _vec_update_blink(self):
        """Blink = real eyelid close/open over ~8 frames."""
        if self._vec_blink_t >= 0:
            self._vec_blink_t += 1
            if self._vec_blink_t > 8:
                self._vec_blink_t = -1
                self._vec_blink_countdown = random.randint(75, 240)
            return
        self._vec_blink_countdown -= 1
        if self._vec_blink_countdown <= 0:
            self._vec_blink_t = 0

    def _vec_blink_level(self):
        """Eyelid closure 0..1 for the current blink phase."""
        t = self._vec_blink_t
        if t < 0:
            return 0.0
        # 0..3 closing, 4 hold, 5..8 opening
        if t <= 3:
            return t / 3.0
        if t == 4:
            return 1.0
        return max(0.0, 1.0 - (t - 4) / 4.0)

    def _vec_update_gaze(self):
        """Pupils drift to random targets every few seconds."""
        self._vec_gaze_countdown -= 1
        if self._vec_gaze_countdown <= 0:
            self._vec_gaze_countdown = random.randint(120, 300)
            self._vec_gaze_tx = random.uniform(-4.0, 4.0)
            self._vec_gaze_ty = random.uniform(-2.5, 2.5)
        # Ease toward the target
        self._vec_gaze_x += (self._vec_gaze_tx - self._vec_gaze_x) * 0.12
        self._vec_gaze_y += (self._vec_gaze_ty - self._vec_gaze_y) * 0.12

    def _vec_mouth_level(self):
        """Mouth opening: real audio level when synced, else envelope.

        Applies exponential smoothing so the mouth eases toward the target
        instead of jumping — more natural lip-sync.
        """
        if self._audio_sync and self._sync_is_fresh():
            target = self._sync_level
        else:
            target = self._speech_envelope()
        # Smooth toward target (factor 0.25 ≈ 4-frame settling time)
        if not hasattr(self, "_vec_mouth_smooth"):
            self._vec_mouth_smooth = 0.0
        self._vec_mouth_smooth += (target - self._vec_mouth_smooth) * 0.25
        return max(0.0, min(1.0, self._vec_mouth_smooth))

    def _vec_params(self):
        """Compute per-part animation parameters for the current state."""
        f = self._frame
        p = {
            "tilt": 0.0, "bob": 0.0, "sway": 0.0,
            "blink": self._vec_blink_level(),
            "gaze_x": self._vec_gaze_x, "gaze_y": self._vec_gaze_y,
            "brow": 0.0, "mouth": 0.0, "wave": None,
            "hand_wave": 0.0, "pump": 0.0,
            "swing": f * 4.0,
        }

        if self.state == "idle":
            # Calm breathing: subtle bob, relaxed smile with micro variation
            p["bob"] = math.sin(f * 0.09) * 1.5
            p["mouth"] = 0.02 + math.sin(f * 0.04) * 0.02  # barely visible
        elif self.state == "speaking":
            mouth = self._vec_mouth_level()
            p["mouth"] = mouth
            p["bob"] = math.sin(f * 0.16) * 2.5
            p["sway"] = math.sin(f * 0.07) * 2.0
            p["tilt"] = math.sin(f * 0.05) * 3.0 + math.sin(f * 0.13) * 1.2
            # Brows lift on "loud" syllables
            p["brow"] = 1.0 if mouth > 0.75 else 0.0
            # Thumbs-up pops briefly on emphasized syllables
            p["pump"] = 0.8 if mouth > 0.82 else 0.0
        elif self.state == "thinking":
            # Look up-left, pursed mouth, raised brows
            p["gaze_y"] = self._vec_gaze_y - 3.0
            p["brow"] = 0.6
            p["mouth"] = 0.15 + (math.sin(f * 0.1) + 1) * 0.03
            p["tilt"] = 4.0
        elif self.state == "gesture":
            name = self._gesture or "wave"
            progress = min(1.0, f / max(1, self._gesture_duration))
            if name == "nod":
                # Two quick nods; the thumbs-up fist pumps in sync
                nod_t = abs(math.sin(f * 0.35))
                p["bob"] = nod_t * 7
                p["pump"] = nod_t
                p["mouth"] = 0.0
            else:
                # Wave: arm swings at the shoulder while the open hand
                # fans side to side around the wrist (drawn in front)
                lift = math.sin(min(1.0, progress * 2.5) * math.pi / 2)
                p["wave"] = -10 * lift + math.sin(f * 0.45) * 10 * lift
                p["hand_wave"] = math.sin(f * 0.7) * 24 * lift
                p["mouth"] = 0.05
                p["tilt"] = math.sin(f * 0.3) * 2.0

        return p

    def _animate_idle(self):
        """Idle is static — draw once, no animation loop (no heartbeat)."""
        if self.state != "idle":
            return
        if self._image is not None:
            self._render_image_state()
        else:
            self._draw_idle_legacy_frame()

    def _draw_idle_legacy_frame(self):
        """Legacy idle face (no PNG)."""
        self.delete("all")
        for i in range(3):
            r = self.center - 10 - i * 15
            alpha = 30 - i * 8
            self._draw_circle(self.center, self.center, r,
                              outline=self._hex_with_alpha(self.accent, alpha), width=2)
        inner_r = self.center - 35
        self._draw_circle(self.center, self.center, inner_r,
                          fill=self._hex_with_alpha(self.accent, 30),
                          outline=self.accent, width=2)
        eye_offset = 20
        eye_y = self.center - 15
        self._draw_circle(self.center - eye_offset, eye_y, 4, fill=self.accent)
        self._draw_circle(self.center + eye_offset, eye_y, 4, fill=self.accent)
        smile_r = 25
        self.create_arc(
            self.center - smile_r, self.center + 5,
            self.center + smile_r, self.center + 55,
            start=200, extent=140,
            style="arc", outline=self.accent, width=2
        )
        self.create_text(self.center, self.size - 15,
                         text="数字人", fill=self.accent,
                         font=(FONT_FAMILY, 10))

    def _animate_speaking(self):
        """Speaking animation (smooth, base image persists)."""
        if self.state != "speaking":
            return
        self._frame += 1
        if self._image is not None:
            self._render_image_state()
        else:
            self._draw_speaking()
        self._animation_id = self.after(self.FRAME_MS, self._animate_speaking)

    def _animate_thinking(self):
        """Thinking animation."""
        if self.state != "thinking":
            return
        self._frame += 1
        if self._image is not None:
            self._render_image_state()
        else:
            self._draw_thinking()
        self._animation_id = self.after(self.FRAME_MS, self._animate_thinking)

    def _animate_gesture(self):
        """One-shot gesture animation, then back to the return state."""
        if self.state != "gesture":
            return
        self._frame += 1
        if self._image is not None:
            self._render_gesture()
        else:
            self._draw_idle_legacy_frame()
        # Gesture lasts ~1-1.2s, then back to return state
        if self._frame >= self._gesture_duration:
            self.set_state(self._gesture_return_state)
            return
        self._animation_id = self.after(self.FRAME_MS, self._animate_gesture)

    def set_state(self, state):
        """Change avatar state: 'idle', 'speaking', 'thinking'."""
        if self._animation_id:
            self.after_cancel(self._animation_id)
            self._animation_id = None

        self.state = state
        self._frame = 0

        if self.render_mode == "vector":
            # One loop drives every part in every state
            self._animate_vector_loop()
            return

        if state == "idle":
            # Static draw, no loop — avoids the heartbeat jump
            self._animate_idle()
        elif state == "speaking":
            self._animate_speaking()
        elif state == "thinking":
            self._animate_thinking()
        elif state == "gesture":
            self._animate_gesture()

    def set_speaking_level(self, level):
        """Set speaking intensity (0.0~1.0) to drive mouth frame selection."""
        try:
            self._speaking_level = max(0.0, min(1.0, float(level)))
        except (TypeError, ValueError):
            self._speaking_level = 0.5

    def set_audio_level(self, level):
        """Feed the real-time playback level (0.0~1.0) while audio-sync is on.

        Call this from the playback progress callback; the mouth frame
        follows the actual audio instead of the simulated envelope.
        """
        try:
            self._sync_level = max(0.0, min(1.0, float(level)))
        except (TypeError, ValueError):
            return
        self._sync_last_update = time.time()

    def start_audio_sync(self):
        """Enable real-audio lip-sync (mouth driven by set_audio_level)."""
        self._audio_sync = True
        self._sync_level = 0.0
        self._sync_last_update = time.time()

    def stop_audio_sync(self):
        """Disable real-audio lip-sync; speaking falls back to the envelope."""
        self._audio_sync = False
        self._sync_level = 0.0

    def _sync_is_fresh(self):
        """Audio-sync data is fresh if updated within the last 0.5s."""
        return (time.time() - self._sync_last_update) < 0.5

    def play_gesture(self, name, return_state=None):
        """Play a one-shot body action ('wave', 'nod'), then return to
        ``return_state`` ('idle' or 'speaking'; defaults to 'idle')."""
        if self.render_mode != "vector" and self._image is None:
            return False  # legacy/photo mode without assets
        if name not in GESTURE_FILES and name not in self._gesture_photos:
            return False
        if self._animation_id:
            self.after_cancel(self._animation_id)
            self._animation_id = None
        self._gesture = name
        self._gesture_return_state = (
            return_state if return_state in ("idle", "speaking") else "idle")
        self._gesture_duration = 40 if name == "nod" else 36
        self.state = "gesture"
        self._frame = 0
        if self.render_mode == "vector":
            self._animate_vector_loop()
        else:
            self._animate_gesture()
        return True

    # ============================================
    # Helpers
    # ============================================

    def _draw_circle(self, x, y, r, **kwargs):
        """Draw a circle on canvas."""
        return self.create_oval(x - r, y - r, x + r, y + r, **kwargs)

    @staticmethod
    def _hex_with_alpha(hex_color, alpha):
        """Convert hex color + alpha to tkinter color string."""
        hex_color = hex_color.lstrip("#")
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        ratio = alpha / 255
        r2 = int(r * ratio + int("1a1a2e"[:2], 16) * (1 - ratio))
        g2 = int(g * ratio + int("1a1a2e"[2:4], 16) * (1 - ratio))
        b2 = int(b * ratio + int("1a1a2e"[4:6], 16) * (1 - ratio))
        return f"#{r2:02x}{g2:02x}{b2:02x}"
