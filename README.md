# Skyline Flight

A DIY motion-controlled 3D flight game by Botrix Studios. Tilt an ESP32 + MPU6050 controller to fly an orange-and-white aerobatic aircraft through an endless city grid. No scores, timers, or racing objectives: just free roaming.

![Skyline Flight — actual city scene rendered using the game engine](assets/game-preview.png)

*In-game scene render: orange-and-white aircraft flying through the city.*

## Features

- Original, self-contained HTML Canvas 3D-style city renderer, with straight roads, junctions, buildings, and a minimap.
- 70 m/s cruise speed, bank and pitch animation, collision blocking, and keyboard fallback.
- ESP32 tilt controller with accelerometer/gyroscope sensor fusion, neutral-position calibration, and axis correction.
- Windows USB serial bridge with automatic COM-port detection, a manual port selector, automatic serial reconnect and sensor status feedback; no third-party Python packages.
- Flight holds when an active motion-controller signal is lost.

## Parts and requirements

| Item | Quantity |
| --- | --- |
| ESP32-WROOM-32 development board | 1 |
| MPU6050 / GY-521 breakout | 1 |
| Jumper wires | 4 |
| USB data cable | 1 |
| Windows laptop or PC | 1 |

Install Arduino IDE with the ESP32 board package for firmware upload, and Python 3 on Windows for the local USB bridge. A current desktop Chrome or Edge browser is recommended. Keyboard-only flight also works by opening the HTML directly.

## Wiring

![ESP32 to MPU6050 wiring: 3V3 to VCC, GND to GND, D21 to SDA, D22 to SCL](assets/wiring.png)

Disconnect USB power before rewiring. Use the default I2C pins in the included firmware:

| MPU6050 | ESP32 |
| --- | --- |
| VCC | 3V3 |
| GND | GND |
| SDA | GPIO21 (D21) |
| SCL | GPIO22 (D22) |

The firmware attempts both I2C addresses 0x68 and 0x69. Do not connect the sensor to 5 V for this setup. Keep wires short and snug. The board orientation can be adjusted in the game using the axis controls.

## Step 1: Flash the controller

1. Open `firmware/SkylineFlight/SkylineFlight.ino` in Arduino IDE.
2. Select ESP32 Dev Module (or the correct ESP32-WROOM-32 development board) and the board's COM port.
3. Upload. If the board fails to enter download mode, hold BOOT when the IDE displays Connecting, then release after upload starts.
4. After uploading, keep the sensor stationary while the firmware calibrates.
5. Optional: open Serial Monitor at 115200 baud. Expect a READY message and two comma-separated angles. Close Serial Monitor before connecting the game.

For alternate ESP32 wiring, edit SDA_PIN and SCL_PIN at the top of the sketch, then reflash. The included sketch uses GPIO21 and GPIO22, not GPIO4 and GPIO2.

## Step 2: Start the game

1. Keep the controller connected by USB.
2. Extract the repository if downloaded as a ZIP.
3. Double-click `Start Skyline Flight.bat` (the bridge automatically detects the controller).
4. The bridge opens the game at http://127.0.0.1:8765/ .
5. Click **Connect ESP32**, keep the controller steady, and click **Center**.
6. Click **Start free roam**.

The bridge automatically checks USB serial ports for Skyline Flight sensor readings; if multiple devices are connected or detection fails, choose the ESP32's COM port in the game's **USB port** selector and click **Refresh** if needed. You can also force a specific port from a terminal (substitute your port):
```powershell
python SkylineFlightBridge.py --port COM5 --open
```

If Python is missing or Python is not on PATH, install Python 3 and make it available to the terminal first.

## Controls

| Action | Motion controller | Keyboard |
| --- | --- | --- |
| Turn left / right | Tilt left / right | A / D or left / right arrows |
| Climb / descend | Tilt up / down | W / S or up / down arrows |
| Recenter | Hold still and click Center | C |
| Reset position | Reset position button | R |

Use **Swap axes**, **Reverse roll**, or **Reverse pitch** if tilts are mapped incorrectly. Center again after mounting the sensor in a different orientation. Pause and Fullscreen are available from the in-game toolbar.

## Data flow

![Motion data architecture: MPU6050, ESP32, USB serial bridge, HTML game](assets/architecture.png)

The ESP32 combines accelerometer angles and gyroscope rates and streams roll and pitch as CSV. Its firmware tries to clear and restart the I2C bus when samples fail. The Python bridge reads USB serial using Windows APIs and exposes the latest readings at the local /sensor endpoint. The browser applies centering, direction mapping, smoothing, and a signal-loss hold.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Automatic detection picks no controller | Click Refresh and choose the ESP32's COM port manually. If there are multiple non-USB ports, automatic mode requires a manual choice. |
| COM port missing | Use a USB data cable, check Device Manager, try a different USB port and verify the USB-to-serial driver. |
| Port busy or access denied | Close Arduino Serial Monitor, other game instances, or other serial programs. |
| MPU6050 unavailable; automatically retrying | The board is connected but the sensor is not supplying valid I2C readings. Unplug USB, verify GPIO21/22 and 3V3/GND, reseat jumper wires, then reconnect. |
| Wrong tilt direction | Use Swap axes and the reversal options, then recenter. |
| Sensor drift | Keep controller still at startup; recenter. |
| Bridge unavailable | Run the batch launcher, leave its window open, and use the local URL. |
| Game is frozen after disconnect | Reconnect the controller and wait for fresh readings; keyboard-only flight is available when not requesting sensor control. |

For live diagnostics with the bridge running, open http://127.0.0.1:8765/sensor in the browser. The JSON reports serial connection state, selected/active COM port, roll, pitch, sample age, and the firmware's latest status. The /ports endpoint lists available Windows serial ports. A stale sample age with an MPU6050 error indicates an I2C/sensor-side problem rather than an HTML rendering problem.

## Repository contents

```text
SkylineFlight/
├── README.md
├── SkylineFlight.html
├── SkylineFlightBridge.py
├── Start Skyline Flight.bat
├── assets/
│   ├── game-preview.png
│   ├── wiring.png
│   └── architecture.png
└── firmware/
    └── SkylineFlight/
        └── SkylineFlight.ino
```

## Project status

This is a DIY prototype. The latest HTML and bridge source have been syntax-checked, but intermittent MPU6050 connection failures have been observed on the physical prototype. Inspect the wiring and verify stable sensor data before recording or demonstrating the project.

The Python bridge is Windows-only and listens on loopback, not on the public internet. A static GitHub-hosted copy can be used for keyboard flight, but the Windows bridge still runs locally for reliable USB control.

Created for Botrix Studios.
