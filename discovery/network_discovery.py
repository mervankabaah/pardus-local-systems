"""
ZeroConf/mDNS discovery service for NetShare peers.
"""

import json
import socket
import threading
from typing import Any, Callable, Dict

from zeroconf import ServiceBrowser, ServiceInfo, ServiceListener, Zeroconf

from config.settings import config_manager
from gui.signals import signals
from utils.logger import logger
from utils.network_utils import get_local_ip


SERVICE_TYPE = "_netshare._tcp.local."
PROBE_PORT = 24801
PROBE_DISCOVER = "NETSHARE_DISCOVER"
PROBE_REPLY = "NETSHARE_REPLY"


class DeviceListener(ServiceListener):
    def __init__(self, on_device_found: Callable, on_device_lost: Callable) -> None:
        self.on_device_found = on_device_found
        self.on_device_lost = on_device_lost

    def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        info = zc.get_service_info(type_, name)
        if not info:
            return

        addresses = info.parsed_addresses()
        ip_address = addresses[0] if addresses else ""
        pc_name = name.replace(f".{SERVICE_TYPE}", "")

        if not ip_address or pc_name == config_manager.get("pc_name"):
            return

        device_info = {
            "pc_name": pc_name,
            "ip": ip_address,
            "port": info.port,
            "status": "Cevrimici",
        }
        logger.info(f"Yeni cihaz bulundu: {pc_name} ({ip_address}:{info.port})")
        self.on_device_found(device_info)

    def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        pc_name = name.replace(f".{SERVICE_TYPE}", "")
        if pc_name == config_manager.get("pc_name"):
            return

        logger.info(f"Cihaz agdan ayrildi: {pc_name}")
        self.on_device_lost(pc_name)

    def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
        self.add_service(zc, type_, name)


class DiscoveryManager:
    def __init__(self) -> None:
        self.zeroconf = Zeroconf()
        self.browser = None
        self.service_info = None
        self.discovered_devices: Dict[str, Dict[str, Any]] = {}
        self.probe_socket = None
        self.probe_running = False
        self.probe_thread = None

    def start_advertising(self) -> None:
        pc_name = config_manager.get("pc_name")
        port = config_manager.get("port", 24800)
        local_ip = get_local_ip()
        ip_bytes = socket.inet_aton(local_ip)

        self.service_info = ServiceInfo(
            SERVICE_TYPE,
            f"{pc_name}.{SERVICE_TYPE}",
            addresses=[ip_bytes],
            port=port,
            properties={"app": "NetShare", "version": "1.0"},
            server=f"{pc_name}.local.",
        )
        self.zeroconf.register_service(self.service_info)
        logger.info(f"Yayin baslatildi: {pc_name} [{local_ip}:{port}]")
        self.start_probe_server()

    def start_browsing(self) -> None:
        if self.browser:
            return

        listener = DeviceListener(self._on_device_found, self._on_device_lost)
        self.browser = ServiceBrowser(self.zeroconf, SERVICE_TYPE, listener)
        logger.info("Ag taramasi baslatildi.")

    def refresh(self) -> None:
        try:
            if self.browser:
                self.browser.cancel()
                self.browser = None
        except Exception as e:
            logger.debug(f"Ag taramasi yenilenirken hata: {e}")

        self.start_browsing()
        self.broadcast_probe()

    def start_probe_server(self) -> None:
        if self.probe_running:
            return

        self.probe_running = True
        self.probe_thread = threading.Thread(target=self._probe_loop, daemon=True)
        self.probe_thread.start()

    def _probe_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.5)
        try:
            sock.bind(("", PROBE_PORT))
        except OSError as e:
            logger.error(f"UDP kesif portu acilamadi: {e}")
            self.probe_running = False
            sock.close()
            return

        self.probe_socket = sock
        while self.probe_running:
            try:
                payload, addr = sock.recvfrom(4096)
                message = json.loads(payload.decode("utf-8"))
                self._handle_probe_message(message, addr)
            except socket.timeout:
                continue
            except OSError:
                break
            except Exception as e:
                logger.debug(f"UDP kesif mesaji okunamadi: {e}")

        sock.close()

    def _handle_probe_message(self, message: dict, addr: tuple[str, int]) -> None:
        pc_name = message.get("pc_name")
        if not pc_name or pc_name == config_manager.get("pc_name"):
            return

        self._on_device_found({
            "pc_name": pc_name,
            "ip": addr[0],
            "port": int(message.get("port", config_manager.get("port", 24800))),
            "status": "Cevrimici",
        })

        if message.get("type") == PROBE_DISCOVER and self.probe_socket:
            self._send_probe_reply(addr)

    def broadcast_probe(self) -> None:
        self._send_probe(("255.255.255.255", PROBE_PORT), PROBE_DISCOVER)

    def _send_probe_reply(self, addr: tuple[str, int]) -> None:
        self._send_probe(addr, PROBE_REPLY)

    def _send_probe(self, addr: tuple[str, int], message_type: str) -> None:
        sock = self.probe_socket
        if not sock:
            return

        message = {
            "type": message_type,
            "pc_name": config_manager.get("pc_name"),
            "port": config_manager.get("port", 24800),
        }
        try:
            sock.sendto(json.dumps(message).encode("utf-8"), addr)
        except Exception as e:
            logger.debug(f"UDP kesif mesaji gonderilemedi: {e}")

    def _on_device_found(self, device_info: dict) -> None:
        self.discovered_devices[device_info["pc_name"]] = device_info
        signals.device_found.emit(device_info)

    def _on_device_lost(self, pc_name: str) -> None:
        if pc_name in self.discovered_devices:
            del self.discovered_devices[pc_name]
            signals.device_lost.emit(pc_name)

    def get_devices(self) -> Dict[str, Dict[str, Any]]:
        return dict(self.discovered_devices)

    def stop(self) -> None:
        self.probe_running = False
        if self.probe_socket:
            try:
                self.probe_socket.close()
            except OSError:
                pass
            self.probe_socket = None
        if self.browser:
            self.browser.cancel()
            self.browser = None
        if self.service_info:
            self.zeroconf.unregister_service(self.service_info)
        self.zeroconf.close()
        logger.info("Ag kesif servisi durduruldu.")
