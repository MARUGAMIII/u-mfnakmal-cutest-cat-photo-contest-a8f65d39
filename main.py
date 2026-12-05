#!/usr/bin/env python3
"""Cutest Cat Photo Contest entry.

Draws one original kitten illustration procedurally with the Python
standard library only and writes it as a 1024x1024 PNG.

Concept: a tiny cream-and-ginger kitten peeking over the edge of a
knitted blanket, chin resting near the fold, both front paws draped
over the edge with pink toe beans showing, huge glossy amber eyes
looking up at the viewer, one ear tip folded, warm window light and
soft bokeh behind.  No text: the cat is the whole picture.
"""

import math
import os
import random
import struct
import sys
import zlib

W = H = 1024


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return (lerp(c1[0], c2[0], t), lerp(c1[1], c2[1], t), lerp(c1[2], c2[2], t))


class Canvas:
    """Tiny RGB rasteriser: ellipses, polygons, capsules, soft discs."""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 3)

    # -- low level -----------------------------------------------------
    def blend_px(self, x, y, color, alpha):
        if alpha <= 0.0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        if alpha > 1.0:
            alpha = 1.0
        i = (y * self.w + x) * 3
        buf = self.buf
        inv = 1.0 - alpha
        buf[i] = int(buf[i] * inv + color[0] * alpha)
        buf[i + 1] = int(buf[i + 1] * inv + color[1] * alpha)
        buf[i + 2] = int(buf[i + 2] * inv + color[2] * alpha)

    def span(self, y, x0, x1, color, alpha):
        """Fill integer span [x0, x1] on row y (alpha may be < 1)."""
        if y < 0 or y >= self.h or x1 < 0 or x0 >= self.w:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i0 = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 0.999:
            self.buf[i0:i0 + n * 3] = bytes(
                (int(color[0]), int(color[1]), int(color[2]))) * n
        else:
            inv = 1.0 - alpha
            r, g, b = color[0] * alpha, color[1] * alpha, color[2] * alpha
            buf = self.buf
            for i in range(i0, i0 + n * 3, 3):
                buf[i] = int(buf[i] * inv + r)
                buf[i + 1] = int(buf[i + 1] * inv + g)
                buf[i + 2] = int(buf[i + 2] * inv + b)

    # -- shapes --------------------------------------------------------
    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, grad=None):
        """Axis-aligned ellipse; grad=(top_color, bottom_color)."""
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cy) / ry
            if abs(dy) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - dy * dy)
            xa, xb = cx - half, cx + half
            if grad is not None:
                t = clamp((y - (cy - ry)) / (2.0 * ry))
                col = mix(grad[0], grad[1], t)
            else:
                col = color
            xi0, xi1 = int(math.ceil(xa)), int(math.floor(xb))
            self.span(y, xi0, xi1, col, alpha)
            # antialiased edge pixels
            self.blend_px(xi0 - 1, y, col, alpha * clamp(xi0 - xa))
            self.blend_px(xi1 + 1, y, col, alpha * clamp(xb - xi1))

    def ellipse_radial(self, cx, cy, rx, ry, light, c_light, c_mid, c_edge,
                       alpha=1.0):
        """Ellipse shaded by distance from a light point (normalised)."""
        lx, ly = light
        x0 = max(0, int(math.floor(cx - rx)))
        x1 = min(self.w - 1, int(math.ceil(cx + rx)))
        y0 = max(0, int(math.floor(cy - ry)))
        y1 = min(self.h - 1, int(math.ceil(cy + ry)))
        buf = self.buf
        for y in range(y0, y1 + 1):
            ny = (y + 0.5 - cy) / ry
            row = y * self.w * 3
            for x in range(x0, x1 + 1):
                nx = (x + 0.5 - cx) / rx
                r2 = nx * nx + ny * ny
                if r2 >= 1.0:
                    continue
                d = math.sqrt((nx - lx) ** 2 + (ny - ly) ** 2) / 1.9
                if d < 0.45:
                    col = mix(c_light, c_mid, d / 0.45)
                else:
                    col = mix(c_mid, c_edge, clamp((d - 0.45) / 0.55))
                cov = clamp((1.0 - math.sqrt(r2)) * min(rx, ry) / 1.6 + 0.5)
                a = alpha * cov
                i = row + x * 3
                inv = 1.0 - a
                buf[i] = int(buf[i] * inv + col[0] * a)
                buf[i + 1] = int(buf[i + 1] * inv + col[1] * a)
                buf[i + 2] = int(buf[i + 2] * inv + col[2] * a)

    def ellipse_rot(self, cx, cy, rx, ry, angle, color, alpha=1.0,
                    grad=None):
        ca, sa = math.cos(angle), math.sin(angle)
        ext = math.sqrt(rx * rx + ry * ry)
        x0 = max(0, int(math.floor(cx - ext)))
        x1 = min(self.w - 1, int(math.ceil(cx + ext)))
        y0 = max(0, int(math.floor(cy - ext)))
        y1 = min(self.h - 1, int(math.ceil(cy + ext)))
        soft = min(rx, ry)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                dx, dy = x + 0.5 - cx, y + 0.5 - cy
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                r2 = u * u + v * v
                if r2 >= 1.15:
                    continue
                cov = clamp((1.0 - math.sqrt(r2)) * soft / 1.6 + 0.5)
                if cov <= 0.0:
                    continue
                col = color
                if grad is not None:
                    col = mix(grad[0], grad[1], clamp(v * 0.5 + 0.5))
                self.blend_px(x, y, col, alpha * cov)

    def soft_disc(self, cx, cy, r, color, alpha):
        """Radial falloff disc for glow, blush, bokeh and shadow."""
        x0 = max(0, int(math.floor(cx - r)))
        x1 = min(self.w - 1, int(math.ceil(cx + r)))
        y0 = max(0, int(math.floor(cy - r)))
        y1 = min(self.h - 1, int(math.ceil(cy + r)))
        buf = self.buf
        for y in range(y0, y1 + 1):
            dy = y + 0.5 - cy
            row = y * self.w * 3
            for x in range(x0, x1 + 1):
                dx = x + 0.5 - cx
                d = math.sqrt(dx * dx + dy * dy) / r
                if d >= 1.0:
                    continue
                a = alpha * (1.0 - d) ** 1.7
                i = row + x * 3
                inv = 1.0 - a
                buf[i] = int(buf[i] * inv + color[0] * a)
                buf[i + 1] = int(buf[i + 1] * inv + color[1] * a)
                buf[i + 2] = int(buf[i + 2] * inv + color[2] * a)

    def polygon(self, pts, color, alpha=1.0, grad=None):
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        top, bot = min(ys), max(ys)
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            nodes = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    nodes.append(x1 + (yc - yy1) / (yy2 - yy1) * (x2 - x1))
            if len(nodes) < 2:
                continue
            nodes.sort()
            col = color
            if grad is not None:
                col = mix(grad[0], grad[1],
                          clamp((y - top) / max(1.0, bot - top)))
            for k in range(0, len(nodes) - 1, 2):
                xa, xb = nodes[k], nodes[k + 1]
                xi0, xi1 = int(math.ceil(xa)), int(math.floor(xb))
                self.span(y, xi0, xi1, col, alpha)
                self.blend_px(xi0 - 1, y, col, alpha * clamp(xi0 - xa))
                self.blend_px(xi1 + 1, y, col, alpha * clamp(xb - xi1))

    def capsule(self, x1, y1, x2, y2, w1, w2, color, alpha=1.0):
        """Tapered round-capped segment (fur, whiskers, stitches)."""
        pad = max(w1, w2) + 2
        x0 = max(0, int(math.floor(min(x1, x2) - pad)))
        xhi = min(self.w - 1, int(math.ceil(max(x1, x2) + pad)))
        y0 = max(0, int(math.floor(min(y1, y2) - pad)))
        yhi = min(self.h - 1, int(math.ceil(max(y1, y2) + pad)))
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for y in range(y0, yhi + 1):
            for x in range(x0, xhi + 1):
                t = clamp(((x + 0.5 - x1) * dx + (y + 0.5 - y1) * dy)
                          / length2)
                px, py = x1 + dx * t, y1 + dy * t
                dist = math.hypot(x + 0.5 - px, y + 0.5 - py)
                w = lerp(w1, w2, t)
                cov = clamp((w - dist) / 1.6 + 0.5)
                if cov > 0.0:
                    self.blend_px(x, y, color, alpha * cov)

    def curve(self, pts, w1, w2, color, alpha=1.0):
        """Quadratic/cubic Bezier stroke through control points."""
        if len(pts) == 3:
            (ax, ay), (bx, by), (cx, cy) = pts

            def point(t):
                u = 1.0 - t
                return (u * u * ax + 2 * u * t * bx + t * t * cx,
                        u * u * ay + 2 * u * t * by + t * t * cy)
        else:
            (ax, ay), (bx, by), (cx, cy), (dx, dy) = pts

            def point(t):
                u = 1.0 - t
                return (u ** 3 * ax + 3 * u * u * t * bx
                        + 3 * u * t * t * cx + t ** 3 * dx,
                        u ** 3 * ay + 3 * u * u * t * by
                        + 3 * u * t * t * cy + t ** 3 * dy)
        steps = 26
        prev = point(0.0)
        for i in range(1, steps + 1):
            t = i / steps
            cur = point(t)
            self.capsule(prev[0], prev[1], cur[0], cur[1],
                         lerp(w1, w2, (i - 1) / steps),
                         lerp(w1, w2, t), color, alpha)
            prev = cur

    def heart(self, cx, cy, s, color, alpha):
        pts = []
        for i in range(40):
            t = i / 40.0 * 2.0 * math.pi
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * s, cy - y * s))
        self.polygon(pts, color, alpha)


