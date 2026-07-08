"""
Uygulama ayarlarını (config.json) yöneten modül.
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional
from utils.logger import logger

CONFIG_FILE = Path("config.json")

class ConfigManager:
    """Uygulama ayarlarını okuma ve yazma işlemlerini yönetir."""
    
    def __init__(self) -> None:
        self.config: Dict[str, Any] = self._load_config()

    def _load_config(self) -> Dict[str, Any]:
        """config.json dosyasını okur, yoksa boş döner."""
        if not CONFIG_FILE.exists():
            logger.info("config.json bulunamadı. Yeni oluşturulacak.")
            return {}
        
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            logger.error(f"Config dosyası okunamadı: {e}")
            return {}

    def save_config(self) -> bool:
        """Mevcut ayarları config.json dosyasına yazar."""
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
            logger.info("Ayarlar config.json dosyasına kaydedildi.")
            return True
        except IOError as e:
            logger.error(f"Config dosyası kaydedilemedi: {e}")
            return False

    def get(self, key: str, default: Any = None) -> Any:
        """Belirtilen anahtara ait değeri döndürür."""
        return self.config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Belirtilen anahtara değer atar ve kaydeder."""
        self.config[key] = value
        self.save_config()

# Proje genelinde kullanılacak config nesnesi
config_manager = ConfigManager()