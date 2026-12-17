# cydRemote

`cydRemote` turns an ESP32 Cheap Yellow Display (CYD, ESP32-2432S028R) into a
touchscreen remote for IR-controlled equipment. Tap a channel preset or press a
physical volume button, and the CYD sends the command over Bluetooth Low Energy
(BLE). A separate Pico W running `irRemote` looks up the command in its IR
library and transmits the signal.

## Main files

| File | Role |
| --- | --- |
| [`main.py`](main.py) | MicroPython boot entry point. Imports `menu` to start the remote. |
| [`menu.py`](menu.py) | Runs the app: loads the channel screen, maps and debounces physical buttons, sends IR commands, manages BLE retries, and handles light sleep and wake. |
| [`cyd.py`](cyd.py) | Manages the touchscreen UI: loads screen layouts from JSON, draws buttons and connection status, maps taps to actions, and controls the backlight. |
| [`channels.json`](channels.json) | The screen loaded at startup. Defines channel presets and the IR command sequence for each touchscreen button. |
| [`lib/pico_string.py`](lib/pico_string.py) | BLE client. Finds `PicoW-String`, discovers its writable characteristic, sends commands, and clears the connection after a failed write. |
| [`lib/ili9341.py`](lib/ili9341.py), [`lib/xpt2046.py`](lib/xpt2046.py) | Drivers for the LCD and touchscreen controller. |

## Setup and use

1. Install ESP32 MicroPython with BLE support on the CYD and start `irRemote` on
   the Pico W. The Pico W should advertise as `PicoW-String`.
2. Copy `main.py`, `menu.py`, `cyd.py`, `channels.json`, and the `lib/` directory
   to the CYD, preserving the directory layout. Restart the CYD.
3. Tap a channel preset or use physical buttons **1** (volume up), **2** (mute),
   and **3** (volume down). Buttons **4** and **5** wake the display.

The backlight turns off after 60 seconds of display inactivity. After 10 minutes
without a button press, the CYD shuts down BLE and enters light sleep. Button 4
or 5 wakes it through GPIO35, and the CYD automatically reconnects to the Pico W.
If reconnecting fails, the next IR command tries again. The serial log reports
how long the sleep call lasted and the ESP32 wake reason.

## Customize the channel screen

Edit `channels.json` to change button labels, positions, and commands. Set
`callback_id` to `IR ` followed by the command or a comma-separated sequence.
For example, `"IR T 5,T 0,T 3"` sends three keys to enter channel 503. Key names
must match the Pico W's `keys.ir`.

## Use the BLE client directly

To send commands from a MicroPython script, copy `lib/pico_string.py` to the
CYD's `lib/` directory and use `PicoWStringClient`:

```python
from pico_string import PicoWStringClient

remote = PicoWStringClient()
remote.connect()
remote.send("Y VU")
remote.send_key("Y", "VM")
remote.send_sequence(("T 5", "T 0", "T 3"))
remote.disconnect()
```

Commands use `T`, `D`, `Y`, or `R` followed by a key name; `U P` inserts a pause.
The server accepts up to 100 bytes per write. If the client cannot negotiate a
larger BLE MTU, it uses the default 20-byte payload limit. A BLE write
acknowledgment confirms delivery to the characteristic, not IR transmission.