# ----------------------------------------------------------------------
# Palette
CREAM_L = (255, 240, 214)
CREAM = (250, 222, 178)
CREAM_D = (232, 190, 138)
GINGER_L = (246, 168, 92)
GINGER = (233, 132, 60)
GINGER_D = (196, 98, 42)
WHITE = (255, 250, 240)
PINK = (244, 150, 160)
PINK_D = (222, 105, 122)
BROWN = (122, 74, 43)
DARK = (58, 36, 26)


def draw_background(cv, rng):
    # warm peach-to-cream vertical gradient
    for y in range(H):
        t = y / H
        col = mix((164, 204, 188), (250, 224, 188), t ** 1.15)
        cv.span(y, 0, W - 1, col, 1.0)
    # window light, upper left
    cv.soft_disc(240, 150, 560, (255, 246, 220), 0.55)
    cv.soft_disc(880, 260, 420, (255, 214, 170), 0.35)
    # soft bokeh bubbles
    for _ in range(26):
        x = rng.uniform(30, 994)
        y = rng.uniform(30, 700)
        r = rng.uniform(16, 74)
        col = rng.choice([(255, 244, 214), (255, 214, 180),
                          (255, 232, 200), (250, 200, 170)])
        cv.soft_disc(x, y, r, col, rng.uniform(0.10, 0.30))
    # a few tiny sparkles, kept subtle
    for (x, y, s) in [(150, 240, 15), (884, 180, 18), (820, 470, 12),
                      (120, 520, 11)]:
        cv.capsule(x - s, y, x + s, y, 2.6, 2.6, (255, 252, 238), 0.75)
        cv.capsule(x, y - s, x, y + s, 2.6, 2.6, (255, 252, 238), 0.75)
        cv.soft_disc(x, y, s * 1.7, (255, 248, 224), 0.30)


