"""
Dosyaları asenkron olarak parçalara bölerek (chunk) ağ üzerinden aktaran modül.
"""

import os
import time
import base64
import asyncio
import aiofiles
from pathlib import Path
from typing import Any
from gui.signals import signals
from utils.logger import logger

CHUNK_SIZE = 1024 * 1024  # 1 MB parçalar (Chunk)
DOWNLOAD_DIR = Path.home() / "Downloads" / "NetShare"

class FileManager:
    def __init__(self, network_core: Any, discovery_manager: Any):
        self.network = network_core
        self.discovery = discovery_manager
        self.loop = None
        
        # Alınan dosyalar için geçici depolama
        self.incoming_files = {}
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    def start_transfer(self, file_path: str, target_pc: str, drop_info: dict | None = None):
        """Arayüzden tetiklenen transfer başlatıcı."""
        if not self.loop:
            self.loop = self.network.loop
            
        asyncio.run_coroutine_threadsafe(
            self._async_send_file(file_path, target_pc, drop_info), self.loop
        )

    async def _async_send_file(self, file_path: str, target_pc: str, drop_info: dict | None = None):
        path = Path(file_path)
        if not path.exists():
            return

        file_name = path.name
        total_size = path.stat().st_size
        
        logger.info(f"Dosya transferi başlıyor: {file_name} ({total_size} bytes)")
        signals.transfer_started.emit(file_name, total_size)
        
        # Meta veriyi gönder
        self.network.send_file_meta(target_pc, file_name, total_size, drop_info=drop_info)
        await asyncio.sleep(0.5) # Karşının dosyayı oluşturmasını bekle
        
        start_time = time.time()
        transferred = 0
        
        # Dosyayı chunk'lar halinde oku ve gönder
        async with aiofiles.open(path, 'rb') as f:
            while True:
                chunk = await f.read(CHUNK_SIZE)
                if not chunk:
                    break
                    
                # Binary veriyi ağdan güvenle geçirmek için base64 yapıyoruz
                b64_chunk = base64.b64encode(chunk).decode('utf-8')
                self.network.send_file_chunk(target_pc, file_name, b64_chunk)
                
                transferred += len(chunk)
                
                # Hız ve zaman hesaplama
                elapsed = time.time() - start_time
                if elapsed > 0:
                    speed_bps = transferred / elapsed
                    speed_mbps = speed_bps / (1024 * 1024)
                    
                    bytes_left = total_size - transferred
                    time_left_sec = bytes_left / speed_bps if speed_bps > 0 else 0
                    time_left_str = f"{int(time_left_sec)} sn"
                    
                    signals.transfer_progress.emit(transferred, speed_mbps, time_left_str)
                
                await asyncio.sleep(0.01) # CPU'yu boğmamak için mini bekleme

        signals.transfer_finished.emit("Gönderim Başarılı!")
        logger.info(f"Dosya başarıyla gönderildi: {file_name}")

    async def handle_incoming_meta(self, data: dict):
        """Karşıdan dosya bilgisi (isim ve boyut) geldiğinde."""
        file_name = data.get("file_name")
        total_size = data.get("total_size")
        
        save_path = DOWNLOAD_DIR / file_name
        self.incoming_files[file_name] = {
            "path": save_path,
            "total_size": total_size,
            "received": 0,
            "drop_info": data.get("drop_info")
        }
        
        # Dosyayı sıfırdan oluştur (veya üstüne yaz)
        async with aiofiles.open(save_path, 'wb') as f:
            pass
            
        signals.receive_started.emit(file_name, total_size)
        logger.info(f"Dosya alımı başlıyor: {file_name} -> {save_path}")

    async def handle_incoming_chunk(self, data: dict):
        """Karşıdan dosya parçası (chunk) geldiğinde."""
        file_name = data.get("file_name")
        b64_chunk = data.get("chunk")
        
        if file_name not in self.incoming_files:
            return
            
        file_info = self.incoming_files[file_name]
        save_path = file_info["path"]
        
        # Base64'ü tekrar binary'ye çevir
        chunk = base64.b64decode(b64_chunk.encode('utf-8'))
        
        # Dosyaya ekle (append mode)
        async with aiofiles.open(save_path, 'ab') as f:
            await f.write(chunk)
            
        file_info["received"] += len(chunk)
        signals.receive_progress.emit(file_info["received"])
        
        if file_info["received"] >= file_info["total_size"]:
            signals.receive_finished.emit(f"İndirildi:\n{save_path}")
            logger.info(f"Dosya başarıyla alındı: {file_name}")
            del self.incoming_files[file_name]
