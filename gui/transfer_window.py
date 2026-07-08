"""
Dosya aktarımı sırasında açılan ilerleme penceresi.
"""

from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QProgressBar, QPushButton
from PySide6.QtCore import Qt
from gui.signals import signals

class TransferWindow(QDialog):
    def __init__(self, title="Dosya Transferi"):
        super().__init__()
        self.setWindowTitle(title)
        self.setFixedSize(350, 150)
        self.setWindowModality(Qt.WindowModality.NonModal)
        
        layout = QVBoxLayout()
        
        self.lbl_info = QLabel("Hazırlanıyor...")
        layout.addWidget(self.lbl_info)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)
        
        self.lbl_stats = QLabel("Hız: 0 MB/s | Kalan: Hesaplanıyor...")
        layout.addWidget(self.lbl_stats)
        
        self.btn_close = QPushButton("Arka Plana Al")
        self.btn_close.clicked.connect(self.hide)
        layout.addWidget(self.btn_close)
        
        self.setLayout(layout)
        
        # Sinyalleri bağla
        signals.transfer_started.connect(self.on_start)
        signals.transfer_progress.connect(self.on_progress)
        signals.transfer_finished.connect(self.on_finish)
        
        signals.receive_started.connect(self.on_receive_start)
        signals.receive_progress.connect(self.on_receive_progress)
        signals.receive_finished.connect(self.on_finish)

    def on_start(self, filename: str, total_size: int):
        self.total_size = total_size
        self.lbl_info.setText(f"Gönderiliyor: {filename}")
        self.progress_bar.setMaximum(total_size)
        self.progress_bar.setValue(0)
        self.show()

    def on_progress(self, transferred: int, speed: float, time_left: str):
        self.progress_bar.setValue(transferred)
        self.lbl_stats.setText(f"Hız: {speed:.1f} MB/s | Kalan: {time_left}")

    def on_receive_start(self, filename: str, total_size: int):
        self.total_size = total_size
        self.lbl_info.setText(f"Alınıyor: {filename}")
        self.progress_bar.setMaximum(total_size)
        self.progress_bar.setValue(0)
        self.lbl_stats.setText("Ağ üzerinden indiriliyor...")
        self.show()

    def on_receive_progress(self, transferred: int):
        self.progress_bar.setValue(transferred)

    def on_finish(self, msg: str):
        self.lbl_info.setText(msg)
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.lbl_stats.setText("Tamamlandı.")
        self.btn_close.setText("Kapat")