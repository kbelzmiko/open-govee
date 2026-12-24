# Open Govee — Code Documentation

## Overview

Open Govee is a small Linux desktop app (PySide6 + Bleak) that scans for Govee BLE
devices, connects to one, and sends raw Govee H617A protocol packets to control
power, color, and brightness.

The code is split into two modules:

- **`ble_manager.py`** — the Bluetooth layer. It runs an `asyncio` event loop in a
  background thread and exposes a `QObject` (`BLEManager`) whose methods are
  thread-safe entry points: they schedule coroutines on the loop and report back to
  the UI through Qt signals.
- **`main.py`** — the Qt UI. It defines three widgets (`ScanPage`, `ControlPage`,
  `MainWindow`) and pushes the right protocol packets into `BLEManager` when the user
  clicks buttons or moves the brightness slider.

Device packets follow the Govee H617A format: 20 bytes total, padded with zeros and
ending with an XOR checksum of the preceding bytes.

---

## `ble_manager.py` — BLE layer

Handles discovery, connection, packet sending, and clean shutdown, while keeping the
blocking Bluetooth work off the Qt GUI thread.

### Constants

```python
WRITE_UUID = "00010203-0405-0607-0809-0a0b0c0d2b11"
COLOR_MODE_BYTE = 0x15
GOVEE_PREFIXES = ("GOVEE", "IHOMENT", "H617A", "GBK")
```

- `WRITE_UUID` — GATT characteristic UUID used to write control packets to the device.
- `COLOR_MODE_BYTE` — color-mode opcode (`0x15`) used in color packets.
- `GOVEE_PREFIXES` — substrings that identify a device name as a Govee-family device.

### `is_govee_device(name)`

Returns `True` if the given device name is non-empty and contains (case-insensitive)
one of the known Govee name prefixes.

```python
def is_govee_device(name: str | None) -> bool:
    if not name:
        return False
    upper = name.upper()
    return any(k in upper for k in GOVEE_PREFIXES)
```

### `build_packet(data)`

Builds a 20-byte Govee packet from a command byte list: pads the payload with zeros to
19 bytes, computes the XOR of all 19 bytes, and appends that checksum as the 20th byte.

```python
def build_packet(data: list[int]) -> bytearray:
    packet = list(data) + [0] * (19 - len(data))
    checksum = 0
    for b in packet:
        checksum ^= b
    packet.append(checksum)
    return bytearray(packet)
```

### `class BLEManager(QObject)`

Event-loop wrapper around Bleak. Constructing it starts a daemon thread running its
own `asyncio` event loop; all Bluetooth coroutines are submitted to that loop with
`asyncio.run_coroutine_threadsafe`.

#### Signals

```python
devices_found = Signal(list)     # emits list[tuple[name, address]]
scan_finished = Signal()         # emitted when a scan ends (success or failure)
connected = Signal(str, str)     # (name, address) once connected
disconnected = Signal()          # after disconnecting
status_changed = Signal(str)     # human-readable status messages
error_occurred = Signal(str)     # error messages
```

#### `__init__()`

Creates the event loop, initializes client/device state, and starts the background
thread running `_run_loop`.

```python
def __init__(self):
    super().__init__()
    self.loop = asyncio.new_event_loop()
    self.client: BleakClient | None = None
    self.current_name = ""
    self.current_mac = ""
    self.thread = threading.Thread(target=self._run_loop, daemon=True)
    self.thread.start()
```

#### `_run_loop()`

Thread target: sets its event loop and runs it forever.

```python
def _run_loop(self):
    asyncio.set_event_loop(self.loop)
    self.loop.run_forever()
```

#### `scan(timeout=5.0)`

Thread-safe entry point: schedules `_scan_async` on the BLE loop.

```python
def scan(self, timeout: float = 5.0):
    asyncio.run_coroutine_threadsafe(
        self._scan_async(timeout), self.loop
    )
```

