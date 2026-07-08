"""
Loglama sistemini yöneten modül.
Konsol ve dosyaya eşzamanlı loglama yapar.
"""

import logging
import sys
from pathlib import Path

def get_logger(name: str = "NetShareApp") -> logging.Logger:
    """
    Proje genelinde kullanılacak standart logger nesnesini oluşturur ve döndürür.
    
    Args:
        name (str): Logger adı.
        
    Returns:
        logging.Logger: Yapılandırılmış logger nesnesi.
    """
    logger = logging.getLogger(name)
    
    # Eğer daha önce handler eklendiyse tekrar ekleme (çoklu çağrılarda duplicate log önleme)
    if not logger.handlers:
        logger.setLevel(logging.DEBUG)
        
        # Log formatı
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        # Konsol çıktısı
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        
        # Dosya çıktısı
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)
        file_handler = logging.FileHandler(log_dir / "app.log", encoding='utf-8')
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        
        logger.addHandler(console_handler)
        logger.addHandler(file_handler)
        
    return logger

logger = get_logger()