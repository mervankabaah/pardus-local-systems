"""
NetShare main entry point.
"""

import asyncio
import sys
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyle,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from clipboard.clipboard_manager import ClipboardManager
from config.settings import config_manager
from discovery.network_discovery import DiscoveryManager
from file_transfer.manager import FileManager
from gui.setup_window import SetupWindow
from gui.signals import signals
from gui.theme import apply_theme
from gui.transfer_window import TransferWindow
from input.keyboard_manager import KeyboardManager
from input.mouse_manager import MouseManager
from network.core import NetworkCore
from utils.autostart import set_autostart


POSITIONS = ("left", "right", "top", "bottom")
OPPOSITE_POSITIONS = {
    "left": "right",
    "right": "left",
    "top": "bottom",
    "bottom": "top",
}
POSITION_LABELS = {
    "left": "Sol",
    "right": "Sag",
    "top": "Yukari",
    "bottom": "Asagi",
}


class RemoteLockOverlay(QWidget):
    def __init__(self, network: NetworkCore, file_manager: FileManager):
        super().__init__()
        self.network = network
        self.file_manager = file_manager
        self.target_pc = None
        self.keep_top_timer = QTimer(self)
        self.keep_top_timer.setInterval(250)
        self.keep_top_timer.timeout.connect(self._keep_topmost)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowOpacity(0.01)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setAcceptDrops(True)
        self.setStyleSheet("background-color: black;")

    def begin(self, target_pc: str):
        self.target_pc = target_pc
        screen = QApplication.primaryScreen()
        if screen:
            self.setGeometry(screen.virtualGeometry())
        self.show()
        self.raise_()
        self.activateWindow()
        self._force_topmost()
        self.keep_top_timer.start()

    def end(self):
        self.target_pc = None
        self.keep_top_timer.stop()
        self.hide()

    def _keep_topmost(self):
        if not self.target_pc:
            return
        self.raise_()
        self._force_topmost()

    def _force_topmost(self):
        if sys.platform != "win32":
            return

        try:
            import ctypes

            hwnd = int(self.winId())
            HWND_TOPMOST = -1
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_SHOWWINDOW = 0x0040
            ctypes.windll.user32.SetWindowPos(
                hwnd,
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
            )
        except Exception:
            pass

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls() and self.target_pc:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent):
        if not self.target_pc or not self.network.is_connected(self.target_pc):
            event.ignore()
            return

        urls = event.mimeData().urls()
        if not urls:
            event.ignore()
            return

        file_path = urls[0].toLocalFile()
        if file_path:
            pos = event.position()
            drop_info = {
                "x_ratio": max(0.0, min(1.0, pos.x() / max(1, self.width()))),
                "y_ratio": max(0.0, min(1.0, pos.y() / max(1, self.height()))),
            }
            self.file_manager.start_transfer(file_path, self.target_pc, drop_info=drop_info)
            event.acceptProposedAction()

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def mouseMoveEvent(self, event):
        event.accept()

    def wheelEvent(self, event):
        event.accept()


