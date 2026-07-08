"""
İşletim sistemine göre otomatik başlatma (Autostart) işlemlerini yöneten modül.
"""

import sys
import os
from pathlib import Path
from utils.logger import logger

def set_autostart(enable: bool) -> None:
    """İşletim sistemini algılar ve autostart ayarını uygular."""
    try:
        if sys.platform == "win32":
            _set_autostart_windows(enable)
        elif sys.platform.startswith("linux"):
            _set_autostart_linux(enable)
    except Exception as e:
        logger.error(f"Otomatik başlatma ayarlanırken hata: {e}")

def _set_autostart_windows(enable: bool) -> None:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    app_name = "NetShareApp"
    exe_path = sys.executable
    script_path = os.path.abspath(sys.argv[0])
    # Programı arka planda başlatmak için komut
    command = f'"{exe_path}" "{script_path}"'

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_ALL_ACCESS) as key:
        if enable:
            winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, command)
            logger.info("Windows Başlangıç (Registry) kaydı eklendi.")
        else:
            try:
                winreg.DeleteValue(key, app_name)
                logger.info("Windows Başlangıç kaydı silindi.")
            except FileNotFoundError:
                pass

def _set_autostart_linux(enable: bool) -> None:
    autostart_dir = Path.home() / ".config" / "autostart"
    desktop_file = autostart_dir / "netshare.desktop"
    
    if enable:
        autostart_dir.mkdir(parents=True, exist_ok=True)
        exe_path = sys.executable
        script_path = os.path.abspath(sys.argv[0])
        
        content = f"""[Desktop Entry]
Type=Application
Name=NetShare
Comment=Yerel Ag KVM ve Dosya Paylasimi
Exec={exe_path} "{script_path}"
Terminal=false
Categories=Network;Utility;
"""
        with open(desktop_file, "w") as f:
            f.write(content)
        logger.info("Linux Başlangıç (.desktop) kaydı eklendi.")
    else:
        if desktop_file.exists():
            desktop_file.unlink()
            logger.info("Linux Başlangıç kaydı silindi.")