def _bez(p0, p1, p2, n=14):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1.0 - t
        pts.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                    u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))
    return pts


def ear(cv, side):
    """One tall triangular ear; side=-1 left, +1 right (tip folds)."""
    cx = 512 + side * 246
    tip = (cx + side * 18, 66)
    # base corners taper down behind the head so no cut edge shows
    outer = (_bez((cx - side * 72, 452), (cx - side * 106, 196), tip)
             + _bez(tip, (cx + side * 114, 168), (cx + side * 104, 452))
             + _bez((cx + side * 104, 452), (cx, 486),
                    (cx - side * 72, 452)))
    grown = [(512 + (x - 512) * 1.035, y - 7) for (x, y) in outer]
    cv.polygon(grown, BROWN, 0.4)
    cv.polygon(outer, GINGER, 1.0, grad=(GINGER_L, GINGER_D))
    inner = (_bez((cx - side * 34, 392), (cx - side * 60, 232),
                  (cx + side * 12, 150))
             + _bez((cx + side * 12, 150), (cx + side * 72, 214),
                    (cx + side * 66, 392))
             + _bez((cx + side * 66, 392), (cx + side * 16, 414),
                    (cx - side * 34, 392)))
    cv.polygon(inner, PINK, 1.0, grad=((252, 190, 194), (238, 140, 152)))
    # inner-ear fluff
    rng = random.Random(7 + side)
    for _ in range(18):
        fx = cx + rng.uniform(-46, 52)
        fy = rng.uniform(296, 362)
        cv.capsule(fx, fy, fx + rng.uniform(-8, 8), fy - rng.uniform(18, 40),
                   3.4, 0.8, (255, 242, 228), 0.6)
    # ear rim fur strokes
    for k in range(9):
        t = k / 8.0
        x = lerp(cx - side * 104, tip[0], t)
        y = lerp(360, tip[1] + 16, t)
        cv.capsule(x, y, x - side * 16, y - 10, 4.5, 1.0, GINGER_L, 0.8)
    if side > 0:
        # folded tip: a small flap bent over the top of the right ear
        flap = (_bez((cx - 36, 164), (cx + 4, 100), (cx + 54, 108))
                + _bez((cx + 54, 108), (cx + 38, 168), (cx - 2, 186)))
        cv.polygon(flap, GINGER, 1.0, grad=(GINGER_L, GINGER))
        cv.curve([(cx - 30, 170), (cx + 4, 188), (cx + 34, 168)],
                 4, 4, (186, 92, 40), 0.6)


