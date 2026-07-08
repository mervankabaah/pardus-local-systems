"""
Mouse forwarding and edge switching.
"""

import sys
import time
from typing import Any, Optional

import pyautogui
from pynput import mouse

from config.settings import config_manager
from gui.signals import signals
from utils.logger import logger


EDGE_MARGIN = 1
WARP_MARGIN = 70
SUPPRESS_SECONDS = 0.08

pyautogui.PAUSE = 0
pyautogui.FAILSAFE = False


class MouseManager:
    def __init__(self, network_core: Any, discovery_manager: Any, keyboard_manager: Any):
        self.network = network_core
        self.discovery = discovery_manager
        self.keyboard = keyboard_manager
        self.controller = mouse.Controller()

        self.screen_width, self.screen_height = pyautogui.size()
        self.center_x = self.screen_width // 2
        self.center_y = self.screen_height // 2

        self.is_remote = False
        self.target_pc: Optional[str] = None
        self.remote_controller_pc: Optional[str] = None
        self.remote_entry_edge: Optional[str] = None

        self.listener: Optional[mouse.Listener] = None
        self._last_local_pos: Optional[tuple[int, int]] = None
        self._suppress_until = 0.0
        self._cursor_hidden = False

    def start(self) -> None:
        self.listener = mouse.Listener(
            on_move=self._on_move,
            on_click=self._on_click,
            on_scroll=self._on_scroll,
        )
        self.listener.start()
        logger.info(f"Fare dinleyicisi baslatildi. Cozunurluk: {self.screen_width}x{self.screen_height}")

    def cancel_remote_control(self) -> None:
        was_remote = self.is_remote
        self.is_remote = False
        self.target_pc = None
        self._last_local_pos = None
        self._show_local_cursor()
        if was_remote:
            signals.remote_control_ended.emit()
        if self.keyboard:
            self.keyboard.stop_forwarding()

    def _on_move(self, x: float, y: float) -> None:
        if time.monotonic() < self._suppress_until:
            return

        x_i = int(x)
        y_i = int(y)

        if self.is_remote:
            if not self.target_pc or not self.network.is_connected(self.target_pc):
                self.cancel_remote_control()
                return

            if self._last_local_pos is None:
                self._last_local_pos = (x_i, y_i)
                return

            last_x, last_y = self._last_local_pos
            dx = x_i - last_x
            dy = y_i - last_y
            if dx or dy:
                self.network.send_mouse_data(self.target_pc, "MOVE", dx=dx, dy=dy)

            self._last_local_pos = (x_i, y_i)
            if self._is_near_local_edge(x_i, y_i):
                self._warp_local_cursor(self.center_x, self.center_y)
            return

        if self.remote_controller_pc:
            return

        self._check_edges(x_i, y_i)

    def _is_near_local_edge(self, x: int, y: int) -> bool:
        return (
            x <= WARP_MARGIN
            or x >= self.screen_width - WARP_MARGIN
            or y <= WARP_MARGIN
            or y >= self.screen_height - WARP_MARGIN
        )

    def _warp_local_cursor(self, x: int, y: int) -> None:
        self._suppress_generated_motion()
        self.controller.position = (x, y)
        self._last_local_pos = (x, y)

    def _suppress_generated_motion(self) -> None:
        self._suppress_until = max(self._suppress_until, time.monotonic() + SUPPRESS_SECONDS)

    def _check_edges(self, x: int, y: int) -> None:
        layout = config_manager.get("layout", {})
        target = None
        entry_edge = None
        cross_pos = 0

        if x >= self.screen_width - EDGE_MARGIN and layout.get("right"):
            target = layout.get("right")
            entry_edge = "left"
            cross_pos = y
            cross_ratio = self._ratio(y, self.screen_height)
        elif x <= EDGE_MARGIN and layout.get("left"):
            target = layout.get("left")
            entry_edge = "right"
            cross_pos = y
            cross_ratio = self._ratio(y, self.screen_height)
        elif y <= EDGE_MARGIN and layout.get("top"):
            target = layout.get("top")
            entry_edge = "bottom"
            cross_pos = x
            cross_ratio = self._ratio(x, self.screen_width)
        elif y >= self.screen_height - EDGE_MARGIN and layout.get("bottom"):
            target = layout.get("bottom")
            entry_edge = "top"
            cross_pos = x
            cross_ratio = self._ratio(x, self.screen_width)
        else:
            cross_ratio = 0.5

        if target and self.network.is_connected(target):
            self._switch_to_remote(target, entry_edge, cross_pos, cross_ratio)

    def _switch_to_remote(self, target_pc: str, entry_edge: str, cross_pos: int, cross_ratio: float) -> None:
        logger.info(f"Fare {target_pc} cihazina geciyor...")
        self.is_remote = True
        self.target_pc = target_pc
        self._last_local_pos = None
        self._hide_local_cursor()
        signals.remote_control_started.emit(target_pc)

        self.network.send_mouse_data(
            target_pc,
            "SWITCH",
            edge=entry_edge,
            pos=cross_pos,
            pos_ratio=cross_ratio,
        )
        self._warp_local_cursor(self.center_x, self.center_y)

        if self.keyboard:
            self.keyboard.start_forwarding(target_pc)

    def _on_click(self, x: float, y: float, button: mouse.Button, pressed: bool) -> None:
        if self.is_remote and self.target_pc:
            btn_name = button.name
            action = "PRESS" if pressed else "RELEASE"
            self.network.send_mouse_data(self.target_pc, "CLICK", button=btn_name, action=action)

    def _on_scroll(self, x: float, y: float, dx: float, dy: float) -> None:
        if self.is_remote and self.target_pc:
            self.network.send_mouse_data(self.target_pc, "SCROLL", dx=dx, dy=dy)

    def handle_incoming_event(self, data: dict) -> None:
        event_type = data.get("event")
        source_pc = data.get("source_pc")

        if event_type == "MOVE":
            self._suppress_generated_motion()
            self.controller.move(int(data.get("dx", 0)), int(data.get("dy", 0)))
            self._suppress_generated_motion()

            current_x, current_y = self.controller.position
            self._check_return_edge(int(current_x), int(current_y), source_pc)
            return

        if event_type == "SWITCH":
            self.remote_controller_pc = source_pc
            self.remote_entry_edge = data.get("edge")
            self._set_cursor_at_edge(
                self.remote_entry_edge,
                int(data.get("pos", 0)),
                data.get("pos_ratio"),
            )
            logger.info(f"Fare bu ekrana giris yapti: {source_pc}")
            return

        if event_type == "RETURN":
            edge = data.get("edge")
            pos = int(data.get("pos", self.center_y))
            self.cancel_remote_control()
            self._set_cursor_at_edge(edge, pos, data.get("pos_ratio"))
            logger.info("Fare kontrolu kendi ekranimiza geri dondu.")
            return

        if event_type == "CLICK":
            btn = getattr(mouse.Button, data.get("button", "left"))
            if data.get("action") == "PRESS":
                self.controller.press(btn)
            else:
                self.controller.release(btn)
            return

        if event_type == "SCROLL":
            self.controller.scroll(int(data.get("dx", 0)), int(data.get("dy", 0)))

    def _set_cursor_at_edge(self, edge: Optional[str], pos: int, pos_ratio: Any = None) -> None:
        ratio = self._safe_ratio(pos_ratio)
        if edge == "left":
            x = EDGE_MARGIN + 1
            y = self._position_from_ratio(pos, ratio, self.screen_height)
        elif edge == "right":
            x = self.screen_width - EDGE_MARGIN - 2
            y = self._position_from_ratio(pos, ratio, self.screen_height)
        elif edge == "top":
            x = self._position_from_ratio(pos, ratio, self.screen_width)
            y = EDGE_MARGIN + 1
        elif edge == "bottom":
            x = self._position_from_ratio(pos, ratio, self.screen_width)
            y = self.screen_height - EDGE_MARGIN - 2
        else:
            x = self.center_x
            y = self.center_y

        self._suppress_generated_motion()
        self.controller.position = (x, y)

    def _check_return_edge(self, x: int, y: int, source_pc: Optional[str]) -> None:
        if not source_pc or source_pc != self.remote_controller_pc:
            return

        edge = None
        pos = 0
        pos_ratio = 0.5
        if self.remote_entry_edge == "left" and x <= EDGE_MARGIN:
            edge = "right"
            pos = y
            pos_ratio = self._ratio(y, self.screen_height)
        elif self.remote_entry_edge == "right" and x >= self.screen_width - EDGE_MARGIN:
            edge = "left"
            pos = y
            pos_ratio = self._ratio(y, self.screen_height)
        elif self.remote_entry_edge == "top" and y <= EDGE_MARGIN:
            edge = "bottom"
            pos = x
            pos_ratio = self._ratio(x, self.screen_width)
        elif self.remote_entry_edge == "bottom" and y >= self.screen_height - EDGE_MARGIN:
            edge = "top"
            pos = x
            pos_ratio = self._ratio(x, self.screen_width)

        if edge:
            self.network.send_mouse_data(source_pc, "RETURN", edge=edge, pos=pos, pos_ratio=pos_ratio)
            self.remote_controller_pc = None
            self.remote_entry_edge = None

    @staticmethod
    def _clamp(value: int, minimum: int, maximum: int) -> int:
        return max(minimum, min(maximum, value))

    @staticmethod
    def _ratio(value: int, size: int) -> float:
        if size <= 1:
            return 0.5
        return max(0.0, min(1.0, value / float(size - 1)))

    def _position_from_ratio(self, fallback_pos: int, ratio: Optional[float], size: int) -> int:
        minimum = EDGE_MARGIN + 1
        maximum = size - EDGE_MARGIN - 2
        if ratio is None:
            return self._clamp(fallback_pos, minimum, maximum)
        return self._clamp(round(ratio * (size - 1)), minimum, maximum)

    @staticmethod
    def _safe_ratio(value: Any) -> Optional[float]:
        try:
            if value is None:
                return None
            return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            return None

    def _hide_local_cursor(self) -> None:
        if self._cursor_hidden or sys.platform != "win32":
            return

        try:
            import ctypes

            while ctypes.windll.user32.ShowCursor(False) >= 0:
                pass
            self._cursor_hidden = True
        except Exception as e:
            logger.debug(f"Yerel imlec gizlenemedi: {e}")

    def _show_local_cursor(self) -> None:
        if not self._cursor_hidden or sys.platform != "win32":
            return

        try:
            import ctypes

            while ctypes.windll.user32.ShowCursor(True) < 0:
                pass
            self._cursor_hidden = False
        except Exception as e:
            logger.debug(f"Yerel imlec geri gosterilemedi: {e}")