class MainWindow(QMainWindow):
    def __init__(self, discovery: DiscoveryManager, network: NetworkCore, file_manager: FileManager):
        super().__init__()
        self.discovery = discovery
        self.network = network
        self.file_manager = file_manager
        self.device_items: dict[str, QListWidgetItem] = {}
        self.remote_overlay = RemoteLockOverlay(network, file_manager)

        self.setWindowTitle(f"NetShare - {config_manager.get('pc_name')}")
        self.setFixedSize(500, 390)
        self.setAcceptDrops(True)

        self.is_quitting = False

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self._setup_status_tab()
        self._setup_layout_tab()
        self._setup_settings_tab()

        self.transfer_window = TransferWindow()
        signals.connection_requested.connect(self.show_connection_request)
        signals.connection_status_changed.connect(self.on_connection_status_changed)
        signals.layout_sync_requested.connect(self.apply_remote_layout)
        signals.remote_control_started.connect(self.remote_overlay.begin)
        signals.remote_control_ended.connect(self.remote_overlay.end)
        signals.device_found.connect(self.update_device_lists)
        signals.device_lost.connect(self.remove_device_from_lists)

        self._setup_tray_icon()

    def _setup_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("NetShare calisiyor")

        tray_menu = QMenu()
        show_action = QAction("Arayuzu Goster", self)
        show_action.triggered.connect(self.show)
        tray_menu.addAction(show_action)

        quit_action = QAction("Cikis", self)
        quit_action.triggered.connect(self.quit_app)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()
        self.tray_icon.activated.connect(self._tray_activated)

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show()

    def closeEvent(self, event: QCloseEvent):
        if not self.is_quitting:
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "NetShare",
                "Uygulama arka planda calismaya devam ediyor.",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
        else:
            event.accept()

    def quit_app(self):
        self.is_quitting = True
        QApplication.quit()

    def _setup_status_tab(self):
        tab = QWidget()
        layout = QVBoxLayout()

        self.status_label = QLabel("Servisler calisiyor.\nAgda cihaz araniyor...")
        layout.addWidget(self.status_label)

        self.device_list = QListWidget()
        layout.addWidget(self.device_list)

        button_row = QHBoxLayout()
        self.connect_btn = QPushButton("Baglan")
        self.connect_btn.clicked.connect(self.request_selected_connection)
        self.disconnect_btn = QPushButton("Baglantiyi Kes")
        self.disconnect_btn.clicked.connect(self.disconnect_selected_device)
        self.refresh_btn = QPushButton("Yenile")
        self.refresh_btn.clicked.connect(self.refresh_devices)
        button_row.addWidget(self.connect_btn)
        button_row.addWidget(self.disconnect_btn)
        button_row.addWidget(self.refresh_btn)
        layout.addLayout(button_row)

        self.discovery_timer = QTimer(self)
        self.discovery_timer.setInterval(3000)
        self.discovery_timer.timeout.connect(self.refresh_devices)
        self.discovery_timer.start()

        tab.setLayout(layout)
        self.tabs.addTab(tab, "Durum")

    def _setup_layout_tab(self):
        tab = QWidget()
        layout = QFormLayout()
        self.layout_boxes = {
            "top": QComboBox(),
            "bottom": QComboBox(),
            "left": QComboBox(),
            "right": QComboBox(),
        }

        saved_layout = config_manager.get("layout", {})
        for pos, box in self.layout_boxes.items():
            box.addItem("Hicbiri")
            saved_pc = saved_layout.get(pos)
            if saved_pc:
                box.addItem(saved_pc)
                box.setCurrentText(saved_pc)
            layout.addRow(f"{pos.capitalize()} monitor:", box)

        save_btn = QPushButton("Yerlesimi Kaydet")
        save_btn.clicked.connect(self.save_layout)
        layout.addWidget(save_btn)
        tab.setLayout(layout)
        self.tabs.addTab(tab, "Yerlesim")

    def _setup_settings_tab(self):
        tab = QWidget()
        layout = QFormLayout()

        self.theme_box = QComboBox()
        self.theme_box.addItems(["Koyu (Dark)", "Acik (Light)"])
        self.theme_box.setCurrentText(config_manager.get("theme", "Koyu (Dark)"))
        layout.addRow("Tema:", self.theme_box)

        self.autostart_chk = QCheckBox("Bilgisayar acildiginda otomatik baslat")
        self.autostart_chk.setChecked(config_manager.get("autostart", False))
        layout.addRow("", self.autostart_chk)

        save_btn = QPushButton("Ayarlari Kaydet")
        save_btn.clicked.connect(self.save_settings)
        layout.addWidget(save_btn)

        tab.setLayout(layout)
        self.tabs.addTab(tab, "Ayarlar")

    def save_settings(self):
        theme = self.theme_box.currentText()
        autostart = self.autostart_chk.isChecked()

        config_manager.set("theme", theme)
        config_manager.set("autostart", autostart)

        apply_theme(QApplication.instance(), theme == "Koyu (Dark)")
        set_autostart(autostart)
        QMessageBox.information(self, "Basarili", "Ayarlar kaydedildi.")

    def update_device_lists(self, device_info: dict):
        pc_name = device_info["pc_name"]
        self.status_label.setText(f"Agda cihaz bulundu:\n{pc_name}")
        self._set_device_status(pc_name, "Cevrimici")
        self._add_device_to_layout_boxes(pc_name)

    def refresh_devices(self):
        self.discovery.refresh()
        for device_info in self.discovery.get_devices().values():
            self.update_device_lists(device_info)

    def _add_device_to_layout_boxes(self, pc_name: str):
        for box in self.layout_boxes.values():
            if box.findText(pc_name) == -1:
                box.addItem(pc_name)

    def remove_device_from_lists(self, pc_name: str):
        if self.network.is_connected(pc_name):
            self._set_device_status(pc_name, "Bagli")
            return

        item = self.device_items.pop(pc_name, None)
        if item:
            self.device_list.takeItem(self.device_list.row(item))

        for box in self.layout_boxes.values():
            index = box.findText(pc_name)
            if index != -1:
                box.removeItem(index)

    def _selected_device_name(self):
        items = self.device_list.selectedItems()
        if not items:
            return None
        return items[0].data(Qt.ItemDataRole.UserRole)

    def _set_device_status(self, pc_name: str, status: str):
        item = self.device_items.get(pc_name)
        if not item:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, pc_name)
            self.device_items[pc_name] = item
            self.device_list.addItem(item)
        item.setText(f"{pc_name} - {status}")

    def request_selected_connection(self):
        pc_name = self._selected_device_name()
        if not pc_name:
            QMessageBox.warning(self, "Cihaz secilmedi", "Baglanmak icin listeden bir cihaz sec.")
            return
        if self.network.is_connected(pc_name):
            QMessageBox.information(self, "Zaten bagli", f"{pc_name} zaten bagli.")
            return

        layout_position = self._ensure_device_layout_position(pc_name)
        if not layout_position:
            return
        self.network.request_connection(pc_name, layout_position)

    def disconnect_selected_device(self):
        pc_name = self._selected_device_name()
        if not pc_name:
            QMessageBox.warning(self, "Cihaz secilmedi", "Baglantiyi kesmek icin listeden bir cihaz sec.")
            return
        self.network.disconnect(pc_name)

    def on_connection_status_changed(self, pc_name: str, status: str):
        self._set_device_status(pc_name, status)
        self._add_device_to_layout_boxes(pc_name)
        self.status_label.setText(f"{pc_name}: {status}")

    def _find_layout_position(self, pc_name: str):
        layout = config_manager.get("layout", {})
        for position in POSITIONS:
            if layout.get(position) == pc_name:
                return position
        return None

    def _ensure_device_layout_position(self, pc_name: str):
        existing_position = self._find_layout_position(pc_name)
        if existing_position:
            return existing_position

        labels = [POSITION_LABELS[position] for position in POSITIONS]
        selected_label, ok = QInputDialog.getItem(
            self,
            "Ekran Konumu",
            f"{pc_name} bu bilgisayarin hangi tarafinda?",
            labels,
            1,
            False,
        )
        if not ok:
            return None

        selected_position = next(
            position for position, label in POSITION_LABELS.items()
            if label == selected_label
        )
        self._set_layout_position(pc_name, selected_position)
        return selected_position

    def _set_layout_position(self, pc_name: str, position: str):
        if position not in POSITIONS:
            return

        self._add_device_to_layout_boxes(pc_name)
        layout = config_manager.get("layout", {}).copy()
        for key in POSITIONS:
            if layout.get(key) == pc_name:
                layout[key] = None
            if self.layout_boxes[key].currentText() == pc_name:
                self.layout_boxes[key].setCurrentText("Hicbiri")

        layout[position] = pc_name
        self.layout_boxes[position].setCurrentText(pc_name)
        config_manager.set("layout", layout)

    def apply_remote_layout(self, pc_name: str, position: str):
        self._set_layout_position(pc_name, position)
        self.status_label.setText(f"{pc_name}: Bagli, konum {POSITION_LABELS.get(position, position)}")

    def save_layout(self):
        new_layout = {
            key: box.currentText() if box.currentText() != "Hicbiri" else None
            for key, box in self.layout_boxes.items()
        }
        config_manager.set("layout", new_layout)
        QMessageBox.information(self, "Basarili", "Ekran yerlesimi kaydedildi.")

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if not urls:
            return

        connected_devices = self.network.get_connected_devices()
        if not connected_devices:
            QMessageBox.warning(self, "Hata", "Dosya gondermek icin once bir cihaza baglan.")
            return

        file_path = urls[0].toLocalFile()
        target_pc = connected_devices[0]
        reply = QMessageBox.question(
            self,
            "Dosya Transferi",
            f"Bu dosyayi '{target_pc}' cihazina gondermek istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.file_manager.start_transfer(file_path, target_pc)

    def show_connection_request(self, pc_name: str, ip: str, remote_layout_position: str):
        self._set_device_status(pc_name, "Istek geldi")
        self._add_device_to_layout_boxes(pc_name)
        self.show()
        reply = QMessageBox.question(
            self,
            "Baglanti Istegi",
            f"{pc_name} ({ip}) bu cihaza baglanmak istiyor. Kabul edilsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        accepted = reply == QMessageBox.StandardButton.Yes
        if accepted and remote_layout_position in OPPOSITE_POSITIONS:
            self._set_layout_position(pc_name, OPPOSITE_POSITIONS[remote_layout_position])
        self.network.respond_connection_request(pc_name, accepted)


def run_asyncio_loop(network_core: NetworkCore):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    network_core.loop = loop
    loop.create_task(network_core.start_server())
    loop.run_forever()


def main() -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    is_dark = config_manager.get("theme", "Koyu (Dark)") == "Koyu (Dark)"
    apply_theme(app, is_dark)

    if not config_manager.get("pc_name"):
        setup_win = SetupWindow()
        setup_win.show()
        app.exec()
        if not config_manager.get("pc_name"):
            sys.exit(0)

    discovery = DiscoveryManager()
    discovery.start_advertising()
    discovery.start_browsing()
    discovery.refresh()

    network = NetworkCore(discovery_manager=discovery)
    file_manager = FileManager(network, discovery)
    network.file_manager = file_manager

    keyboard_manager = KeyboardManager(network)
    clipboard_manager = ClipboardManager(network, discovery)
    clipboard_manager.start()

    mouse_manager = MouseManager(network, discovery, keyboard_manager)
    mouse_manager.start()

    network.mouse_manager = mouse_manager
    network.keyboard_manager = keyboard_manager
    network.clipboard_manager = clipboard_manager

    async_thread = threading.Thread(target=run_asyncio_loop, args=(network,), daemon=True)
    async_thread.start()

    main_window = MainWindow(discovery, network, file_manager)
    main_window.show()

    exit_code = app.exec()

    mouse_manager.cancel_remote_control()
    discovery.stop()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
