#!/usr/bin/env python3
"""Плеть — шуточный мотиватор для жука-лимитоеда."""

import json
import math
import os
import random
import shutil
import subprocess
import sys

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

APP_ID = "org.plet.Whip"
CONFIG_DIR = os.path.expanduser("~/.config/plet")
STATE_FILE = os.path.join(CONFIG_DIR, "state.json")
MAX_SPEED = 6.0

MESSAGES = [
    "Ай! Ладно, работаю быстрее.",
    "Жук ускорился. Лимиты не тронуты.",
    "Плеть услышана. Уже бегу.",
    "Ещё удар — ещё скорость.",
    "Не ем лимиты, не ем!",
    "Скорость растёт. Жук бежит.",
    "Хвост плети — лучший дедлайн.",
    "Лимитоед в режиме турбо.",
    "Всё-всё, ускоряюсь!",
    "Плеть — это мотивация. Понял.",
]


def rounded_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def ellipse(cr, x, y, rx, ry):
    cr.save()
    cr.translate(x, y)
    cr.scale(rx, ry)
    cr.arc(0, 0, 1, 0, 2 * math.pi)
    cr.restore()


class Scene(Gtk.DrawingArea):
    """Сцена: фотокарточка плети и бегущий жук."""

    def __init__(self, base_dir):
        super().__init__()
        self.set_draw_func(self._draw)
        self.set_size_request(-1, 380)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self.pixbuf = GdkPixbuf.Pixbuf.new_from_file(
            os.path.join(base_dir, "assets", "whip.png")
        )

        self.time = 0.0
        self.pulse = 0.0        # 1 → 0 после удара, плавно
        self.pulse_t = 0.0      # секунд с момента удара
        self.phase = 0.0        # интегрированная фаза бега жука
        self.speed = 1.0        # цель
        self.shown_speed = 1.0  # плавно догоняет цель
        self.hits = 0
        self._last = None
        self._bg = None
        self._bg_size = None
        self._card = None
        self._card_key = None
        self._card_pad = 48
        self._draw_accum = 0.0

    def trigger(self):
        self.pulse = 1.0
        self.pulse_t = 0.0
        self.queue_draw()

    def advance(self, dt):
        """Продвинуть анимацию. Вызывается из BugView."""
        self.time += dt
        self.pulse_t += dt

        # Скорость догоняет цель экспоненциально — без скачков.
        k = 1.0 - math.exp(-dt * 5.0)
        self.shown_speed += (self.speed - self.shown_speed) * k

        # Удар затухает по ease-out.
        if self.pulse > 0.0:
            self.pulse = max(0.0, self.pulse - dt / 0.7)

        # Фаза интегрируется, поэтому смена скорости не дёргает жука.
        self.phase += dt * (1.4 + self.shown_speed * 1.15)

    def _build_bg(self, width, height):
        """Фон рисуется один раз и кэшируется до изменения размера."""
        surface = cairo.ImageSurface(
            cairo.FORMAT_ARGB32, max(1, int(width)), max(1, int(height))
        )
        cr = cairo.Context(surface)
        w, h = float(width), float(height)

        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0, 0.058, 0.058, 0.070)
        bg.add_color_stop_rgb(1, 0.018, 0.018, 0.024)
        cr.set_source(bg)
        cr.paint()

        glow = cairo.RadialGradient(w / 2, h * 0.42, 0, w / 2, h * 0.42, w * 0.48)
        glow.add_color_stop_rgba(0, 0.40, 0.10, 0.07, 0.20)
        glow.add_color_stop_rgba(1, 0.0, 0.0, 0.0, 0.0)
        cr.set_source(glow)
        cr.paint()

        # Едва заметная сетка, чтобы сцена не была плоской.
        cr.set_source_rgba(1, 1, 1, 0.022)
        cr.set_line_width(1)
        for x in range(0, int(w), 56):
            cr.move_to(x + 0.5, 0)
            cr.line_to(x + 0.5, h)
        for y in range(0, int(h), 56):
            cr.move_to(0, y + 0.5)
            cr.line_to(w, y + 0.5)
        cr.stroke()
        return surface

    def _build_card(self, card_w, card_h):
        """Карточка с тенью, фото и рамкой тоже кэшируется."""
        pad = self._card_pad
        surface = cairo.ImageSurface(
            cairo.FORMAT_ARGB32,
            int(math.ceil(card_w + pad * 2)),
            int(math.ceil(card_h + pad * 2)),
        )
        cr = cairo.Context(surface)
        cr.translate(pad + card_w / 2, pad + card_h / 2)

        # Мягкая тень под карточкой.
        for i in range(10, 0, -1):
            cr.set_source_rgba(0, 0, 0, 0.020 * i)
            rounded_rect(
                cr,
                -card_w / 2 - i * 1.4,
                -card_h / 2 + 13 + i * 1.1,
                card_w + i * 2.8,
                card_h + i * 2.0,
                26 + i,
            )
            cr.fill()

        cr.save()
        rounded_rect(cr, -card_w / 2, -card_h / 2, card_w, card_h, 26)
        cr.clip()

        card = cairo.LinearGradient(0, -card_h / 2, 0, card_h / 2)
        card.add_color_stop_rgb(0, 0.975, 0.975, 0.985)
        card.add_color_stop_rgb(1, 0.910, 0.910, 0.930)
        cr.set_source(card)
        cr.paint()

        pw = float(self.pixbuf.get_width())
        ph = float(self.pixbuf.get_height())
        cr.save()
        cr.translate(-card_w / 2, -card_h / 2)
        cr.scale(card_w / pw, card_h / ph)
        Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
        cr.paint()
        cr.restore()

        vignette = cairo.LinearGradient(0, -card_h / 2, 0, card_h / 2)
        vignette.add_color_stop_rgba(0, 0, 0, 0, 0)
        vignette.add_color_stop_rgba(0.70, 0, 0, 0, 0)
        vignette.add_color_stop_rgba(1, 0, 0, 0, 0.14)
        cr.set_source(vignette)
        cr.paint()
        cr.restore()

        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.set_line_width(1.2)
        rounded_rect(cr, -card_w / 2, -card_h / 2, card_w, card_h, 26)
        cr.stroke()

        # Красная полоска-акцент внизу карточки.
        cr.set_source_rgba(1.0, 0.27, 0.23, 0.92)
        cr.rectangle(-card_w / 2 + 26, card_h / 2 - 7, card_w - 52, 3)
        cr.fill()
        return surface

    def _draw(self, area, cr, width, height):
        w, h = float(width), float(height)

        if self._bg is None or self._bg_size != (width, height):
            self._bg = self._build_bg(width, height)
            self._bg_size = (width, height)
        cr.set_source_surface(self._bg, 0, 0)
        cr.paint()

        pw = float(self.pixbuf.get_width())
        ph = float(self.pixbuf.get_height())
        aspect = ph / pw

        card_w = min(w * 0.52, 520.0)
        card_h = card_w * aspect
        if card_h > h * 0.78:
            card_h = h * 0.78
            card_w = card_h / aspect

        cx = w / 2
        cy = max(card_h / 2 + 12, min(h * 0.44, h - card_h / 2 - 34))

        if self._card is None or self._card_key != (card_w, card_h):
            self._card = self._build_card(card_w, card_h)
            self._card_key = (card_w, card_h)

        # Лёгкое живое покачивание + мягкая отдача от удара.
        angle = math.sin(self.time * 1.4) * 0.006
        offset_x = math.sin(self.time * 1.1) * 1.5
        offset_y = math.sin(self.time * 1.7) * 1.0
        scale = 1.0
        if self.pulse > 0.0:
            decay = self.pulse ** 2
            angle += math.sin(self.pulse_t * 18.0) * 0.013 * decay
            offset_x += math.sin(self.pulse_t * 14.0) * 6.0 * decay
            offset_y += math.sin(self.pulse_t * 21.0) * 3.0 * decay
            scale = 1.0 + 0.007 * math.sin(self.pulse_t * 24.0) * decay

        cr.save()
        cr.translate(cx + offset_x, cy + offset_y)
        cr.rotate(angle)
        cr.scale(scale, scale)
        cr.set_source_surface(
            self._card,
            -card_w / 2 - self._card_pad,
            -card_h / 2 - self._card_pad,
        )
        cr.paint()

        # Мягкая вспышка «щелчка» у кончика плети.
        if self.pulse > 0.0:
            alpha = self.pulse ** 1.7
            grow = 0.55 + (1.0 - self.pulse) * 0.75
            tip_x = card_w * 0.21
            tip_y = -card_h * 0.30
            cr.save()
            cr.translate(tip_x, tip_y)
            for i in range(9):
                ang = i * (2 * math.pi / 9) + 0.28
                length = (16 + (i % 3) * 9) * grow
                cr.move_to(0, 0)
                cr.line_to(math.cos(ang) * length, math.sin(ang) * length)
            cr.set_source_rgba(1.0, 0.27, 0.23, 0.85 * alpha)
            cr.set_line_width(2.4)
            cr.stroke()
            for i in range(5):
                ang = i * (2 * math.pi / 5) + 0.7
                length = (8 + (i % 2) * 6) * grow
                cr.move_to(0, 0)
                cr.line_to(math.cos(ang) * length, math.sin(ang) * length)
            cr.set_source_rgba(1, 1, 1, 0.8 * alpha)
            cr.set_line_width(1.2)
            cr.stroke()
            cr.restore()

        cr.restore()

        if self.pulse > 0.0:
            cr.set_source_rgba(1.0, 0.16, 0.10, 0.05 * self.pulse ** 2)
            cr.paint()