#### `_scan_async(timeout, min_rssi=-75)`

Scans via `BleakScanner.discover(return_adv=True)`, keeps only Govee-named devices
that are not weaker than `min_rssi`, emits `devices_found`, updates status, and always
emits `scan_finished` in `finally`.

```python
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
```

#### `connect_device(name, mac)`

Thread-safe entry point: rejects non-Govee names, otherwise schedules `_connect_async`.

```python
def connect_device(self, name: str, mac: str):
    if not is_govee_device(name):
        self.error_occurred.emit("Only Govee devices are allowed.")
        return
    asyncio.run_coroutine_threadsafe(
        self._connect_async(name, mac), self.loop
    )
```

#### `_connect_async(name, mac)`

Disconnects any existing client, opens a new `BleakClient`, connects, stores the
device identity, and emits `status_changed` + `connected`. On failure clears the
client and emits `error_occurred`.

```python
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
```

#### `disconnect_device()`

Thread-safe entry point: schedules `_disconnect_async`.

```python
def disconnect_device(self):
    asyncio.run_coroutine_threadsafe(self._disconnect_async(), self.loop)
```

#### `_disconnect_async()`

Disconnects the client if connected (errors ignored), clears it, and emits
`disconnected`.

```python
async def _disconnect_async(self):
    if self.client and self.client.is_connected:
        try:
            await self.client.disconnect()
        except Exception:
            pass
    self.client = None
    self.disconnected.emit()
```

#### `send(packet, msg)`

Thread-safe entry point: schedules `_send_async` to write a packet and report `msg` on
success.

```python
def send(self, packet: bytearray, msg: str):
    asyncio.run_coroutine_threadsafe(self._send_async(packet, msg), self.loop)
```

#### `_send_async(packet, msg)`

Writes the packet to `WRITE_UUID` without response; errors or missing connection are
reported via `error_occurred`.

```python
async def _send_async(self, packet: bytearray, msg: str):
    if not self.client or not self.client.is_connected:
        self.error_occurred.emit("No device connected.")
        return
    try:
        await self.client.write_gatt_char(WRITE_UUID, packet, response=False)
        self.status_changed.emit(msg)
    except Exception as e:
        self.error_occurred.emit(f"BLE error: {e}")
```

#### `stop()`

Disconnects if needed (waiting briefly), then asks the event loop to stop so the
background thread exits.

```python
def stop(self):
    if self.client and self.client.is_connected:
        fut = asyncio.run_coroutine_threadsafe(self.client.disconnect(), self.loop)
        try:
            fut.result(timeout=2)
        except Exception:
            pass
    self.loop.call_soon_threadsafe(self.loop.stop)
```

---

## `main.py` — Qt UI

Builds the interface: a scan page for picking a device and a control page for power,
color, and brightness, switched inside a `QStackedWidget`. All packet building lives
here; sending and BLE events go through `BLEManager`.

### `PRESETS`

Named RGB presets shown as quick buttons on the control page.

```python
PRESETS = {
    "Warm White": (255, 180, 100),
    "Red": (255, 0, 0),
    "Orange": (255, 45, 0),
    "Green": (0, 255, 80),
    "Cyan": (0, 200, 255),
    "Blue": (0, 60, 255),
    "Purple": (160, 0, 255),
    "Pink": (255, 20, 147),
}
```

### `class ScanPage(QWidget)`

First page: lists discovered Govee devices and lets the user start a scan and connect
to the selected one (button or double-click).

#### `__init__(ble)`

Builds the title, Scan button, device list, and Connect button (initially disabled and
enabled only when a row is selected). Connects `BLEManager` signals to refresh the list
and re-enable scanning.

