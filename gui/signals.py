"""
PySide6 Thread-Safe sinyallerini barındırır.
"""

from PySide6.QtCore import QObject, Signal

class AppSignals(QObject):
    connection_requested = Signal(str, str, str)
    connection_status_changed = Signal(str, str)
    layout_sync_requested = Signal(str, str)
    remote_control_started = Signal(str)
    remote_control_ended = Signal()
    network_status = Signal(str)
    device_found = Signal(dict)
    device_lost = Signal(str)
    
    transfer_started = Signal(str, int)
    transfer_progress = Signal(int, float, str)
    transfer_finished = Signal(str)
    
    receive_started = Signal(str, int)
    receive_progress = Signal(int)
    receive_finished = Signal(str)
    
    # YENİ: Pano güncelleme sinyali
    clipboard_received = Signal(str, str)

signals = AppSignals()
