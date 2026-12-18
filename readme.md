# cydRemote

`cydRemote` turns an ESP32 Cheap Yellow Display (CYD, ESP32-2432S028R) into a
touchscreen remote for Fios, DVD, and receiver equipment. Tap a touchscreen
control or press a physical volume button, and the CYD sends the command over
Bluetooth Low Energy (BLE). A separate Pico W running `irRemote` looks up the
command in its IR library and transmits the signal.

## Architecture

![The CYD sends commands over BLE to a Raspberry Pi Pico W, which transmits IR signals using a raw IR file captured with a Flipper Zero.](architecture.jpg)

The Flipper Zero captures raw IR signals for the Pico W's `keys.ir` file. In
normal use, the CYD sends key names over BLE, and `irRemote` on the Pico W
looks them up in that file and transmits the corresponding IR signals.

## Main files

| File | Role |
| --- | --- |
| [`main.py`](main.py) | MicroPython boot entry point. Imports `menu` to start the remote. |
| [`menu.py`](menu.py) | Runs the app: handles navigation, maps and debounces physical buttons, sends IR commands, manages BLE retries, and handles light sleep and wake. |
| [`cyd.py`](cyd.py) | Manages the touchscreen UI: loads screen layouts from JSON, draws buttons and connection status, maps taps to actions, and controls the backlight. |
| [`home.json`](home.json) | Startup screen with buttons for Fios, DVD, and Receiver. |
| [`channels.json`](channels.json) | Fios channel presets and their IR command sequences. |
| [`fios.json`](fios.json) | Fios cursor, channel up/down, and system controls. |
| [`dvd.json`](dvd.json) | DVD playback, disc, and power controls. |
| [`dvd2.json`](dvd2.json) | DVD cursor, menu, display, and audio controls. |
| [`receiver.json`](receiver.json) | Receiver HDMI 1–4, display, volume, and mute controls. |
| [`lib/pico_string.py`](lib/pico_string.py) | BLE client. Finds `PicoW-String`, discovers its writable characteristic, sends commands, and clears the connection after a failed write. |
| [`lib/ili9341.py`](lib/ili9341.py), [`lib/xpt2046.py`](lib/xpt2046.py) | Drivers for the LCD and touchscreen controller. |

## Setup and use

1. Install ESP32 MicroPython with BLE support on the CYD. On the Pico W, use
   the updated `keys.ir` from `irRemote` so all four HDMI inputs and the
   receiver Display command are available. Start `irRemote`; the Pico W
   should advertise as `PicoW-String`.
2. Copy `main.py`, `menu.py`, `cyd.py`, all six screen JSON files listed above,
   and the `lib/` directory to the CYD, preserving the directory layout. Restart
   the CYD.
3. Choose an area from the Home screen:

| Home button | Controls | Receiver input command |
| --- | --- | --- |
| **Fios** | Opens channel presets. Button **4** swaps to cursor and system controls. | `Y hdmi1` |
| **DVD** | Opens playback controls. Button **4** swaps to navigation and menus. | `Y hdmi4` |
| **Receiver** | HDMI 1–4, Display, Volume Up, Volume Down, and Mute. | None on entry |

Input selection runs when entering Fios or DVD from Home. Swapping pages does
not resend the command. The selected screen opens even if BLE is unavailable.

| Physical button | Action |
| --- | --- |
| **1** | Volume up |
| **2** | Mute |
| **3** | Volume down |
| **4** | Swap between Fios channel presets and controls, or between DVD playback and menu pages. On Home and Receiver, just wake the display. |
| **5** | Return to Home, or just wake the display if already there. |

The backlight turns off after 60 seconds of display inactivity. After 10 minutes
without a button press, the CYD shuts down BLE and enters light sleep. Button 4
or 5 wakes it through GPIO35. The CYD reopens the last screen, automatically
reconnects to the Pico W, and applies the wake button's navigation action.
If reconnecting fails, the next IR command tries again. The serial log reports
how long the sleep call lasted and the ESP32 wake reason.

## Customize screens

Edit a screen's JSON file to change button labels, positions, and commands. Set
`callback_id` to `IR ` followed by the command or a comma-separated sequence.
For example, `"IR T 5,T 0,T 3"` sends three keys to enter channel 503. Key names
must match the Pico W's `keys.ir`.

Set `callback_id` to `SCREEN <filename>` to open another screen on tap. For
example, `"SCREEN channels.json"` opens the Fios channel presets. To change
the receiver inputs selected when entering Fios or DVD from Home, edit
`HOME_INPUT_COMMANDS` in `menu.py`.

Set the optional top-level `swap_with` field to a partner filename for
physical button 4. For two-way swapping, set the field in both files to point
to each other.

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