```python
def __init__(self, ble: BLEManager):
    super().__init__()
    self.ble = ble
    layout = QVBoxLayout(self)
    layout.setSpacing(10)

    title = QLabel("Scan Govee BLE Devices")
    title.setStyleSheet("font-size: 16px; font-weight: bold;")
    layout.addWidget(title)

    top_row = QHBoxLayout()
    self.btn_scan = QPushButton("Scan")
    self.btn_scan.setStyleSheet("padding: 6px 14px; font-weight: bold;")
    self.btn_scan.clicked.connect(self.start_scan)

    top_row.addWidget(self.btn_scan)
    top_row.addStretch()
    layout.addLayout(top_row)

    self.list_widget = QListWidget()
    self.list_widget.itemDoubleClicked.connect(self.connect_selected)
    layout.addWidget(self.list_widget)

    self.btn_connect = QPushButton("Connect to Selected Device")
    self.btn_connect.setStyleSheet("padding: 8px; font-weight: bold;")
    self.btn_connect.setEnabled(False)
    self.btn_connect.clicked.connect(self.connect_selected)
    self.list_widget.itemSelectionChanged.connect(
        lambda: self.btn_connect.setEnabled(bool(self.list_widget.selectedItems()))
    )
    layout.addWidget(self.btn_connect)

    self.ble.devices_found.connect(self.populate_devices)
    self.ble.scan_finished.connect(lambda: self.btn_scan.setEnabled(True))
```

#### `start_scan()`

Disables buttons, clears the list, and asks `BLEManager` for a 5-second scan.

```python
def start_scan(self):
    self.btn_scan.setEnabled(False)
    self.btn_connect.setEnabled(False)
    self.list_widget.clear()
    self.ble.scan(timeout=5.0)
```

#### `populate_devices(devices)`

Fills the list with `name (mac)` rows, storing `(name, mac)` in each item's
`UserRole` data for later lookup.

```python
def populate_devices(self, devices: list[tuple[str, str]]):
    self.list_widget.clear()
    for name, mac in devices:
        item = QListWidgetItem(f"{name}  ({mac})")
        item.setData(Qt.ItemDataRole.UserRole, (name, mac))
        self.list_widget.addItem(item)
```

#### `connect_selected()`

Reads `(name, mac)` from the selected row, disables Connect, and asks `BLEManager` to
connect.

```python
def connect_selected(self):
    items = self.list_widget.selectedItems()
    if not items:
        return
    name, mac = items[0].data(Qt.ItemDataRole.UserRole)
    self.btn_connect.setEnabled(False)
    self.ble.connect_device(name, mac)
```

### `class ControlPage(QWidget)`

Second page: device header with Back button, power buttons, color preview, color
picker, brightness slider with debounce, and preset buttons.

#### `__init__(ble, on_back)`

Creates the page and a single-shot 80 ms `bri_timer` that calls `apply_brightness` to
avoid sending a packet on every slider tick. Wires power buttons to the power packets,
connects the slider/preview/color picker, and generates one button per `PRESETS` entry
in a 4-column grid.

