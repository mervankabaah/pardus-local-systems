"""
Pano (Clipboard) senkronizasyonunu sağlayan modül (Native PySide6 / Qt).
"""

from typing import Any
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QClipboard
from config.settings import config_manager
from gui.signals import signals
from utils.logger import logger

class ClipboardManager:
    """Panodaki (Ctrl+C) metinleri Qt eventleri ile izler ve diğer cihazlara gönderir."""
    
    def __init__(self, network_core: Any, discovery_manager: Any):
        self.network = network_core
        self.discovery = discovery_manager
        self.running = False
        self.last_content = ""
        self.clipboard: QClipboard = None
        
        # Kendi kodumuzla panoyu değiştirirken sonsuz döngüye girmeyi engellemek için bayrak
        self._is_setting_locally = False 

    def start(self) -> None:
        """PySide6 QClipboard'ı başlatır ve değişiklik sinyaline bağlanır."""
        if not config_manager.get("clipboard_sync", True):
            return
            
        self.running = True
        
        # Qt'nin dahili, performanslı pano nesnesini al
        self.clipboard = QApplication.clipboard()
        self.last_content = self.clipboard.text()
        
        # Pano değiştiğinde (Örn: Kullanıcı Ctrl+C yaptığında) otomatik tetiklenir! (While döngüsüne gerek kalmadı)
        self.clipboard.dataChanged.connect(self._on_clipboard_change)
        
        # Başka bilgisayardan pano verisi geldiğinde güvenle arayüz thread'inde işlemek için bağla
        signals.clipboard_received.connect(self._set_local_clipboard)
        
        logger.info("Pano (Clipboard) senkronizasyonu başlatıldı (Native Qt).")

    def _on_clipboard_change(self) -> None:
        """Kullanıcı kendi bilgisayarında bir şey kopyaladığında tetiklenir."""
        if not self.running or self._is_setting_locally:
            return
            
        current_content = self.clipboard.text()
        
        if current_content and current_content != self.last_content:
            self.last_content = current_content
            self._broadcast_clipboard(current_content)

    def _broadcast_clipboard(self, content: str) -> None:
        """Kopyalanan içeriği ağdaki diğer tüm cihazlara gönderir."""
        for target_pc in self.network.get_connected_devices():
            self.network.send_clipboard_data(target_pc, content)
            logger.info(f"Pano içeriği {target_pc} cihazına gönderildi.")

    def handle_incoming_event(self, data: dict) -> None:
        """Ağ üzerinden (başka PC'den) pano verisi geldiğinde ağ thread'inde tetiklenir."""
        content = data.get("content", "")
        source_pc = data.get("source_pc", "Bilinmeyen")
        
        if content and content != self.last_content:
            # Ana GUI (PySide6) thread'ine güvenli şekilde ilet
            signals.clipboard_received.emit(content, source_pc)

    def _set_local_clipboard(self, content: str, source_pc: str) -> None:
        """Gelen veriyi fiziksel olarak bu bilgisayarın panosuna yazar (Ana Thread'de çalışır)."""
        self._is_setting_locally = True # Biz kopyalıyoruz, karşıya tekrar gitmesin (Sonsuz döngü engeli)
        try:
            self.last_content = content
            self.clipboard.setText(content)
            logger.info(f"Panoya yeni veri eklendi (Kaynak: {source_pc})")
        except Exception as e:
            logger.error(f"Pano yazılırken hata: {e}")
        finally:
            self._is_setting_locally = False
