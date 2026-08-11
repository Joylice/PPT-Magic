"""
Vector Avatar Renderer - layered procedural avatar drawing.

Pure PIL rendering for the vector (layered) avatar mode: body, arms,
head, eyes, brows and mouth are drawn as independent parts so the
avatar widget can animate them like a puppet rig. No tkinter
dependency - callers pass an image size and a params dict and get an
RGBA image back.

Extracted from core/avatar.py so the widget stays focused on
widget/animation logic while all drawing lives here.
"""
import math

from PIL import Image, ImageDraw


class VectorAvatarRenderer:
    """Layered procedural avatar renderer (video-stream puppet style).

    Every frame is composed from independently animated parts:
    body, arms (wave/swing), head (tilt/bob), antenna, eyes (blink +
    gaze), brows, mouth (viseme shapes). No image assets required.

    Params dict keys:
        tilt   head tilt in degrees (-10..10)
        bob    vertical head/body offset in units
        sway   horizontal body offset in units
        blink  eye closure 0(open)..1(closed)
        gaze_x/gaze_y  pupil offset in units
        brow   brow raise 0..1
        mouth  mouth opening level 0..1
        wave   right-arm wave angle in degrees (None = resting pose)
        swing  idle arm swing phase in degrees
    """

    # Palette decomposed from the reference astronaut artwork
    WHITE = (255, 255, 255, 255)
    LINE = (203, 213, 226, 255)      # soft outline for white suit parts
    NAVY = (26, 58, 111, 255)        # #1A3A6F face/cape/gloves/boots
    NAVY_DARK = (13, 32, 64, 255)    # soles, nose, mouth interior, helmet outline
    ORANGE = (255, 140, 0, 255)      # #FF8C00 "10" + suit patches
    LIGHT_BLUE = (74, 144, 226, 255)  # #4A90E2 eyes + helmet icon + face ring
    TONGUE = (255, 107, 53, 255)     # #FF6B35
    BLACK = (0, 0, 0, 255)

    def draw(self, size, p):
        """Render one frame and return an RGBA PIL Image."""
        u = size / 200.0
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        cx = size / 2 + p.get("sway", 0.0) * u
        top = p.get("bob", 0.0) * u

        # Cape (behind everything, wavy bottom edge)
        pts = [(cx - 24 * u, 98 * u + top), (cx - 41 * u, 146 * u + top)]
        for i in range(9):
            x = cx + (-41 + i * 10.25) * u
            pts.append((x, 146 * u + top + math.sin(i * 1.15) * 3 * u))
        pts.append((cx + 41 * u, 146 * u + top))
        pts.append((cx + 24 * u, 98 * u + top))
        d.polygon(pts, fill=self.NAVY)

        # Legs: white pants + orange side strip + blue boot + dark sole
        for sgn in (-1, 1):
            x = cx + sgn * 12 * u
            d.rounded_rectangle([x - 8 * u, 144 * u + top, x + 8 * u, 174 * u + top],
                                radius=6 * u, fill=self.WHITE,
                                outline=self.NAVY_DARK, width=max(1, int(2 * u)))
            # Orange side strip on outer thigh
            strip_x0 = x + min(sgn * 4, sgn * 8) * u
            strip_x1 = x + max(sgn * 4, sgn * 8) * u
            d.rounded_rectangle(
                [strip_x0, 148 * u + top,
                 strip_x1, 168 * u + top],
                radius=2 * u, fill=self.ORANGE)
            d.rounded_rectangle([x - 9 * u, 169 * u + top, x + 9 * u, 186 * u + top],
                                radius=5 * u, fill=self.NAVY)
            d.rounded_rectangle([x - 10.5 * u, 183 * u + top,
                                 x + 10.5 * u, 189 * u + top],
                                radius=3 * u, fill=self.NAVY_DARK)

        # Torso: white suit + blue collar + orange shoulder patches + belt + "10"
        d.rounded_rectangle([cx - 28 * u, 86 * u + top, cx + 28 * u, 152 * u + top],
                            radius=20 * u, fill=self.WHITE,
                            outline=self.NAVY_DARK, width=max(1, int(2 * u)))
        # Blue collar ring at the neck
        d.ellipse([cx - 16 * u, 82 * u + top, cx + 16 * u, 94 * u + top],
                  outline=self.LIGHT_BLUE,
                  width=max(1, int(4 * u)))
        for sgn in (-1, 1):
            d.polygon([(cx + sgn * 6 * u, 88 * u + top),
                       (cx + sgn * 25 * u, 95 * u + top),
                       (cx + sgn * 20 * u, 106 * u + top),
                       (cx + sgn * 3 * u, 97 * u + top)],
                      fill=self.ORANGE)
        d.rounded_rectangle([cx - 26 * u, 142 * u + top, cx + 26 * u, 150 * u + top],
                            radius=4 * u, fill=self.ORANGE)
        # "10" in bold orange strokes (font-free, deterministic, centered)
        # "1" with serif top
        d.line([cx - 5 * u, 110 * u + top, cx - 5 * u, 132 * u + top],
               fill=self.ORANGE, width=max(1, int(5 * u)))
        d.line([cx - 9 * u, 113 * u + top, cx - 5 * u, 110 * u + top],
               fill=self.ORANGE, width=max(1, int(4 * u)))
        # "0" oval
        d.ellipse([cx + 1 * u, 110 * u + top, cx + 16 * u, 132 * u + top],
                  outline=self.ORANGE, width=max(1, int(5 * u)))

        # Left arm at side, fist with thumb up (hip-level, not folded)
        swing = p.get("swing", 0.0)
        pump = p.get("pump", 0.0)
        self._draw_thumbs_arm(d, cx, top, swing, pump, u)

        # Head (tilted as one layer: helmet, icon, face, eyes, mouth).
        # Layer is larger than the head so nothing gets clipped on tilt.
        hs = int(size * 0.9)
        if hs >= 4:
            head = Image.new("RGBA", (hs, hs), (0, 0, 0, 0))
            self._draw_head(head, u, p)
            tilt = p.get("tilt", 0.0)
            if abs(tilt) > 0.1:
                head = head.rotate(tilt, resample=Image.BICUBIC)
            img.alpha_composite(head, (int(cx - hs / 2), int(top)))

        # Right arm raised beside the head, open palm waving (on top of
        # the helmet so the hand is fully visible)
        d2 = ImageDraw.Draw(img)
        wave = p.get("wave") or 0.0
        hand_wave = p.get("hand_wave") or 0.0
        self._draw_wave_arm(d2, cx, top, wave, hand_wave, u)
        return img

    def _draw_head(self, head, u, p):
        """White helmet (thick dark outline) + blue pixel icon + navy face
        with light-blue inner ring + large eyes + small mouth."""
        d = ImageDraw.Draw(head)
        hs = head.width
        hcx = hs / 2
        hcy = 58 * u  # equals the widget-space head center
        hr = 32 * u

        # Ear muffs (white domes fused with the helmet, dark outline)
        for sgn in (-1, 1):
            mx = hcx + sgn * (hr + 2 * u)
            d.ellipse([mx - 7 * u, hcy - 6 * u, mx + 7 * u, hcy + 8 * u],
                      fill=self.WHITE, outline=self.NAVY_DARK,
                      width=max(1, int(3 * u)))

        # Helmet: white fill with THICK dark navy outline (reference has
        # a prominent dark border around the whole helmet)
        d.ellipse([hcx - hr, hcy - hr, hcx + hr, hcy + hr],
                  fill=self.WHITE, outline=self.NAVY_DARK,
                  width=max(1, int(4 * u)))
        # Blue pixel icon at the top (2x2 grid, top-left missing)
        gx = hcx - 5 * u
        gy = hcy - hr + 8 * u
        for ox, oy in ((5.5, 0), (0, 5.5), (5.5, 5.5)):
            d.rectangle([gx + ox * u, gy + oy * u,
                         gx + (ox + 4.5) * u, gy + (oy + 4.5) * u],
                        fill=self.LIGHT_BLUE)

        # Navy face (large visor area) with LIGHT-BLUE INNER RING
        fy = hcy + 3 * u
        fr = 25 * u
        d.ellipse([hcx - fr, fy - fr, hcx + fr, fy + fr], fill=self.NAVY)
        # Light-blue glow ring just inside the face edge
        d.ellipse([hcx - fr + 3 * u, fy - fr + 3 * u,
                   hcx + fr - 3 * u, fy + fr - 3 * u],
                  outline=self.LIGHT_BLUE,
                  width=max(1, int(3 * u)))

        # Eyes: LARGE light-blue ball, navy iris, black pupil, highlight.
        # Blink squeezes height; gaze shifts iris + pupil.
        blink = max(0.0, min(1.0, p.get("blink", 0.0)))
        gx = p.get("gaze_x", 0.0) * u
        gy = p.get("gaze_y", 0.0) * u
        for sgn in (-1, 1):
            ex = hcx + sgn * 11 * u
            ey = fy - 3 * u
            ry = 10 * u * (1 - 0.88 * blink)
            if ry < 1.0 * u:
                d.line([ex - 9 * u, ey, ex + 9 * u, ey],
                       fill=self.LIGHT_BLUE, width=max(1, int(3 * u)))
                continue
            d.ellipse([ex - 9 * u, ey - ry, ex + 9 * u, ey + ry],
                      fill=self.LIGHT_BLUE)
            sc = 0.55 * (1 - 0.6 * blink)
            d.ellipse([ex + gx - 5.2 * u, ey + gy - 5.2 * u * sc,
                       ex + gx + 5.2 * u, ey + gy + 5.2 * u * sc],
                      fill=self.NAVY)
            d.ellipse([ex + gx - 2.8 * u, ey + gy - 2.8 * u * sc,
                       ex + gx + 2.8 * u, ey + gy + 2.8 * u * sc],
                      fill=self.BLACK)
            if sgn == 1 and blink < 0.5:  # tiny highlight on the right eye
                d.ellipse([ex + 3 * u, ey - 4.5 * u, ex + 5 * u,
                           ey - 2.5 * u], fill=self.WHITE)

        # Nose dot
        d.ellipse([hcx - 2 * u, fy + 7 * u, hcx + 2 * u, fy + 10 * u],
                  fill=self.NAVY_DARK)

        # Mouth visemes: small smile arc -> compact open oval with tongue
        level = max(0.0, min(1.0, p.get("mouth", 0.0)))
        my = fy + 16 * u
        if level < 0.12:
            d.arc([hcx - 6 * u, my - 4 * u, hcx + 6 * u, my + 3 * u],
                  start=20, end=160, fill=self.NAVY_DARK,
                  width=max(1, int(2.5 * u)))
        else:
            mw = (4 + level * 3) * u
            mh = (1.5 + level * 5) * u
            d.ellipse([hcx - mw, my - mh, hcx + mw, my + mh],
                      fill=self.NAVY_DARK)
            if level > 0.35:
                d.ellipse([hcx - mw * 0.5, my + mh * 0.1,
                           hcx + mw * 0.5, my + mh * 0.85],
                          fill=self.TONGUE)

    @staticmethod
    def _capsule(d, sx, sy, ex, ey, r, fill, line=None, width=1):
        """Capsule segment from (sx,sy) to (ex,ey) with radius r."""
        dx, dy = ex - sx, ey - sy
        ln = math.hypot(dx, dy) or 1.0
        px = -dy / ln * r
        py = dx / ln * r
        d.polygon([(sx + px, sy + py), (sx - px, sy - py),
                   (ex - px, ey - py), (ex + px, ey + py)], fill=fill)
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=fill)
        d.ellipse([ex - r, ey - r, ex + r, ey + r], fill=fill,
                  outline=line, width=width)

    def _draw_wave_arm(self, d, cx, top, wave, hand_wave, u):
        """Right arm raised with an open palm (waving hello).

        ``wave`` swings the whole arm at the shoulder; ``hand_wave``
        rotates the open hand around the wrist so the palm fans side to
        side like a real greeting.
        """
        sx = cx + 26 * u
        sy = 104 * u + top
        rad = math.radians(-75 + wave)
        ex = sx + math.cos(rad) * 36 * u
        ey = sy + math.sin(rad) * 36 * u
        mx = sx + math.cos(rad) * 19 * u
        my = sy + math.sin(rad) * 19 * u
        wx = sx + math.cos(rad) * 30 * u
        wy = sy + math.sin(rad) * 30 * u
        lw = max(1, int(2 * u))
        self._capsule(d, sx, sy, ex, ey, 6 * u, self.WHITE, self.NAVY_DARK, lw)
        d.ellipse([sx - 8 * u, sy - 8 * u, sx + 8 * u, sy + 8 * u],
                  fill=self.ORANGE)                       # shoulder pad
        d.ellipse([mx - 5 * u, my - 5 * u, mx + 5 * u, my + 5 * u],
                  fill=self.ORANGE)                       # elbow block
        d.ellipse([wx - 5.5 * u, wy - 5.5 * u, wx + 5.5 * u, wy + 5.5 * u],
                  fill=self.WHITE, outline=self.NAVY_DARK, width=lw)  # cuff
        self._draw_open_hand(d, ex, ey, hand_wave, u)

    def _draw_open_hand(self, d, hx, hy, hand_wave, u):
        """Navy glove with five fingers fanned upward (palm outward).

        ``hand_wave`` rotates the whole hand around the wrist and spreads
        the fingers a little more at the swing extremes.
        """
        d.ellipse([hx - 7 * u, hy - 6.5 * u, hx + 7 * u, hy + 6.5 * u],
                  fill=self.NAVY)
        spread = 1.0 + abs(math.sin(math.radians(hand_wave))) * 0.15
        for off in (-55, -27, 0, 27, 55):
            a = math.radians(-90 + hand_wave + off * spread)
            fx = hx + math.cos(a) * 6 * u
            fy = hy + math.sin(a) * 6 * u
            tx = hx + math.cos(a) * 15 * u
            ty = hy + math.sin(a) * 15 * u
            self._capsule(d, fx, fy, tx, ty, 2.7 * u, self.NAVY)

    def _draw_thumbs_arm(self, d, cx, top, swing, pump, u):
        """Left arm at side/hip level, fist with thumb up.

        ``pump`` (0..1) lifts the fist briefly — the emphasis bounce that
        accompanies a nod, matching the reference pose's thumbs-up.
        """
        sx = cx - 26 * u
        sy = 104 * u + top
        # Arm goes straight down to hip level (not folded across belly)
        ex1 = sx - 2 * u
        ey1 = sy + 28 * u
        dip = math.sin(math.radians(swing)) * 1.5 * u  # subtle bob
        lift = pump * 5 * u
        hx = cx - 20 * u
        hy = sy + 36 * u + dip - lift
        lw = max(1, int(2 * u))
        self._capsule(d, sx, sy, ex1, ey1, 6 * u, self.WHITE, self.NAVY_DARK, lw)
        d.ellipse([sx - 8 * u, sy - 8 * u, sx + 8 * u, sy + 8 * u],
                  fill=self.ORANGE)
        d.ellipse([ex1 - 5 * u, ey1 - 5 * u, ex1 + 5 * u, ey1 + 5 * u],
                  fill=self.ORANGE)
        # Fist at hip level
        d.ellipse([hx - 7 * u, hy - 6 * u, hx + 7 * u, hy + 6 * u],
                  fill=self.NAVY)
        # Thumb tilted further back while pumping (extra emphasis)
        tx = hx - 3 * u - pump * 1.5 * u
        ty = hy - 13 * u - pump * 2 * u
        self._capsule(d, hx - 2 * u, hy - 3 * u, tx, ty, 2.8 * u, self.NAVY)
        # Knuckle grooves on the curled fingers
        for kx in (-3.5, 0.0, 3.5):
            d.line([hx + kx * u, hy - 1.5 * u, hx + kx * u, hy + 2.5 * u],
                   fill=self.NAVY_DARK, width=max(1, int(1.4 * u)))