```python
def __init__(self, ble: BLEManager, on_back):
    super().__init__()
    self.ble = ble
    self.current_color = QColor(255, 120, 0)

    self.bri_timer = QTimer(self)
    self.bri_timer.setSingleShot(True)
    self.bri_timer.setInterval(80)
    self.bri_timer.timeout.connect(self.apply_brightness)

    layout = QVBoxLayout(self)
    layout.setSpacing(12)

    header = QHBoxLayout()
    btn_back = QPushButton("← Devices")
    btn_back.clicked.connect(on_back)
    self.device_label = QLabel("Device")
    self.device_label.setStyleSheet("font-size: 15px; font-weight: bold;")
    header.addWidget(btn_back)
    header.addWidget(self.device_label)
    header.addStretch()
    layout.addLayout(header)

    power_row = QHBoxLayout()
    btn_on = QPushButton("Turn On")
    btn_on.setStyleSheet("padding: 8px; font-weight: bold;")
    btn_on.clicked.connect(lambda: self.ble.send(build_packet([0x33, 0x01, 0x01]), "Turned on"))

    btn_off = QPushButton("Turn Off")
    btn_off.setStyleSheet("padding: 8px; font-weight: bold;")
    btn_off.clicked.connect(lambda: self.ble.send(build_packet([0x33, 0x01, 0x00]), "Turned off"))

    power_row.addWidget(btn_on)
    power_row.addWidget(btn_off)
    layout.addLayout(power_row)

    self.preview_label = QLabel()
    self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.preview_label.setFixedHeight(60)
    layout.addWidget(self.preview_label)

    btn_pick = QPushButton("Pick Color...")
    btn_pick.setStyleSheet("padding: 8px;")
    btn_pick.clicked.connect(self.pick_color)
    layout.addWidget(btn_pick)

    bri_row = QHBoxLayout()
    self.bri_label = QLabel("Brightness: 100%")
    self.bri_slider = QSlider(Qt.Orientation.Horizontal)
    self.bri_slider.setRange(0, 100)
    self.bri_slider.setValue(100)
    self.bri_slider.valueChanged.connect(self._on_brightness_changed)
    bri_row.addWidget(self.bri_label)
    bri_row.addWidget(self.bri_slider)
    layout.addLayout(bri_row)

    layout.addWidget(QLabel("Quick Presets:"))
    grid = QGridLayout()
    for idx, (name, rgb) in enumerate(PRESETS.items()):
        btn = QPushButton(name)
        btn.clicked.connect(lambda checked=False, c=rgb: self.set_color(*c))
        grid.addWidget(btn, idx // 4, idx % 4)
    layout.addLayout(grid)

    layout.addStretch()
    self._update_preview()
```

#### `set_device(name, mac)`

Shows the connected device's name and address in the header.

```python
def set_device(self, name: str, mac: str):
    self.device_label.setText(f"{name}  ({mac})")
```

#### `_update_preview()`

Computes perceived luminance to choose readable foreground text, then shows the RGB
and hex values on a colored preview bar.

```python
def _update_preview(self):
    hex_c = self.current_color.name().upper()
    lum = (
        0.299 * self.current_color.red()
        + 0.587 * self.current_color.green()
        + 0.114 * self.current_color.blue()
    )
    fg = "#000000" if lum > 140 else "#FFFFFF"
    self.preview_label.setText(
        f"RGB({self.current_color.red()}, {self.current_color.green()}, {self.current_color.blue()})  {hex_c}"
    )
    self.preview_label.setStyleSheet(
        f"background-color: {hex_c}; color: {fg}; border-radius: 6px; font-weight: bold; font-size: 14px;"
    )
```

#### `set_color(r, g, b)`

Updates stored color and preview, then sends the color packet
(`0x33 0x05 0x15 0x01 R G B 0x00... 0xFF 0x7F`, padded and checksummed by
`build_packet`).

```python
def set_color(self, r: int, g: int, b: int):
    self.current_color = QColor(r, g, b)
    self._update_preview()
    pkt = build_packet([0x33, 0x05, 0x15, 0x01, r, g, b, 0x00, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])
    self.ble.send(pkt, f"Color applied: RGB({r}, {g}, {b})")
```

#### `pick_color()`

Opens a modal color dialog and, if a valid color is chosen, applies it via `set_color`.

```python
def pick_color(self):
    color = QColorDialog.getColor(self.current_color, self, "Select a Color")
    if color.isValid():
        self.set_color(color.red(), color.green(), color.blue())
```

#### `_on_brightness_changed(value)`

Updates the percentage label and (re)starts the 80 ms debounce timer.

```python
def _on_brightness_changed(self, value: int):
    self.bri_label.setText(f"Brightness: {value}%")
    self.bri_timer.start()
```

#### `apply_brightness()`

Sends the brightness packet (`0x33 0x04 <0-100>`) for the current slider value.

```python
def apply_brightness(self):
    val = self.bri_slider.value()
    pkt = build_packet([0x33, 0x04, val])
    self.ble.send(pkt, f"Brightness applied: {val}%")
```

