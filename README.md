# OPEN GOVEE

Easy to use Govee LEDs Controller.

They don't ship any Linux version so I kinda made mine.

**AI USE**: I indeed used AI to do the python script and to learn about BLE, but Im not a "vibecoder" so the project is well documented in DOCS.md

---

![open-govee screenshot](media/example.png)

## Requirements

- Python 3.10+
- PySide6
- bleak

## Installation

```
git clone https://github.com/kbelzmiko/open-govee.git
cd open-govee
chmod +x install.sh && ./install.sh
```

## Protocol Notes (H617A)

The device communicate via 20-byte packets ending with a XOR checksum byte:

- Power On: 0x33 0x01 0x01
- Power Off: 0x33 0x01 0x00
- Brightness: 0x33 0x04 \<0-100> # but like from 0x00 (0) to 0x64 (100)
- Color 0x33 0x05 0x15 0x01 \<R> \<G> \<B>

---

## Disclaimer

> Unofficial local BLE controller, not affiliated with or endorsed by Govee
