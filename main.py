import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from ble_manager import BLEManager, COLOR_MODE_BYTE, build_packet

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


class ScanPage(QWidget):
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

    def start_scan(self):
        self.btn_scan.setEnabled(False)
        self.btn_connect.setEnabled(False)
        self.list_widget.clear()
        self.ble.scan(timeout=5.0)

    def populate_devices(self, devices: list[tuple[str, str]]):
        self.list_widget.clear()

        for name, mac in devices:
            item = QListWidgetItem(f"{name}  ({mac})")
            item.setData(Qt.ItemDataRole.UserRole, (name, mac))
            self.list_widget.addItem(item)

    def connect_selected(self):
        items = self.list_widget.selectedItems()

        if not items:
            return

        name, mac = items[0].data(Qt.ItemDataRole.UserRole)
        self.btn_connect.setEnabled(False)
        self.ble.connect_device(name, mac)


class ControlPage(QWidget):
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

    def set_device(self, name: str, mac: str):
        self.device_label.setText(f"{name}  ({mac})")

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

    def set_color(self, r: int, g: int, b: int):
        self.current_color = QColor(r, g, b)
        self._update_preview()

        pkt = build_packet([0x33, 0x05, 0x15, 0x01, r, g, b, 0x00, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])

        self.ble.send(pkt, f"Color applied: RGB({r}, {g}, {b})")

    def pick_color(self):
        color = QColorDialog.getColor(self.current_color, self, "Select a Color")

        if color.isValid():
            self.set_color(color.red(), color.green(), color.blue())

    def _on_brightness_changed(self, value: int):
        self.bri_label.setText(f"Brightness: {value}%")
        self.bri_timer.start()

    def apply_brightness(self):
        val = self.bri_slider.value()
        pkt = build_packet([0x33, 0x04, val])
        self.ble.send(pkt, f"Brightness applied: {val}%")


class MainWindow(QMainWindow):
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

    def on_device_connected(self, name: str, mac: str):
        self.control_page.set_device(name, mac)
        self.stack.setCurrentWidget(self.control_page)

    def go_back_to_scan(self):
        self.ble.disconnect_device()
        self.status_label.setText("Status: Disconnected.")

    def on_error(self, msg: str):
        self.status_label.setText(f"Error: {msg}")
        self.scan_page.btn_connect.setEnabled(bool(self.scan_page.list_widget.selectedItems()))

    def closeEvent(self, event):
        self.ble.stop()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

