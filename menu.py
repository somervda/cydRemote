
import time
import esp32
from machine import EXT1_WAKE, Pin, lightsleep, wake_reason

from cyd import CYD
from pico_string import BLETimeoutError, PicoWStringClient

LIGHTSLEEP_AFTER_MS = 10 * 60 * 1000
LIGHTSLEEP_RETRY_MS = 5_000
MAX_CONNECTION_ATTEMPTS = 3
HOME_SCREEN = "home.json"
HOME_INPUT_COMMANDS = {
    "channels.json": "Y hdmi1",
    "dvd.json": "Y hdmi4",
}
BUTTON_POLL_MS = 20
BUTTON_STABLE_SAMPLES = 3  # About 40 ms from the first sample at a 20 ms poll interval.
BUTTON_REPEAT_MS = 300
GPIO_BUTTON_COMMANDS = {
    1: "IR Y VU",
    2: "IR Y VM",
    3: "IR Y VD",
}
WAKE_BUTTON_CODES = (4, 5)

sampled_button_code = 0
button_sample_count = 0
active_button_code = 0
last_button_press_ms = 0

bit0 = Pin(22, Pin.IN)
bit1 = Pin(27, Pin.IN)
bit2 = Pin(35, Pin.IN)


def gpio_button_code():
    return bit0.value() | (bit1.value() << 1) | (bit2.value() << 2)


def read_button_code():
    """Return a debounced press or a repeat of the same held button."""
    global sampled_button_code, button_sample_count
    global active_button_code, last_button_press_ms

    code = gpio_button_code()
    if code != sampled_button_code:
        sampled_button_code = code
        button_sample_count = 0

    if button_sample_count < BUTTON_STABLE_SAMPLES:
        button_sample_count += 1
    if button_sample_count < BUTTON_STABLE_SAMPLES:
        return 0

    if code == 0:
        active_button_code = 0
        return 0

    now = time.ticks_ms()
    if active_button_code != 0:
        # Ignore other codes until release, even if they persist long enough
        # to pass debounce (for example, volume down releasing through mute).
        if code != active_button_code or code not in GPIO_BUTTON_COMMANDS:
            return 0
        if time.ticks_diff(now, last_button_press_ms) < BUTTON_REPEAT_MS:
            return 0

    active_button_code = code
    last_button_press_ms = now
    return code


def connect_remote():
    """Connect to the Pico W over BLE with retries; True if connected."""

    if remote.is_connected():
        return True

    for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1):
        cyd.show_connection_status(attempt, MAX_CONNECTION_ATTEMPTS)
        try:
            remote.connect()
        except (OSError, BLETimeoutError) as error:
            print("Bluetooth connection failed:", error)
            remote.deinit()
        else:
            cyd.draw_screen()
            return True

    cyd.draw_screen()
    return False


def handle_backlight(enabled):
    """Wake or sleep the display independently of BLE."""
    print("handle_backlight",enabled)
    if enabled:
        cyd.display.sleep(False)
        # Give the ILI9341 time to settle before polling resumes.
        time.sleep_ms(120)
    else:
        cyd.display.sleep(True)


def configure_wake_pin():
    wake_on_gpio = getattr(esp32, "wake_on_gpio", None)
    if wake_on_gpio is not None:
        # Clear any GPIO wake mask left over from a previous run.
        wake_on_gpio((), esp32.WAKEUP_ANY_HIGH)
    esp32.wake_on_ext1((bit2,), esp32.WAKEUP_ANY_HIGH)


def enter_lightsleep():
    """Return True only when the ESP32 reports a GPIO35 EXT1 wake."""
    # Shut BLE down cleanly so the link can be re-established from
    # scratch after waking instead of resuming a suspended connection.
    remote.deinit()
    if bit2.value():
        print("Light sleep deferred: GPIO35 is already high")
        return False

    cyd.set_backlight(False)
    print("Entering light sleep (GPIO35 wake)")
    started = time.ticks_ms()
    try:
        lightsleep()
    except OSError as error:
        print("Light sleep failed:", error)
        return False

    reason = wake_reason()
    elapsed = time.ticks_diff(time.ticks_ms(), started)
    print("Light sleep returned after", elapsed, "ms; wake reason:", reason)
    return reason == EXT1_WAKE


def handle_button(callback_id):
    """Handle a touchscreen action or send a physical button's IR command."""

    global last_button_activity
    last_button_activity = time.ticks_ms()

    print("Button pressed:", callback_id)
    if callback_id.startswith("SCREEN "):
        filename = callback_id[7:]
        input_command = None
        if cyd.last_screen_filename == HOME_SCREEN:
            input_command = HOME_INPUT_COMMANDS.get(filename)
        cyd.change_screen(filename)
        if input_command is not None:
            send_ir_command(input_command)
        return

    if callback_id.startswith("IR "):
        send_ir_command(callback_id[3:])
    else:
        print("Unknown action:", callback_id)


def send_ir_command(command):
    if not connect_remote():
        return

    print("Sending", command)
    try:
        remote.send(command)
    except (OSError, BLETimeoutError) as error:
        print("Bluetooth send failed:", error)


def process_button_code(button_code):
    """Wake the display and handle a physical button press."""
    global last_button_activity

    if button_code == 0:
        return

    if button_code in WAKE_BUTTON_CODES:
        last_button_activity = time.ticks_ms()
        cyd.set_backlight(True)
        if button_code == 4:
            cyd.swap_screen()
        elif cyd.last_screen_filename != HOME_SCREEN:
            cyd.change_screen(HOME_SCREEN)
        return

    command = GPIO_BUTTON_COMMANDS.get(button_code)
    if command is None:
        print("Unknown button code:", button_code)
        return

    cyd.set_backlight(True)
    handle_button(command)


remote = PicoWStringClient()
last_button_activity = time.ticks_ms()
sleep_retry_at = None
cyd = CYD(callback=handle_button, backlight_callback=handle_backlight)
configure_wake_pin()

# Load and display buttons immediately before polling starts.
cyd.change_screen(HOME_SCREEN)

# Connect BLE at startup (previously triggered by the init backlight callback).
connect_remote()

print("Screen:", cyd.get_screen_id())
print("Buttons:", cyd.list_buttons())

while True:

    cyd.poll()
    process_button_code(read_button_code())

    now = time.ticks_ms()
    if sleep_retry_at is not None and time.ticks_diff(now, sleep_retry_at) >= 0:
        sleep_retry_at = None

    if (
        sleep_retry_at is None
        and time.ticks_diff(now, last_button_activity) >= LIGHTSLEEP_AFTER_MS
    ):
        if enter_lightsleep():
            last_button_activity = time.ticks_ms()
            # Capture the wake press before the display and BLE delays.
            wake_button_code = read_button_code()
            for _ in range(BUTTON_STABLE_SAMPLES - 1):
                if wake_button_code:
                    break
                time.sleep_ms(BUTTON_POLL_MS)
                wake_button_code = read_button_code()
            cyd.reopen_last_screen()
            connect_remote()
            process_button_code(wake_button_code)
        else:
            sleep_retry_at = time.ticks_add(time.ticks_ms(), LIGHTSLEEP_RETRY_MS)

    time.sleep_ms(BUTTON_POLL_MS)
