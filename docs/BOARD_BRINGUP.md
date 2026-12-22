# ESP32-S3 N8R8 bring-up

## Your parts

Use the pre-soldered ESP32-S3 N8R8 (8 MB flash, 8 MB octal PSRAM) and a USB data cable. No soldering or breadboard is needed. The recorder runs the real torque-replay experiments without a sensor. A pre-soldered MPU6050 or ADXL345 and female-to-female wires add the physical motion experiment later.

The firmware has been cross-compiled for ESP-IDF 5.5. It has a 4 MiB factory app partition and a 1 MiB incident data partition. It uses USB serial first, plus a local Wi-Fi/MQTT option. The chosen board has not been connected yet.

## 1. Identify and flash the board

Open this project folder in VS Code. Use the board USB-to-UART port and a data cable. In PowerShell:

```powershell
& 'D:\robot-blackbox-tools\venv\Scripts\python.exe' -m serial.tools.list_ports
& .\scripts\verify_build.ps1
& .\scripts\build.ps1 -Port COM3
```

Replace COM3 with the actual listed port. The last command builds and uploads the exact N8R8 application and partition table. It does not erase the entire flash. If auto-download fails, hold BOOT, briefly press RESET, release BOOT, then retry. Use an available USB-to-UART port and close other serial monitors.

In VS Code, Tasks: Run Task offers host regression, build, flash and demo viewer commands.

## 2. Check the frozen models

```powershell
$py = 'D:\robot-blackbox-tools\venv\Scripts\python.exe'
& $py blackbox_client.py --port COM3 stats
& $py blackbox_client.py --port COM3 fixture
& $py blackbox_client.py --port COM3 fixture --cnn
```

The feature fixture compares all 116 clips, 580 INT8 inputs, collision outputs and 24 retained payloads. The host reference saved 21 of 27 collision clips. The CNN fixture compares 29,696 INT8 input values, 3-class outputs and its own expected retained IDs. Investigate any differences at the first mismatched stage. The client saves actual measurements in results/board; runtime latency and heap cannot be inferred from the cross-build.

## 3. Replay a continuous original robot trial

```powershell
uv run python export_stream.py
& $py blackbox_client.py --port COM3 stream results/board/collision-03-15-12-53.f32 --seconds 60 --load 0 --open-loop
& $py blackbox_client.py --port COM3 stats
& $py blackbox_client.py --port COM3 fetch --policy ai
uv run python viewer.py
```

Open results/board/dashboard.html in a browser. Repeat the same replay at nominal load settings 25, 50 and 75. Add --cnn to repeat with the CNN. Open-loop mode keeps sending at the planned pace and logs acknowledgments, errors, missing samples and event inference times. The recorder measures pace, queue and gap counts, inference, committed records and min heap. Treat nominal CPU loading as a controlled task setting, then measure its actual effect. Download and acknowledge one test's records before the next test to avoid mixing workloads.

## 4. Test recovery

Capture incidents, leave some unacknowledged, restart, fetch them and compare their IDs/CRC. Test reset and power removal during flash writes separately. The firmware's journal keeps confirmed complete records until acknowledged and reclaimable; incomplete RAM windows can be lost. It refuses to overwrite unacknowledged records when storage fills. Use one controlled test at a time and preserve logs.

## 5. Try local wireless transfer

Use an isolated trusted hotspot. The demonstration broker uses plaintext MQTT; keep it off public or shared networks. Use a unique session string and the laptop's hotspot-interface IPv4 address. Never save hotspot credentials in Git.

Laptop terminal 1:

```powershell
& $py local_broker.py --bind 192.168.43.10
```

Terminal 2 (same laptop, replace the IP and session with yours):

```powershell
& $py blackbox_client.py --port COM3 wifi --broker 192.168.43.10 --session blackbox_demo_01
& $py blackbox_client.py --port COM3 stats
& $py mqtt_upload.py --broker 192.168.43.10 --session blackbox_demo_01 --policy ai
```

The serial client asks for hotspot credentials interactively and keeps them in board RAM. Board uploads are split into 512-byte chunks with a CRC, paced at about 1 KiB/s payload. The receiver persists and verifies the complete record before acknowledging it at the application level. Try disabling and restoring the hotspot mid-request; rerun the receiver using the same device identifier to deduplicate and resume. Actual wireless and recovery behavior await the board.

## 6. Optional physical motion sensor

Unplug USB before wiring. Verify actual board pinout and module specifications. Use 3.3 V and a common ground.

| Module pin | ESP32-S3 |
|---|---|
| VCC (3.3 V compatible) | 3V3 |
| GND | GND |
| SDA | GPIO 8 |
| SCL | GPIO 9 |
| MPU6050 INT or ADXL345 INT1 (optional) | GPIO 4 |

For ADXL345, configure I2C mode as required by the breakout (CS high, SDO selects 0x53 or 0x1D). Its full-resolution acceleration data are converted to a common approximate 4096-counts-per-g representation. Calibrate scale and check axes before collecting data. The driver also supports the MPU6050 at 0x68/0x69. Both drivers have been compiled, not measured with sensors.

Collect whole independent sessions with the sensor secured to a small box. Keep the ESP32 on the desk with slack in the jumper wires. Use quiet/normal movement, repeated gentle taps and vibration sessions, including at least five independent captures per class.

```powershell
& $py blackbox_client.py --port COM3 collect data/motion/normal/session01.csv --seconds 30
& $py blackbox_client.py --port COM3 collect data/motion/tap/session01.csv --seconds 30
& $py blackbox_client.py --port COM3 collect data/motion/vibration/session01.csv --seconds 30
```

Use unique filenames for all sessions. After real collection:

```powershell
uv run --no-project --python 3.12 --with "tensorflow==2.20.0" python motion_train.py --deploy
& .\scripts\build.ps1 -Port COM3
& $py blackbox_client.py --port COM3 motion --trained
```

The trained mode is available only after real training and rebuilding. Without a motion model, run `motion` for a clearly labeled threshold baseline. The robot torque model is separate from the accelerometer model.

## 7. Evidence to save

- Build log and SDK configuration; both fixture reports and timing CSVs.
- Actual sensor sample-rate and gap measurement, if a sensor is used.
- Recording and transport logs at each induced task load level.
- Board free/minimum heap, internal heap, PSRAM size, arena and timing.
- Interrupted-write recovery and reconnect observations.
- Retention/latency across equal total RAM after measuring actual task and arena memory.

The optional logic analyzer can independently time GPIO 5 (trigger processing), GPIO 6 (inference) and GPIO 7 (flash append). Common GND is required. ST remote model-only benchmarking remains optional. No Pi is required.

References: [ESP-IDF 5.5](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32s3/), [TFLite Micro component](https://components.espressif.com/components/espressif/esp-tflite-micro), [ADXL345 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/adxl345.pdf).