### `class MainWindow(QMainWindow)`

Top-level window: owns the `BLEManager`, holds the two pages in a `QStackedWidget`,
shows a status line, and routes BLE signals to page switching and messages.

#### `__init__()`

Creates the BLE manager, pages, stack, and status label; connects `connected`,
`disconnected`, `status_changed`, and `error_occurred` to UI handlers.

```python
def __init__(self):
    super().__init__()
    self.setWindowTitle("Open Govee BLE Controller")
    self.setMinimumSize(460, 420)

    self.ble = BLEManager()

    central = QWidget()
    self.setCentralWidget(central)
    main_layout = QVBoxLayout(central)

    self.stack = QStackedWidget()
    self.scan_page = ScanPage(self.ble)
    self.control_page = ControlPage(self.ble, on_back=self.go_back_to_scan)

    self.stack.addWidget(self.scan_page)
    self.stack.addWidget(self.control_page)
    main_layout.addWidget(self.stack)

    self.status_label = QLabel("Status: Ready. Click 'Scan' to search for devices.")
    self.status_label.setStyleSheet("color: gray; padding-top: 4px;")
    main_layout.addWidget(self.status_label)

    self.ble.connected.connect(self.on_device_connected)
    self.ble.disconnected.connect(lambda: self.stack.setCurrentWidget(self.scan_page))
    self.ble.status_changed.connect(lambda m: self.status_label.setText(f"Status: {m}"))
    self.ble.error_occurred.connect(self.on_error)
```

#### `on_device_connected(name, mac)`

Fills the control page device label and switches to it.

```python
def on_device_connected(self, name: str, mac: str):
    self.control_page.set_device(name, mac)
    self.stack.setCurrentWidget(self.control_page)
```

#### `go_back_to_scan()`

Disconnects the device (which triggers the `disconnected` signal and returns to the
scan page) and sets a status message.

```python
def go_back_to_scan(self):
    self.ble.disconnect_device()
    self.status_label.setText("Status: Disconnected.")
```

#### `on_error(msg)`

Shows the error in the status label and re-enables Connect if a device is still
selected.

```python
def on_error(self, msg: str):
    self.status_label.setText(f"Error: {msg}")
    self.scan_page.btn_connect.setEnabled(bool(self.scan_page.list_widget.selectedItems()))
```

#### `closeEvent(event)`

Stops the BLE manager (disconnect + event loop shutdown) before closing the window.

```python
def closeEvent(self, event):
    self.ble.stop()
    event.accept()
```

### Entry point

Starts the Qt application, shows the main window, and runs the event loop.

```python
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
```

---

## Protocol quick reference

All packets are built with `build_packet(...)`, which pads the payload to 19 bytes and
appends an XOR checksum byte (20 bytes total). Byte sequences used in the UI:

| Action    | Payload bytes                                              | Where |
|-----------|------------------------------------------------------------|-------|
| Power On  | `0x33 0x01 0x01`                                           | `ControlPage.__init__` (Turn On) |
| Power Off | `0x33 0x01 0x00`                                           | `ControlPage.__init__` (Turn Off) |
| Brightness| `0x33 0x04 <0-100>`                                        | `ControlPage.apply_brightness` |
| Color     | `0x33 0x05 0x15 0x01 <R> <G> <B> 0x00 0x00 0x00 0x00 0x00 0xFF 0x7F` | `ControlPage.set_color` |

## Notes

- `COLOR_MODE_BYTE` is defined in `ble_manager.py` and imported in `main.py` but not
  referenced directly; the color packet hardcodes `0x15`.
- `build_packet` always pads to 19 bytes, so payloads longer than 19 bytes would not be
  truncated and would shift the checksum; all current callers use shorter payloads.
- `BLEManager.send` uses `write_gatt_char(..., response=False)` (write without response).
- Brightness changes are debounced by an 80 ms single-shot timer in `ControlPage`.
