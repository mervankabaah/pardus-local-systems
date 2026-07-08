"""
İlk kurulum (First Run) arayüzünü barındıran modül.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox
)
from PySide6.QtCore import Qt
from config.settings import config_manager
from utils.logger import logger

class SetupWindow(QWidget):
    """İlk çalıştırmada bilgisayar adını almak için kullanılan pencere."""
    
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("İlk Kurulum")
        self.setFixedSize(350, 150)
        self._setup_ui()
        logger.info("Setup penceresi başlatıldı.")

    def _setup_ui(self) -> None:
        """Arayüz elemanlarını oluşturur ve yerleştirir."""
        layout = QVBoxLayout()

        self.label = QLabel("Bu bilgisayarın adını giriniz:")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Örn: Pardus-PC veya Windows11")
        layout.addWidget(self.name_input)

        self.save_button = QPushButton("Kaydet ve Başla")
        self.save_button.clicked.connect(self._save_pc_name)
        layout.addWidget(self.save_button)

        self.setLayout(layout)

    def _save_pc_name(self) -> None:
        """Girilen ismi doğrular ve konfigürasyona kaydeder."""
        pc_name = self.name_input.text().strip()
        
        if not pc_name:
            QMessageBox.warning(self, "Hata", "Bilgisayar adı boş bırakılamaz!")
            return
            
        if len(pc_name) < 3:
            QMessageBox.warning(self, "Hata", "Bilgisayar adı en az 3 karakter olmalıdır.")
            return

        # İsmi kaydet
        config_manager.set("pc_name", pc_name)
        
        # Varsayılan diğer ayarları da oluşturalım
        config_manager.set("port", 24800)
        config_manager.set("clipboard_sync", True)
        config_manager.set("file_sharing", True)
        config_manager.save_config()

        logger.info(f"Bilgisayar adı kaydedildi: {pc_name}")
        
        QMessageBox.information(self, "Başarılı", "Kurulum tamamlandı. Uygulama başlatılıyor.")
        self.close()