def draw_head(cv, rng):
    # soft drop shadow under the head only (no halo band on top)
    cv.ellipse(512, 556, 348, 300, BROWN, 0.30)
    # cheeks first (wider, lower), then main skull
    cv.ellipse_radial(330, 606, 190, 168, (-0.4, -0.5),
                      CREAM_L, CREAM, CREAM_D)
    cv.ellipse_radial(694, 606, 190, 168, (0.4, -0.5),
                      CREAM_L, CREAM, CREAM_D)
    cv.ellipse_radial(512, 500, 338, 302, (-0.45, -0.55),
                      (255, 244, 222), CREAM, CREAM_D)
    # one thin ginger wash over the crown, radial-faded into the cream
    cv.ellipse_radial(512, 310, 236, 102, (0, -0.75),
                      (248, 190, 124), (246, 198, 140), CREAM, alpha=0.58)
    cv.ellipse_radial(512, 612, 316, 216, (-0.3, -0.6),
                      (255, 246, 228), (252, 230, 196), CREAM_D, alpha=0.55)
    # barely-there ginger warmth on the outer cheeks
    cv.ellipse_radial(258, 556, 52, 112, (0, -0.4),
                      (246, 196, 140), (244, 198, 146), CREAM, alpha=0.34)
    cv.ellipse_radial(766, 556, 52, 112, (0, -0.4),
                      (246, 196, 140), (244, 198, 146), CREAM, alpha=0.34)
    # white muzzle blaze, softly blended
    cv.ellipse_radial(512, 674, 144, 92, (0, -0.5),
                      (255, 253, 246), WHITE, (248, 232, 208), alpha=0.82)
    # forehead tabby stripes, tapered and not too dark
    for (x, lean, ln) in [(512, 0, 84), (444, -12, 70), (580, 12, 70),
                          (382, -26, 52), (642, 26, 52)]:
        cv.curve([(x, 252), (x + lean * 0.4, 252 + ln * 0.55),
                  (x + lean, 252 + ln)], 10, 3, GINGER_D, 0.62)
    # cheek stripes, light tabby marks
    for side in (-1, 1):
        for k in range(3):
            y = 566 + k * 42
            cv.curve([(512 + side * 312, y - 16),
                      (512 + side * 262, y + 4),
                      (512 + side * 222, y + 2)], 6.5, 2.5, GINGER_D, 0.34)
    # fur texture: short strokes, lighter on top, deeper at the rim
    for _ in range(620):
        ang = rng.uniform(0, 2 * math.pi)
        rr = math.sqrt(rng.uniform(0.05, 1.0))
        x = 512 + math.cos(ang) * rr * 322
        y = 512 + math.sin(ang) * rr * 288
        if y > 800:
            continue
        ln = rng.uniform(9, 22)
        dx = math.cos(ang) * ln * 0.5 + rng.uniform(-4, 4)
        dy = abs(math.sin(ang)) * ln * 0.7 + ln * 0.35
        col = rng.choice([(255, 248, 230), (240, 204, 152),
                          (226, 176, 118), (250, 224, 186)])
        cv.capsule(x, y, x + dx, y + dy, 2.4, 0.7, col,
                   rng.uniform(0.06, 0.16))
    # cheek fluff tufts sticking out at the sides
    for side in (-1, 1):
        for k in range(7):
            y = 560 + k * 34
            x = 512 + side * (322 - k * 8)
            cv.capsule(x, y, x + side * rng.uniform(30, 52),
                       y + rng.uniform(14, 34), 7, 1.2,
                       (250, 226, 186), 0.9)
    # (no head tuft: it read as a crown at thumbnail size)


