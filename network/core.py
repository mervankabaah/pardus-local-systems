"""
Async TCP communication core for discovery-approved NetShare peers.
"""

import asyncio
import json
import ssl
import struct
from typing import Any, Dict, Optional

from config.settings import config_manager
from gui.signals import signals
from security.cert_manager import get_cert_paths
from utils.logger import logger


CONTROL_MESSAGES = {"CONNECTION_REQUEST", "CONNECTION_RESPONSE", "DISCONNECT"}
OPPOSITE_POSITIONS = {
    "left": "right",
    "right": "left",
    "top": "bottom",
    "bottom": "top",
}


class NetworkCore:
    def __init__(self, discovery_manager: Any = None) -> None:
        self.server: Optional[asyncio.AbstractServer] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.discovery = discovery_manager

        self.active_connections: Dict[str, asyncio.StreamWriter] = {}
        self.connection_read_tasks: Dict[str, asyncio.Task] = {}
        self.connected_devices: set[str] = set()
        self.known_peers: Dict[str, Dict[str, Any]] = {}

        self.mouse_manager = None
        self.keyboard_manager = None
        self.clipboard_manager = None
        self.file_manager = None

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter
    ) -> None:
        addr = writer.get_extra_info("peername")
        logger.info(f"Yeni baglanti kabul edildi: {addr}")

        try:
            while True:
                length_bytes = await reader.readexactly(4)
                message_length = struct.unpack("!I", length_bytes)[0]
                data = await reader.readexactly(message_length)
                message = json.loads(data.decode("utf-8"))

                msg_type = message.get("type")
                source_pc = message.get("source_pc")
                if source_pc:
                    existing = self.active_connections.get(source_pc)
                    if not existing or existing.is_closing():
                        self.active_connections[source_pc] = writer

                if msg_type in CONTROL_MESSAGES:
                    self._handle_control_message(msg_type, source_pc, message, addr)
                    continue

                if not source_pc or source_pc not in self.connected_devices:
                    logger.debug(f"Eslesmemis cihazdan gelen mesaj yok sayildi: {source_pc} ({msg_type})")
                    continue

                if msg_type == "MOUSE" and self.mouse_manager:
                    self.mouse_manager.handle_incoming_event(message)
                elif msg_type == "KEYBOARD" and self.keyboard_manager:
                    self.keyboard_manager.handle_incoming_event(message)
                elif msg_type == "CLIPBOARD" and self.clipboard_manager:
                    self.clipboard_manager.handle_incoming_event(message)
                elif msg_type == "FILE_META" and self.file_manager:
                    await self.file_manager.handle_incoming_meta(message)
                elif msg_type == "FILE_CHUNK" and self.file_manager:
                    await self.file_manager.handle_incoming_chunk(message)
        except asyncio.IncompleteReadError:
            pass
        except Exception as e:
            logger.error(f"Istemci okunurken hata: {e}")
        finally:
            writer.close()
            await writer.wait_closed()
            for pc_name, active_writer in list(self.active_connections.items()):
                if active_writer is writer:
                    self.active_connections.pop(pc_name, None)
                    self.connection_read_tasks.pop(pc_name, None)

    def _handle_control_message(
        self,
        msg_type: str,
        source_pc: Optional[str],
        message: dict,
        addr: Any
    ) -> None:
        if not source_pc:
            return

        if msg_type == "CONNECTION_REQUEST":
            peer_ip = addr[0] if addr else message.get("source_ip", "")
            peer_port = int(message.get("source_port", config_manager.get("port", 24800)))
            layout_position = message.get("layout_position", "")
            self.known_peers[source_pc] = {"ip": peer_ip, "port": peer_port}

            if source_pc in self.connected_devices:
                if layout_position in OPPOSITE_POSITIONS:
                    signals.layout_sync_requested.emit(source_pc, OPPOSITE_POSITIONS[layout_position])
                data = {
                    "type": "CONNECTION_RESPONSE",
                    "source_pc": config_manager.get("pc_name"),
                    "source_port": config_manager.get("port", 24800),
                    "accepted": True
                }
                asyncio.create_task(self._async_send(source_pc, data))
                signals.connection_status_changed.emit(source_pc, "Bagli")
                return

            signals.connection_requested.emit(source_pc, peer_ip, layout_position)
            return

        if msg_type == "CONNECTION_RESPONSE":
            if message.get("accepted"):
                self.connected_devices.add(source_pc)
                signals.connection_status_changed.emit(source_pc, "Bagli")
                logger.info(f"Baglanti kabul edildi: {source_pc}")
            else:
                signals.connection_status_changed.emit(source_pc, "Reddedildi")
                logger.info(f"Baglanti reddedildi: {source_pc}")
            return

        if msg_type == "DISCONNECT":
            self.connected_devices.discard(source_pc)
            self._stop_forwarding_if_needed(source_pc)
            signals.connection_status_changed.emit(source_pc, "Bagli degil")
            logger.info(f"Baglanti kapatildi: {source_pc}")

    def is_connected(self, pc_name: str) -> bool:
        return pc_name in self.connected_devices

    def get_connected_devices(self) -> list[str]:
        return sorted(self.connected_devices)

    def request_connection(self, target_pc: str, layout_position: Optional[str] = None) -> None:
        if not target_pc or not self.loop:
            return

        data = {
            "type": "CONNECTION_REQUEST",
            "source_pc": config_manager.get("pc_name"),
            "source_port": config_manager.get("port", 24800)
        }
        if layout_position:
            data["layout_position"] = layout_position
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)
        signals.connection_status_changed.emit(target_pc, "Istek gonderildi")

    def respond_connection_request(self, target_pc: str, accepted: bool) -> None:
        if not target_pc or not self.loop:
            return

        if accepted:
            self.connected_devices.add(target_pc)
            signals.connection_status_changed.emit(target_pc, "Bagli")

        data = {
            "type": "CONNECTION_RESPONSE",
            "source_pc": config_manager.get("pc_name"),
            "source_port": config_manager.get("port", 24800),
            "accepted": accepted
        }
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)

    def disconnect(self, target_pc: str) -> None:
        if not target_pc or not self.loop:
            return

        self.connected_devices.discard(target_pc)
        self._stop_forwarding_if_needed(target_pc)
        signals.connection_status_changed.emit(target_pc, "Bagli degil")

        data = {
            "type": "DISCONNECT",
            "source_pc": config_manager.get("pc_name"),
            "source_port": config_manager.get("port", 24800)
        }
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)

    def _stop_forwarding_if_needed(self, pc_name: str) -> None:
        if self.mouse_manager and getattr(self.mouse_manager, "target_pc", None) == pc_name:
            self.mouse_manager.cancel_remote_control()

    def send_mouse_data(self, target_pc: str, event_type: str, **kwargs) -> None:
        if not target_pc or not self.loop or not self.is_connected(target_pc):
            return

        data = {
            "type": "MOUSE",
            "event": event_type,
            "source_pc": config_manager.get("pc_name")
        }
        data.update(kwargs)
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)

    async def _async_send(self, target_pc: str, msg_dict: dict) -> None:
        writer = self.active_connections.get(target_pc)

        if not writer or writer.is_closing():
            devices = self.discovery.get_devices() if self.discovery else {}
            target_info = devices.get(target_pc) or self.known_peers.get(target_pc)
            if not target_info:
                return

            ip = target_info["ip"]
            port = target_info["port"]

            ssl_context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE

            try:
                reader, writer = await asyncio.open_connection(ip, port, ssl=ssl_context)
                self.active_connections[target_pc] = writer
                self.connection_read_tasks[target_pc] = asyncio.create_task(
                    self._handle_client(reader, writer)
                )
            except Exception as e:
                logger.error(f"Hedefe baglanilamadi ({target_pc}): {e}")
                return

        try:
            payload = json.dumps(msg_dict).encode("utf-8")
            writer.write(struct.pack("!I", len(payload)) + payload)
            await writer.drain()
        except Exception as e:
            logger.error(f"Veri gonderme hatasi: {e}")
            writer.close()
            self.active_connections.pop(target_pc, None)

    async def start_server(self) -> None:
        port = config_manager.get("port", 24800)
        cert_file, key_file = get_cert_paths()

        ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ssl_context.load_cert_chain(certfile=cert_file, keyfile=key_file)

        self.server = await asyncio.start_server(
            self._handle_client,
            "0.0.0.0",
            port,
            ssl=ssl_context
        )
        logger.info(f"Ag cekirdegi dinliyor: {port}")

        async with self.server:
            await self.server.serve_forever()

    def send_keyboard_data(self, target_pc: str, action: str, char: str, is_special: bool) -> None:
        if not target_pc or not self.loop or not self.is_connected(target_pc):
            return

        data = {
            "type": "KEYBOARD",
            "action": action,
            "char": char,
            "is_special": is_special,
            "source_pc": config_manager.get("pc_name")
        }
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)

    def send_clipboard_data(self, target_pc: str, content: str) -> None:
        if not target_pc or not self.loop or not self.is_connected(target_pc):
            return

        data = {
            "type": "CLIPBOARD",
            "content": content,
            "source_pc": config_manager.get("pc_name")
        }
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)

    def send_file_meta(
        self,
        target_pc: str,
        file_name: str,
        total_size: int,
        drop_info: Optional[dict] = None
    ) -> None:
        if not target_pc or not self.loop or not self.is_connected(target_pc):
            return

        data = {
            "type": "FILE_META",
            "file_name": file_name,
            "total_size": total_size,
            "source_pc": config_manager.get("pc_name")
        }
        if drop_info:
            data["drop_info"] = drop_info
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)

    def send_file_chunk(self, target_pc: str, file_name: str, chunk: str) -> None:
        if not target_pc or not self.loop or not self.is_connected(target_pc):
            return

        data = {
            "type": "FILE_CHUNK",
            "file_name": file_name,
            "chunk": chunk,
            "source_pc": config_manager.get("pc_name")
        }
        asyncio.run_coroutine_threadsafe(self._async_send(target_pc, data), self.loop)
