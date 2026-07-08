"""
Ağ işlemleri için yardımcı araçları barındırır.
"""

import socket
from utils.logger import logger

def get_local_ip() -> str:
    """
    Cihazın yerel ağdaki gerçek IP adresini bulur.
    
    Returns:
        str: Yerel IP adresi (Örn: 192.168.1.50)
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Gerçek bir bağlantı kurulmaz, sadece doğru ağ arayüzünü bulmak için hedef gösterilir.
        s.connect(('10.255.255.255', 1))
        IP = s.getsockname()[0]
    except Exception as e:
        logger.error(f"Yerel IP bulunamadı: {e}")
        IP = '127.0.0.1'
    finally:
        s.close()
    return IP