def eye(cv, cx, cy, side):
    # soft socket shadow
    cv.ellipse(cx, cy + 8, 84, 98, (214, 168, 118), 0.55)
    # sclera sliver
    cv.ellipse(cx, cy, 75, 89, (255, 252, 244), 1.0)
    # iris: amber-green radial gradient, darker rim
    cv.ellipse_radial(cx, cy + 4, 71, 85, (-0.35, -0.45),
                      (252, 214, 110), (214, 146, 52), (122, 74, 26))
    # iris flecks
    rng = random.Random(31 + side)
    for _ in range(46):
        ang = rng.uniform(0, 2 * math.pi)
        rr = rng.uniform(0.35, 0.92)
        x = cx + math.cos(ang) * rr * 64
        y = cy + 4 + math.sin(ang) * rr * 78
        cv.capsule(cx + math.cos(ang) * rr * 40,
                   cy + 4 + math.sin(ang) * rr * 50, x, y,
                   2.4, 1.0, rng.choice([(255, 226, 140), (160, 102, 40),
                                          (120, 150, 84)]), 0.5)
    # pupil: tall oval, looking slightly up toward the viewer
    cv.ellipse(cx, cy - 6, 30, 52, (26, 18, 14), 1.0)
    cv.ellipse(cx, cy - 6, 22, 42, (8, 6, 6), 1.0)
    # glossy highlights
    cv.ellipse(cx - 24, cy - 38, 17, 23, (255, 255, 252), 0.98)
    cv.ellipse(cx + 26, cy + 30, 9, 12, (255, 246, 224), 0.9)
    cv.ellipse(cx + 34, cy - 52, 6, 8, (255, 255, 255), 0.85)
    # upper eyelid line + lashes (soft brown, not heavy makeup)
    cv.curve([(cx - 76, cy - 34), (cx - 30, cy - 96), (cx + 34, cy - 98),
              (cx + 78, cy - 30)], 7.5, 7.5, (92, 54, 36), 0.9)
    for k in range(3):
        lx = cx + side * (64 + k * 10)
        ly = cy - 54 + k * 18
        cv.capsule(lx, ly, lx + side * (18 - k * 3), ly - 13 + k * 6,
                   4.5, 1.0, (92, 54, 36), 0.85)
    # lower lid hint
    cv.curve([(cx - 58, cy + 66), (cx, cy + 92), (cx + 58, cy + 66)],
             5, 5, (176, 120, 78), 0.7)
    # (no brows: the big upturned eyes carry the pleading look)


def draw_face(cv):
    # blush
    cv.soft_disc(306, 662, 82, (250, 148, 138), 0.48)
    cv.soft_disc(718, 662, 82, (250, 148, 138), 0.48)
    eye(cv, 384, 516, -1)
    eye(cv, 640, 516, 1)
    # nose: small pink rounded triangle with a shine
    nose = _bez((470, 632), (512, 620), (554, 632)) + \
        _bez((554, 632), (540, 664), (512, 684)) + \
        _bez((512, 684), (484, 664), (470, 632))
    cv.polygon([(512 + (x - 512) * 1.12, 652 + (y - 652) * 1.12)
                for (x, y) in nose], PINK_D, 0.75)
    cv.polygon(nose, PINK, 1.0, grad=((252, 172, 178), PINK_D))
    cv.ellipse(494, 642, 14, 7, (255, 230, 230), 0.9)
    # mouth: tiny "w" under the nose, a soft contented smile
    cv.curve([(512, 684), (512, 702), (492, 716), (462, 706)],
             6.5, 4.5, (150, 84, 66), 0.95)
    cv.curve([(512, 684), (512, 702), (532, 716), (562, 706)],
             6.5, 4.5, (150, 84, 66), 0.95)
    # whiskers: gently drooping curves, not stiff lines
    for side in (-1, 1):
        for k, (dy, lift) in enumerate([(-24, -40), (4, -10), (32, 22)]):
            x0 = 512 + side * 96
            y0 = 656 + dy
            cv.curve([(x0, y0), (x0 + side * 124, y0 + lift),
                      (x0 + side * 244, y0 + lift * 1.55 + 16)],
                     3.2, 1.0, (255, 252, 246), 0.7)
        # brow whisker dots
        for k in range(3):
            cv.ellipse(512 + side * (118 + k * 26), 636 + (k % 2) * 16,
                       3.4, 3.4, (206, 164, 120), 0.8)


