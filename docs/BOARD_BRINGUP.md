# ESP32-S3 N16R8 bring-up

## Hardware

Use the pre-soldered ESP32-S3 N16R8 (16 MB flash, 8 MB octal PSRAM) and a USB data cable. No soldering or breadboard is needed. The recorder runs the real torque-replay experiments without a sensor. A pre-soldered MPU6050 or ADXL345 and female-to-female wires enable physical sensing. The live measurements use the MPU6050.

The firmware has been cross-compiled for ESP-IDF 5.5. It has a 4 MiB factory app partition and a 1 MiB incident data partition. It uses USB serial first, plus a local Wi-Fi/MQTT option. The connected board was identified on COM8 via a CH343 bridge. Verify the port again after reconnecting.

## 1. Identify and flash the board

The checked-in models are ready to build. Use a Python 3.12 environment with Tk support for the desktop guide. These PowerShell commands run from the repository root. Build before uploading and confirm the board variant and port first.

```powershell
python -m pip install platformio==6.2.0 pyserial==3.5
python -m serial.tools.list_ports
pio run -d firmware -e esp32s3
pio run -d firmware -e esp32s3 --target upload --upload-port COM8
```

Replace COM8 with the actual listed port. The last command builds and uploads the exact N16R8 application and partition table. It does not erase the entire flash. If auto-download fails, hold BOOT, briefly press RESET, release BOOT, then retry. Use an available USB-to-UART port and close other serial monitors.

The optional development scripts under `scripts/` use a Windows staging directory on D: for the ESP-IDF toolchain. The PlatformIO commands above do not require this directory.

