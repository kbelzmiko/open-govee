import asyncio
import threading
from bleak import BleakClient, BleakScanner
from PySide6.QtCore import QObject, Signal

WRITE_UUID = "00010203-0405-0607-0809-0a0b0c0d2b11"
COLOR_MODE_BYTE = 0x15
GOVEE_PREFIXES = ("GOVEE", "IHOMENT", "H617A", "GBK")


def is_govee_device(name: str | None) -> bool:
    if not name:
        return False

    upper = name.upper()

    return any(k in upper for k in GOVEE_PREFIXES)


def build_packet(data: list[int]) -> bytearray:
    packet = list(data) + [0] * (19 - len(data))
    checksum = 0

    for b in packet:
        checksum ^= b

    packet.append(checksum)

    return bytearray(packet)


class BLEManager(QObject):
    devices_found = Signal(list)
    scan_finished = Signal()
    connected = Signal(str, str)
    disconnected = Signal()
    status_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(self):
        super().__init__()

        self.loop = asyncio.new_event_loop()
        self.client: BleakClient | None = None
        self.current_name = ""
        self.current_mac = ""
        self.thread = threading.Thread(target=self._run_loop, daemon=True)

        self.thread.start()

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def scan(self, timeout: float = 5.0):
        asyncio.run_coroutine_threadsafe(
            self._scan_async(timeout), self.loop
        )

    async def _scan_async(self, timeout: float, min_rssi: int = -75):
        self.status_changed.emit("Scanning for nearby Govee devices...")

        try:
            discovered = await BleakScanner.discover(timeout=timeout, return_adv=True)
            results = []
            for address, (device, adv_data) in discovered.items():
                if not is_govee_device(device.name):
                    continue
                if adv_data.rssi is not None and adv_data.rssi < min_rssi:
                    continue
                results.append((device.name, address))
            self.devices_found.emit(results)
            self.status_changed.emit(f"Scan complete ({len(results)} Govee found).")
        except Exception as e:
            self.error_occurred.emit(f"Scan error: {e}")
        finally:
            self.scan_finished.emit()


    def connect_device(self, name: str, mac: str):
        if not is_govee_device(name):
            self.error_occurred.emit("Only Govee devices are allowed.")
            return

        asyncio.run_coroutine_threadsafe(
            self._connect_async(name, mac), self.loop
        )

    async def _connect_async(self, name: str, mac: str):
        self.status_changed.emit(f"Connecting to {name}...")

        try:
            if self.client and self.client.is_connected:
                await self.client.disconnect()
            self.client = BleakClient(mac)
            await self.client.connect()
            self.current_name = name
            self.current_mac = mac
            self.status_changed.emit(f"Connected to {name}")
            self.connected.emit(name, mac)
        except Exception as e:
            self.client = None
            self.error_occurred.emit(f"Connection error: {e}")

    def disconnect_device(self):
        asyncio.run_coroutine_threadsafe(self._disconnect_async(), self.loop)

    async def _disconnect_async(self):
        if self.client and self.client.is_connected:
            try:
                await self.client.disconnect()
            except Exception:
                pass

        self.client = None
        self.disconnected.emit()

    def send(self, packet: bytearray, msg: str):
        asyncio.run_coroutine_threadsafe(self._send_async(packet, msg), self.loop)

    async def _send_async(self, packet: bytearray, msg: str):
        if not self.client or not self.client.is_connected:
            self.error_occurred.emit("No device connected.")
            return
        try:
            await self.client.write_gatt_char(WRITE_UUID, packet, response=False)
            self.status_changed.emit(msg)
        except Exception as e:
            self.error_occurred.emit(f"BLE error: {e}")

    def stop(self):
        if self.client and self.client.is_connected:
            fut = asyncio.run_coroutine_threadsafe(self.client.disconnect(), self.loop)
            try:
                fut.result(timeout=2)
            except Exception:
                pass
        self.loop.call_soon_threadsafe(self.loop.stop)

