"""
Klavye hareketlerini dinleyen ve ağ üzerinden diğer cihaza yönlendiren modül.
"""

from pynput import keyboard
from typing import Any, Optional
from utils.logger import logger

class KeyboardManager:
    """Klavye girişlerini yönetir ve uzak cihaza aktarır."""
    
    def __init__(self, network_core: Any):
        self.network = network_core
        self.controller = keyboard.Controller()
        
        self.target_pc: Optional[str] = None
        self.listener: Optional[keyboard.Listener] = None

    def start_forwarding(self, target_pc: str) -> None:
        """Fare başka ekrana geçtiğinde klavyeyi oraya yönlendirmeye başlar."""
        if self.listener:
            self.stop_forwarding()

        self.target_pc = target_pc
        
        # suppress=True ile klavyenin kendi (fiziksel) bilgisayarımızda yazmasını engelliyoruz
        self.listener = keyboard.Listener(
            on_press=self._on_press,
            on_release=self._on_release,
            suppress=True
        )
        self.listener.start()
        logger.info(f"Klavye girdileri {target_pc} cihazına yönlendiriliyor...")

    def stop_forwarding(self) -> None:
        """Fare geri döndüğünde klavye yönlendirmesini durdurur."""
        if self.listener:
            self.listener.stop()
            self.listener = None
        self.target_pc = None
        logger.info("Klavye kontrolü kendi bilgisayarımıza geri döndü.")

    def _on_press(self, key: Any) -> None:
        self._send_key_event(key, "PRESS")

    def _on_release(self, key: Any) -> None:
        self._send_key_event(key, "RELEASE")

    def _send_key_event(self, key: Any, action: str) -> None:
        """Tuş olayını paketleyip ağ üzerinden gönderir."""
        if not self.target_pc:
            return

        try:
            # Karakter tuşu ise (A, B, C, 1, 2)
            key_data = {"char": key.char, "is_special": False}
        except AttributeError:
            # Özel tuş ise (Shift, Ctrl, Enter)
            key_data = {"char": key.name, "is_special": True}

        self.network.send_keyboard_data(self.target_pc, action, **key_data)

    def handle_incoming_event(self, data: dict) -> None:
        """Ağdan gelen (diğer PC'nin gönderdiği) tuş olaylarını simüle eder (yazar)."""
        action = data.get("action")
        is_special = data.get("is_special")
        char_val = data.get("char")

        try:
            if is_special:
                key = getattr(keyboard.Key, char_val)
            else:
                key = char_val

            if action == "PRESS":
                self.controller.press(key)
            elif action == "RELEASE":
                self.controller.release(key)
        except Exception as e:
            logger.debug(f"Tuş simülasyon hatası ({char_val}): {e}")