For the live sensor demo, go to [motion setup](#6-optional-physical-motion-sensor). Sections 2 to 4 use locally prepared [robot torque fixtures](TORQUE_PIPELINE.md) that are excluded from Git.

## 2. Check the frozen models

```powershell
$py = 'python'
& $py blackbox_client.py --port COM8 stats
& $py blackbox_client.py --port COM8 fixture
& $py blackbox_client.py --port COM8 fixture --cnn
```

The feature fixture compares all 116 clips, 580 INT8 inputs, collision outputs and 24 retained payloads. The host reference saved 21 of 27 collision clips. The CNN fixture compares 29,696 INT8 input values, 3-class outputs and its own expected retained IDs. Investigate any differences at the first mismatched stage. The client saves actual measurements in results/board; runtime latency and heap cannot be inferred from the cross-build.

## 3. Replay a continuous original robot trial

```powershell
uv run python export_stream.py
& $py blackbox_client.py --port COM8 stream results/board/collision-03-15-12-53.f32 --seconds 60 --load 0 --open-loop
& $py blackbox_client.py --port COM8 stats
& $py blackbox_client.py --port COM8 fetch --policy ai
uv run python viewer.py
```

Open results/board/dashboard.html in a browser. Repeat the same replay at nominal load settings 25, 50 and 75. Add --cnn to repeat with the CNN. Open-loop mode keeps sending at the planned pace and logs acknowledgments, errors, missing samples and event inference times. The recorder measures pace, queue and gap counts, inference, committed records and min heap. Treat nominal CPU loading as a controlled task setting, then measure its actual effect. Download and acknowledge one test's records before the next test to avoid mixing workloads.

## 4. Test recovery

A repeatable USB test uses the first 60 seconds of the exported trial. Run this with an empty pending queue and the board connected over USB-to-UART. Close other serial monitors first.

```powershell
& $py board_replay_check.py --port COM8 --manual-reset
& $py viewer.py
```

The first command streams the trial, reads the highest priority pending record without acknowledging it and waits for you. Tap the RESET button (RST or EN) once when prompted, keep USB plugged in, then press Enter in the terminal. It verifies that the record survived, compares each downloaded waveform to the corresponding 1,024 source samples, then saves and acknowledges it. Results go to a timestamped directory under results/board. Use --reset instead for an automatic reset through RTS or omit both flags to replay without resetting. Use --load 25, 50 or 75 for separate runs. This test checks a reset after writes finished. A power cut during a write is a separate experiment.

Capture incidents, leave some unacknowledged, restart, fetch them and compare their IDs/CRC. Test reset and power removal during flash writes separately. The firmware's journal keeps confirmed complete records until acknowledged and reclaimable; incomplete RAM windows can be lost. It refuses to overwrite unacknowledged records when storage fills. Use one controlled test at a time and preserve logs.

## 5. Optional wireless transfer · deferred for the USB demo

Use an isolated trusted hotspot. The demonstration broker uses plaintext MQTT; keep it off public or shared networks. Use a unique session string and the laptop's hotspot-interface IPv4 address. Never save hotspot credentials in Git.

### Automated restart test

Connect the laptop to a private 2.4 GHz hotspot that allows communication between clients. Leave the ESP32 on its UART USB socket. Run this from PowerShell in the project folder with other serial monitors closed.

```powershell
& .\scripts\wireless.ps1 -Port COM8
```

The local dialogs ask for the hotspot name and masked password. The script uses only the selected Wi-Fi adapter's private address, captures two windows and stops its own temporary broker after the first chunk. It restarts the broker, verifies that a complete retransmission matches the record still held on flash, and confirms the records after storing them. The board resets afterward to clear the in-memory connection settings. Check the timestamped wifi.json for PASS. If a failed transfer left records on the device, download them using the USB fetch command in section 3 before retrying. A broker restart exercises interruption at the MQTT layer. Switching off the hotspot is a separate radio test.

### Manual alternative

Laptop terminal 1

```powershell
& $py local_broker.py --bind 192.168.43.10
```

Terminal 2 (same laptop, replace the IP and session with yours):

```powershell
& $py blackbox_client.py --port COM8 wifi --broker 192.168.43.10 --session blackbox_demo_01
& $py blackbox_client.py --port COM8 stats
& $py mqtt_upload.py --broker 192.168.43.10 --session blackbox_demo_01 --policy ai
```

The serial client asks for hotspot credentials interactively and keeps them in board RAM. Board uploads are split into 512-byte chunks with a CRC, paced at about 1 KiB/s payload. The receiver persists and verifies the complete record before acknowledging it at the application level. Try disabling and restoring the hotspot mid-request; rerun the receiver using the same device identifier to deduplicate and resume. See the hardware test log for completed experiments.

## 6. Optional physical motion sensor

Unplug USB before wiring. Verify actual board pinout and module specifications. Use 3.3 V and a common ground.

| Module pin | ESP32-S3 |
|---|---|
| VCC (3.3 V compatible) | 3V3 |
| GND | GND |
| SDA | GPIO 8 |
| SCL | GPIO 9 |
| MPU6050 INT or ADXL345 INT1 (optional) | GPIO 4 |

For ADXL345, configure I2C mode as required by the breakout (CS high, SDO selects 0x53 or 0x1D). Its full-resolution acceleration data are converted to a common approximate 4096-counts-per-g representation. Calibrate scale and check axes before collecting data. The MPU6050 driver (0x68/0x69) was tested on the ESP32-S3. The ADXL345 path is untested on hardware.

### Run the live test

With the board flashed, close other serial monitors. Run `python motion_demo.py` with the CH343 UART bridge. Select **Start live test** and follow the 62-second sequence. The board saves each triggered clip. The host records prompt timing, device predictions and counter changes under `results/release_checks`. The trial stays outside the training dataset. For a different USB adapter, use `python motion_board.py live --port COM8` with your actual port.

### Guided collection

Close any serial monitor. Connect the board over its USB-to-UART port. From the project root, run the following command to open the guide. It uses Python with Tk and pyserial and detects the CH343 adapter.

```powershell
python -B .\motion_guide.py
```

1. Tape the edges of the sensor board to a closed notebook or small empty box. Keep all exposed pins clear of metal. Leave the ESP32 on the desk with slack in the wires. Use the same setup for all three activities.
2. Press **Start recording** once per 30-second session. Follow the instructions in the window. Each active session gives four cues at 3, 10, 17 and 24 seconds. Rest between cues.
3. **Normal** begins with quiet recordings. For later normal sessions, slide the support slowly about 1 cm per cue.
4. **Tap** means a single gentle fingertip tap on the support per cue. Leave the sensor, board and cables alone.
5. **Vibration** means holding the support by its edge and gently wiggling it up and down a few millimeters for two seconds per cue. Do not lift the ESP32, pull on wires, or hit the desk.
6. Choose **Save session** only if you followed the displayed instructions. If you missed a cue, bumped the support or saw it slip, choose **Redo**. Check the mounting if no event is detected. Avoid increasing impact force.
7. Collect at least five separate recordings per class. Quitting between sessions is fine. The guide resumes using the files already in `data/motion`. Raw takes and quality reports are kept in `results/motion_sessions`. An unconfirmed take stays out of training. The guided checks catch discontinuities and missing events. Only the operator can verify what physically happened.

To review accepted sessions without opening the serial port, run the following command. It compares each accepted CSV to the original capture and estimates how many of the four cues produced complete events. Inspect mismatched cues before training.

```powershell
python -B .\motion_capture.py
```

Keep all windows from each session together when splitting training and test data. The experiment measures responses to bench motions. Do not interpret these as verified collisions on an industrial robot.

### Run the installed model

The trained model is in the ESP32-S3 application. A restart returns the recorder to idle. Close the data collection window and any serial monitor before using the same port. Run these commands in the project root for a 30-second demonstration.

```powershell
$py = 'python'
& $py -B .\motion_board.py live --seconds 30
```

Allow two seconds at the start, tap the support once, wait eight seconds, then gently wiggle its edge for two seconds. Predictions appear after the device has captured the following 768 samples, about 3.84 s at 200 Hz. A quiet sensor may produce no predictions because it did not trigger. The timed demonstration saves detected events to the board and writes a local log in `results/motion`. It returns to idle on completion.

Use `motion_board.py arm` to keep motion recording enabled after the script exits, `motion_board.py idle` to stop recording, or `motion_board.py verify` to replay the reserved test clips in RAM. The latter requires the local test files. The live display and the standalone mode both use the trained classifier.

### Retrain only when the dataset changes

```powershell
uv run --no-project --python 3.12 --with-requirements requirements-inference.txt python motion_train.py --deploy
pio run -d firmware -e esp32s3 --target upload --upload-port COM8
& $py blackbox_client.py --port COM8 motion --trained
```

Run the guide on a fresh checkout to collect your own dataset. The training command uses the accepted sessions and their original capture logs. It exports model headers. The build command installs the updated firmware. The final command enables trained motion mode. Omit `--trained` for the threshold baseline. Robot torque inference remains separate.

## 7. Evidence to save

- Build log and SDK configuration; both fixture reports and timing CSVs.
- Actual sensor sample-rate and gap measurement, if a sensor is used.
- Recording and transport logs at each induced task load level.
- Board free/minimum heap, internal heap, PSRAM size, arena and timing.
- Interrupted-write recovery and reconnect observations.
- Retention/latency across equal total RAM after measuring actual task and arena memory.

The optional logic analyzer can independently time GPIO 5 (trigger processing), GPIO 6 (inference) and GPIO 7 (flash append). Common GND is required. ST remote model-only benchmarking remains optional. No Pi is required.

References: [ESP-IDF 5.5](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32s3/), [TFLite Micro component](https://components.espressif.com/components/espressif/esp-tflite-micro), [ADXL345 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/adxl345.pdf).