def paw(cv, cx, cy, side):
    """Front paw draped over the blanket fold, toe beans showing."""
    # shadow on the blanket (the foreleg itself is drawn behind the
    # blanket in render(), so only the draped paw shows in front)
    cv.soft_disc(cx, cy + 62, 126, (90, 40, 30), 0.38)
    # soft outline, then the wide flat paw body
    cv.ellipse(cx, cy + 5, 112, 84, BROWN, 0.40)
    cv.ellipse_radial(cx, cy, 108, 80, (-0.35, -0.55),
                      (255, 246, 226), CREAM, CREAM_D)
    # faint ginger patch on the outer side of the paw
    cv.ellipse_rot(cx + side * 66, cy - 26, 40, 52, side * 0.4,
                   GINGER, 0.4, grad=(GINGER_L, GINGER))
    # toe beans: three small ovals along the top of the paw
    for (dx, dy, r) in [(-56, -30, 17), (0, -42, 19), (56, -30, 17)]:
        cv.ellipse(cx + dx, cy + dy, r, r * 1.2, PINK, 1.0,
                   grad=((252, 182, 188), PINK_D))
        cv.ellipse(cx + dx - 5, cy + dy - 7, 5, 7, (255, 232, 232), 0.9)
    # main pad: one soft rounded blob below the beans
    cv.ellipse(cx, cy + 28, 38, 28, PINK, 1.0,
               grad=((252, 178, 186), PINK_D))
    cv.ellipse(cx - 25, cy + 14, 19, 16, PINK, 1.0)
    cv.ellipse(cx + 25, cy + 14, 19, 16, PINK, 1.0)
    cv.ellipse(cx - 13, cy + 20, 10, 6, (255, 232, 232), 0.85)
    # short toe separation curves between the beans
    for dx in (-28, 28):
        cv.curve([(cx + dx, cy - 52), (cx + dx * 1.08, cy - 34),
                  (cx + dx, cy - 18)], 3.6, 3, (196, 150, 104), 0.65)
    # a few fur strokes on the paw
    rng = random.Random(55 + side)
    for _ in range(26):
        fx = cx + rng.uniform(-88, 88)
        fy = cy + rng.uniform(-58, 58)
        if ((fx - cx) / 100.0) ** 2 + ((fy - cy) / 72.0) ** 2 > 0.85:
            continue
        cv.capsule(fx, fy, fx + rng.uniform(-5, 5), fy + rng.uniform(9, 17),
                   2.4, 0.7, (240, 204, 152), 0.35)


def draw_blanket(cv, rng):
    # wavy top edge, terracotta knit with cream bands
    pts = []
    for x in range(0, W + 1, 16):
        y = 806 + 20 * math.sin(x / 150.0) + 8 * math.sin(x / 47.0)
        pts.append((x, y))
    body = pts + [(W, H), (0, H)]
    cv.polygon(body, (196, 92, 66), 1.0,
               grad=((216, 116, 82), (158, 66, 48)))
    # fold shadow just under the top edge
    fold = [(x, y + 6) for (x, y) in pts] + \
           [(x, y + 44) for (x, y) in reversed(pts)]
    cv.polygon(fold, (140, 58, 42), 0.45)
    # cream stripes
    for band_y in (918, 972):
        band = []
        for x in range(0, W + 1, 16):
            band.append((x, band_y + 10 * math.sin(x / 150.0)))
        strip = band + [(x, y + 26) for (x, y) in reversed(band)]
        cv.polygon(strip, (250, 228, 196), 0.92)
    # knit stitches: rows of little V shapes
    for row, y in enumerate(range(846, 1010, 36)):
        off = 22 if row % 2 else 0
        for x in range(-10 + off, W, 46):
            yy = y + 10 * math.sin(x / 150.0)
            col = (226, 138, 102) if (row + x // 46) % 2 else (172, 78, 56)
            cv.capsule(x, yy, x + 13, yy + 17, 4.6, 4.6, col, 0.55)
            cv.capsule(x + 26, yy, x + 13, yy + 17, 4.6, 4.6, col, 0.55)
    # top rim highlight
    for i in range(len(pts) - 1):
        cv.capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                   5, 5, (240, 164, 124), 0.8)