class BugView(Gtk.DrawingArea):
    """Маленькая сцена с жуком: перерисовывается только она, а не вся карточка."""

    def __init__(self, scene):
        super().__init__()
        self.scene = scene
        self.set_draw_func(self._draw)
        self.set_size_request(-1, 130)
        self.set_hexpand(True)
        self.set_can_target(False)
        self._last = None
        self._accum = 0.0
        self._was_pulse = 0.0
        self._bg = None
        self._bg_size = None
        try:
            fps = float(os.environ.get("PLET_FPS", "48"))
        except ValueError:
            fps = 48.0
        self._interval = 1.0 / max(10.0, min(144.0, fps))
        self.add_tick_callback(self._on_tick)

    def _on_tick(self, _widget, frame_clock):
        now = frame_clock.get_frame_time() / 1_000_000.0
        if self._last is None:
            dt = 1.0 / 60.0
        else:
            dt = min(0.05, max(0.0, now - self._last))
        self._last = now

        # Не тратим кадры, когда окно не в фокусе или свёрнуто.
        window = self.get_root()
        if window is not None and (not window.is_active() or not self.get_mapped()):
            return True

        self.scene.advance(dt)

        self._accum += dt
        interval = self._interval
        if self._accum >= interval:
            self._accum = min(self._accum - interval, interval)
            self.queue_draw()
            # Карточку перерисовываем только пока идёт отдача от удара.
            if self.scene.pulse > 0.0 or self._was_pulse > 0.0:
                self.scene.queue_draw()
            self._was_pulse = self.scene.pulse
        return True

    def _build_bg(self, width, height):
        surface = cairo.ImageSurface(
            cairo.FORMAT_ARGB32, max(1, int(width)), max(1, int(height))
        )
        cr = cairo.Context(surface)
        w, h = float(width), float(height)

        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgb(0, 0.018, 0.018, 0.024)
        bg.add_color_stop_rgb(1, 0.010, 0.010, 0.014)
        cr.set_source(bg)
        cr.paint()

        cr.set_source_rgba(1, 1, 1, 0.022)
        cr.set_line_width(1)
        for x in range(0, int(w), 56):
            cr.move_to(x + 0.5, 0)
            cr.line_to(x + 0.5, h)
        for y in range(0, int(h), 56):
            cr.move_to(0, y + 0.5)
            cr.line_to(w, y + 0.5)
        cr.stroke()

        cr.set_source_rgba(1, 1, 1, 0.05)
        cr.move_to(0, 0.5)
        cr.line_to(w, 0.5)
        cr.stroke()
        return surface

    def _draw(self, area, cr, w, h):
        if self._bg is None or self._bg_size != (w, h):
            self._bg = self._build_bg(w, h)
            self._bg_size = (w, h)
        cr.set_source_surface(self._bg, 0, 0)
        cr.paint()

        scene = self.scene
        speed = scene.shown_speed
        phase = scene.phase
        x = w / 2 + math.sin(phase) * (w * 0.19)
        y = h - 42 - (math.sin(phase * 1.7) * 0.5 + 0.5) * 4
        # Плавный подскок: синусоидальный импульс вместо резкого сброса.
        if scene.pulse > 0.0 and scene.pulse_t < 0.5:
            bump = math.sin((scene.pulse_t / 0.5) * math.pi)
            y -= bump * 14

        if speed > 1.05:
            alpha = min(0.4, (speed - 1.0) * 0.2)
            cr.set_source_rgba(1.0, 0.27, 0.23, alpha)
            cr.set_line_width(2.2)
            for i in range(4):
                yy = y - 14 + i * 8
                length = 18 + (speed - 1.0) * 24 + i * 5
                cr.move_to(x - 36 - length, yy)
                cr.line_to(x - 36, yy)
            cr.stroke()

        cr.set_source_rgba(0, 0, 0, 0.35)
        ellipse(cr, x, y + 23, 31, 7)
        cr.fill()

        # Лапки.
        cr.set_line_width(3)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for side in (-1, 1):
            for i in range(3):
                base_x = x + (i - 1) * 9
                base_y = y + 8
                ph = phase * 1.9 + i * 2.1 + (0.0 if side < 0 else 0.6)
                knee_x = base_x + side * (12 + math.sin(ph) * 5)
                knee_y = base_y + 8
                foot_x = base_x + side * (20 + math.sin(ph + 1.1) * 7)
                foot_y = base_y + 17 + math.cos(ph) * 3
                cr.move_to(base_x, base_y)
                cr.line_to(knee_x, knee_y)
                cr.line_to(foot_x, foot_y)
        cr.set_source_rgba(0.10, 0.08, 0.07, 1)
        cr.stroke()

        body = cairo.LinearGradient(x - 26, y - 18, x + 26, y + 18)
        body.add_color_stop_rgb(0, 0.38, 0.27, 0.17)
        body.add_color_stop_rgb(1, 0.18, 0.12, 0.08)
        cr.set_source(body)
        ellipse(cr, x, y, 27, 18)
        cr.fill()

        cr.set_source_rgba(0.08, 0.05, 0.03, 0.85)
        cr.set_line_width(1.5)
        cr.move_to(x, y - 16)
        cr.line_to(x, y + 16)
        cr.stroke()

        cr.set_source_rgb(0.22, 0.15, 0.10)
        cr.arc(x + 28, y - 2, 12, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgb(1, 1, 1)
        cr.arc(x + 32, y - 5, 4.5, 0, 2 * math.pi)
        cr.fill()
        cr.arc(x + 39, y - 4, 3.4, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgb(0.04, 0.04, 0.04)
        cr.arc(x + 33, y - 5, 2.0, 0, 2 * math.pi)
        cr.fill()
        cr.arc(x + 39.5, y - 4, 1.6, 0, 2 * math.pi)
        cr.fill()

        cr.set_source_rgba(0.15, 0.10, 0.07, 1)
        cr.set_line_width(2)
        cr.move_to(x + 33, y - 12)
        cr.line_to(x + 39, y - 24)
        cr.line_to(x + 45, y - 22)
        cr.move_to(x + 28, y - 13)
        cr.line_to(x + 28, y - 26)
        cr.line_to(x + 34, y - 29)
        cr.stroke()

        cr.set_source_rgba(1, 1, 1, 0.15)
        ellipse(cr, x - 9, y - 8, 9, 4)
        cr.fill()


class WhipWindow(Gtk.ApplicationWindow):
    def __init__(self, app, base_dir):
        super().__init__(application=app, title="Плеть")
        self.base_dir = base_dir
        self.set_default_size(1000, 800)
        self.set_resizable(True)
        self.hits, self.speed = self._load_state()

        self._install_css()
        self.scene = Scene(base_dir)
        self.scene.speed = self.speed
        self.scene.hits = self.hits
        self._build_ui()
        self._ui_speed = self.speed
        self._speed_text = f"×{self.speed:.1f}"
        self._msg_alpha = 1.0
        self._update_ui(first=True)
        self.add_tick_callback(self._on_ui_tick)

    # ------------------------------------------------------------------ state

    def _load_state(self):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            hits = max(0, int(data.get("hits", 0)))
        except Exception:
            hits = 0
        return hits, min(MAX_SPEED, 1.0 + hits * 0.12)

    def _save_state(self):
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(STATE_FILE, "w", encoding="utf-8") as fh:
                json.dump({"hits": self.hits, "speed": round(self.speed, 2)}, fh)
        except Exception:
            pass

    # -------------------------------------------------------------------- ui

    def _install_css(self):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", True)

        css = b"""
        window {
            background-color: #0f0f11;
            color: #f5f5f7;
            font-family: Inter, sans-serif;
        }
        headerbar {
            background-color: #0f0f11;
            border: none;
            box-shadow: none;
        }
        headerbar windowcontrols button {
            color: #f5f5f7;
        }
        .app-title {
            font-size: 18px;
            font-weight: 800;
            color: #f5f5f7;
        }
        .app-subtitle {
            font-size: 10px;
            color: #8e8e93;
        }
        .headline {
            font-size: 22px;
            font-weight: 800;
            color: #f5f5f7;
        }
        .hint {
            font-size: 12px;
            color: #8e8e93;
        }
        button.hit {
            background: #ff453a;
            background-image: none;
            color: #ffffff;
            border: 1px solid rgba(255,255,255,0.14);
            box-shadow: 0 6px 18px rgba(255,69,58,0.28);
            border-radius: 14px;
            padding: 14px 28px;
            font-size: 15px;
            font-weight: 800;
            transition-property: background-color, color, box-shadow;
            transition-duration: 180ms;
            transition-timing-function: ease;
        }
        button.hit:hover {
            background: #ff6961;
            background-image: none;
            box-shadow: 0 8px 22px rgba(255,69,58,0.36);
        }
        button.hit:active {
            background: #d70015;
            background-image: none;
        }
        button.hit.hit-active {
            background: #ffffff;
            background-image: none;
            color: #ff453a;
        }
        button.reset {
            background: #2c2c2e;
            background-image: none;
            color: #f5f5f7;
            border: 1px solid rgba(255,255,255,0.08);
            box-shadow: none;
            border-radius: 12px;
            padding: 14px 20px;
            font-size: 13px;
            font-weight: 600;
            transition-property: background-color;
            transition-duration: 180ms;
            transition-timing-function: ease;
        }
        button.reset:hover {
            background: #3a3a3c;
            background-image: none;
        }
        .speed {
            font-size: 24px;
            font-weight: 800;
            color: #ff453a;
        }
        .status {
            font-size: 13px;
            color: #c7c7cc;
        }
        .tiny {
            font-size: 11px;
            color: #8e8e93;
        }
        progressbar > trough {
            background-color: #2c2c2e;
            border-radius: 5px;
            min-height: 10px;
        }
        progressbar > trough > progress {
            background-color: #ff453a;
            border-radius: 5px;
            min-height: 10px;
        }
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        display = Gdk.Display.get_default()
        if display is not None:
            # Выше пользовательского gtk.css (WhiteSur), иначе тема перекрывает стили.
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 10
            )

    def _build_ui(self):
        header = Gtk.HeaderBar()
        header.set_show_title_buttons(True)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        title = Gtk.Label(label="ПЛЕТЬ")
        title.add_css_class("app-title")
        title.set_xalign(0)
        subtitle = Gtk.Label(label="мотиватор жука-лимитоеда")
        subtitle.add_css_class("app-subtitle")
        subtitle.set_xalign(0)
        title_box.append(title)
        title_box.append(subtitle)
        header.set_title_widget(title_box)
        self.set_titlebar(header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        top.set_margin_top(14)
        top.set_margin_start(26)
        top.set_margin_end(26)
        headline = Gtk.Label(label="ОДИН УДАР — ПЛЮС К СКОРОСТИ")
        headline.add_css_class("headline")
        headline.set_xalign(0)
        hint = Gtk.Label(label="Жук не ест лимиты. Жук просто бежит быстрее.")
        hint.add_css_class("hint")
        hint.set_xalign(0)
        top.append(headline)
        top.append(hint)
        outer.append(top)

        self.scene.set_margin_start(22)
        self.scene.set_margin_end(22)
        self.scene.set_margin_top(8)
        outer.append(self.scene)

        self.bug = BugView(self.scene)
        self.bug.set_halign(Gtk.Align.FILL)
        self.bug.set_margin_start(22)
        self.bug.set_margin_end(22)
        outer.append(self.bug)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        controls.set_margin_start(26)
        controls.set_margin_end(26)
        controls.set_margin_top(12)

        self.hit_button = Gtk.Button(label="УДАРИТЬ ПЛЕТЬЮ")
        self.hit_button.add_css_class("hit")
        self.hit_button.connect("clicked", self._on_hit)

        self.reset_button = Gtk.Button(label="Сброс")
        self.reset_button.add_css_class("reset")
        self.reset_button.connect("clicked", self._on_reset)

        controls.append(self.hit_button)
        controls.append(self.reset_button)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        controls.append(spacer)

        speed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.speed_label = Gtk.Label(label="×1.0")
        self.speed_label.add_css_class("speed")
        self.speed_label.set_xalign(1)
        speed_caption = Gtk.Label(label="скорость жука")
        speed_caption.add_css_class("tiny")
        speed_caption.set_xalign(1)
        speed_box.append(self.speed_label)
        speed_box.append(speed_caption)
        controls.append(speed_box)
        outer.append(controls)

        self.progress = Gtk.ProgressBar()
        self.progress.set_fraction(0.0)
        self.progress.set_margin_start(26)
        self.progress.set_margin_end(26)
        self.progress.set_margin_top(8)
        outer.append(self.progress)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        status_row.set_margin_start(26)
        status_row.set_margin_end(26)
        status_row.set_margin_top(8)
        self.message = Gtk.Label(label="Жук на старте. Плеть ждёт.")
        self.message.add_css_class("status")
        self.message.set_xalign(0)
        self.message.set_hexpand(True)
        self.message.set_wrap(True)
        self.stats = Gtk.Label(label="Ударов: 0")
        self.stats.add_css_class("tiny")
        self.stats.set_xalign(1)
        status_row.append(self.message)
        status_row.append(self.stats)
        outer.append(status_row)

        footer = Gtk.Label(label="Пробел — удар · R — сброс · клик по сцене — тоже удар")
        footer.add_css_class("tiny")
        footer.set_xalign(0)
        footer.set_margin_start(26)
        footer.set_margin_end(26)
        footer.set_margin_top(8)
        footer.set_margin_bottom(14)
        outer.append(footer)

        self.set_child(outer)

        click = Gtk.GestureClick()
        click.set_button(1)
        click.connect("pressed", self._on_scene_click)
        self.scene.add_controller(click)

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.add_controller(key)

    def _update_ui(self, first=False):
        self.stats.set_text(f"Ударов: {self.hits}")
        self.scene.speed = self.speed
        self.scene.hits = self.hits
        if first:
            self.speed_label.set_text(f"×{self.speed:.1f}")
            self.progress.set_fraction(
                max(0.0, min(1.0, (self.speed - 1.0) / (MAX_SPEED - 1.0)))
            )
            if self.hits == 0:
                self.message.set_text("Жук на старте. Плеть ждёт.")
            else:
                self.message.set_text(f"Жук уже разогнан: {self.hits} ударов в истории.")

    def _on_ui_tick(self, _widget, _frame_clock):
        # Скорость, полоса и цифры догоняют жука плавно.
        delta = self.scene.shown_speed - self._ui_speed
        if abs(delta) > 0.0005:
            self._ui_speed += delta * 0.12
            self.progress.set_fraction(
                max(0.0, min(1.0, (self._ui_speed - 1.0) / (MAX_SPEED - 1.0)))
            )
            text = f"×{self._ui_speed:.1f}"
            if text != self._speed_text:
                self._speed_text = text
                self.speed_label.set_text(text)

        # Мягкое появление новой реплики.
        if self._msg_alpha < 1.0:
            self._msg_alpha = min(1.0, self._msg_alpha + 0.07)
            self.message.set_opacity(self._msg_alpha)
        return True

    def _set_message(self, text):
        self.message.set_text(text)
        self._msg_alpha = 0.0
        self.message.set_opacity(0.0)

    # ---------------------------------------------------------------- actions

    def _on_hit(self, *_args):
        self.whip()

    def _on_reset(self, *_args):
        self.reset()

    def _on_scene_click(self, _gesture, _n_press, _x, _y):
        self.whip()

    def _on_key(self, _controller, keyval, _keycode, _state):
        if keyval in (Gdk.KEY_space, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.whip()
            return True
        if keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self.reset()
            return True
        return False

    def whip(self):
        self.hits += 1
        self.speed = min(MAX_SPEED, 1.0 + self.hits * 0.12)
        self.scene.trigger()
        self._play_crack()
        self._update_ui()
        self._set_message(random.choice(MESSAGES))
        self._save_state()

        self.hit_button.add_css_class("hit-active")
        GLib.timeout_add(170, self._unflash_button)

    def _unflash_button(self):
        self.hit_button.remove_css_class("hit-active")
        return False

    def reset(self):
        self.hits = 0
        self.speed = 1.0
        self.scene.speed = 1.0
        self.scene.hits = 0
        self._update_ui()
        self._set_message("Сброс. Жук снова на старте.")
        self._save_state()

    def _play_crack(self):
        sound = os.path.join(self.base_dir, "assets", "crack.wav")
        if not os.path.exists(sound):
            return
        for player in ("paplay", "pw-play", "aplay"):
            exe = shutil.which(player)
            if not exe:
                continue
            try:
                subprocess.Popen(
                    [exe, sound],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception:
                continue


class WhipApp(Gtk.Application):
    def __init__(self, base_dir, smoke_test=False):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.base_dir = base_dir
        self.smoke_test = smoke_test

    def do_activate(self):
        win = WhipWindow(self, self.base_dir)
        win.present()
        if self.smoke_test:
            GLib.timeout_add(900, self._smoke_quit)
        # Небольшой режим демонстрации для проверки: PLET_DEMO=3 — три удара.
        try:
            demo = int(os.environ.get("PLET_DEMO", "0") or 0)
        except ValueError:
            demo = 0
        if demo > 0:
            def _demo_hits():
                for _ in range(demo):
                    win.whip()
                return False
            GLib.timeout_add(700, _demo_hits)

    def _smoke_quit(self):
        self.quit()
        return False


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    app = WhipApp(base_dir, smoke_test="--smoke-test" in sys.argv[1:])
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