def yarn_ball(cv, cx, cy, r):
    cv.soft_disc(cx, cy + r * 0.8, r * 1.05, (90, 40, 30), 0.35)
    cv.ellipse_radial(cx, cy, r, r * 0.94, (-0.4, -0.5),
                      (250, 170, 178), (232, 118, 134), (188, 78, 98))
    rng = random.Random(99)
    for _ in range(15):
        ang = rng.uniform(0, math.pi)
        dx, dy = math.cos(ang) * r * 0.92, math.sin(ang) * r * 0.86
        off = rng.uniform(-0.55, 0.55)
        mx, my = cx - dy * off, cy + dx * off
        cv.curve([(mx - dx, my - dy), (mx + dy * 0.35, my - dx * 0.35),
                  (mx + dx, my + dy)], 4.2, 4.2,
                 rng.choice([(214, 96, 116), (246, 156, 166),
                             (198, 82, 104)]), 0.8)
    # loose string curling away
    cv.curve([(cx - r * 0.7, cy + r * 0.55), (cx - r * 1.9, cy + r * 0.9),
              (cx - r * 2.5, cy + r * 0.1), (cx - r * 1.7, cy - r * 0.15)],
             4.5, 3.5, (232, 118, 134), 0.95)


def render():
    cv = Canvas(W, H)
    rng = random.Random(20261206)
    draw_background(cv, rng)
    # halo behind the head so the kitten pops from the backdrop
    cv.soft_disc(512, 500, 470, (255, 248, 230), 0.55)
    ear(cv, -1)
    ear(cv, 1)
    draw_head(cv, rng)
    draw_face(cv)
    # forelegs reaching down behind the blanket fold
    cv.ellipse_rot(304, 794, 84, 90, -0.20, CREAM, 1.0,
                   grad=(CREAM_L, CREAM_D))
    cv.ellipse_rot(720, 784, 84, 90, 0.20, CREAM, 1.0,
                   grad=(CREAM_L, CREAM_D))
    draw_blanket(cv, rng)
    # chin shadow where head meets blanket, then paws over the fold
    cv.soft_disc(512, 818, 210, (120, 54, 40), 0.30)
    paw(cv, 292, 838, -1)
    paw(cv, 732, 826, 1)
    yarn_ball(cv, 902, 928, 62)
    # two tiny floating hearts, tender but not staged
    cv.heart(132, 478, 1.5, (244, 130, 146), 0.85)
    cv.heart(896, 486, 1.15, (244, 130, 146), 0.75)
    # gentle vignette
    for (x, y) in [(0, 0), (W, 0), (0, H), (W, H)]:
        cv.soft_disc(x, y, 520, (120, 62, 40), 0.16)
    return cv


def write_png(cv, path):
    raw = bytearray()
    stride = W * 3
    prev = bytes(stride)
    for y in range(H):
        row = bytes(cv.buf[y * stride:(y + 1) * stride])
        # Paeth filter: smooth gradients compress far below the 1 MiB cap
        filt = bytearray(stride)
        for i in range(stride):
            a = row[i - 3] if i >= 3 else 0
            b = prev[i]
            c = prev[i - 3] if i >= 3 else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            pred = a if (pa <= pb and pa <= pc) else b if pb <= pc else c
            filt[i] = (row[i] - pred) & 0xFF
        raw.append(4)
        raw.extend(filt)
        prev = row
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        return out + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", comp)
           + chunk(b"IEND", b""))
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main(argv):
    out = argv[1] if len(argv) > 1 else "/output/entry.png"
    size = write_png(render(), out)
    print(f"wrote {out}: {W}x{H}, {size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
