
import time
import esp32
from machine import lightsleep
from machine import Pin

WAKE_PIN = 35
LIGHTSLEEP_AFTER_MS = 10 * 60 * 1000
MAX_CONNECTION_ATTEMPTS = 3
BUTTON_STABLE_SAMPLES = 3  # About 40 ms from the first sample at a 20 ms poll interval.
BUTTON_REPEAT_MS = 300
GPIO_BUTTON_COMMANDS = {
    1: "IR Y VU",
    2: "IR Y VM",
    3: "IR Y VD",
}

sampled_button_code = 0
button_sample_count = 0
active_button_code = 0
last_button_press_ms = 0

bit0 = Pin(22, Pin.IN)
bit1 = Pin(27, Pin.IN)
bit2 = Pin(WAKE_PIN, Pin.IN)



from cyd import CYD
from pico_string import BLETimeoutError, PicoWStringClient

def read_button_code():
    """Return a debounced press or a repeat of the same held button."""
    global sampled_button_code, button_sample_count
    global active_button_code, last_button_press_ms

    code = bit0.value() | (bit1.value() << 1) | (bit2.value() << 2)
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
    global last_connection_failure

    if remote.is_connected():
        return True

    for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1):
        cyd.show_connection_status(attempt, MAX_CONNECTION_ATTEMPTS)
        try:
            remote.connect()
        except (OSError, BLETimeoutError) as error:
            print("Bluetooth connection failed:", error)
            remote.deinit()
            if attempt == MAX_CONNECTION_ATTEMPTS:
                last_connection_failure = time.ticks_ms()
                cyd.draw_screen()
                return False
        else:
            break

    last_connection_failure = None
    cyd.draw_screen()
    return True


def handle_backlight(enabled):
    """Wake or sleep the display without disconnecting BLE."""
    print("handle_backlight",enabled)
    if enabled:
        cyd.display.sleep(False)
        # Give the ILI9341 time to settle before polling resumes.
        time.sleep_ms(120)
        connect_remote()
    else:
        cyd.display.sleep(True)


def enter_lightsleep():
    """Sleep until GPIO 35 goes high."""
    print("enter_lightsleep")
    # Shut BLE down cleanly so the link can be re-established from
    # scratch after waking instead of resuming a suspended connection.
    remote.deinit()
    esp32.wake_on_ext1((bit2,), esp32.WAKEUP_ANY_HIGH)
    lightsleep()




def handle_button(callback_id):
    """Handle a button press, sending the IR command if it is one."""

    global last_button_activity
    last_button_activity = time.ticks_ms()

    print("Button pressed:", callback_id)
    if callback_id.startswith("IR "):
        # If wake just failed, let the next tap retry instead of blocking twice.
        if (
            last_connection_failure is not None
            and time.ticks_diff(time.ticks_ms(), last_connection_failure) < 250
        ):
            return
        if not connect_remote():
            return

        command = callback_id[3:]
        print("Sending", command)
        try:
            remote.send(command)
        except (OSError, BLETimeoutError) as error:
            print("Bluetooth send failed:", error)
    else:
        print("Unknown action:", callback_id)


def process_button_code(button_code):
    """Wake the display and send the IR command for a physical button code."""

    if button_code == 0:
        return

    command = GPIO_BUTTON_COMMANDS.get(button_code)
    if command is None:
        print("Unknown button code:", button_code)
        return

    cyd.set_backlight(True)
    handle_button(command)


remote = PicoWStringClient()
last_connection_failure = None
last_button_activity = time.ticks_ms()
cyd = CYD(callback=handle_button, backlight_callback=handle_backlight)

# Load and display buttons immediately before polling starts.
cyd.change_screen("channels.json")

# Connect BLE at startup (previously triggered by the init backlight callback).
connect_remote()

print("Screen:", cyd.get_screen_id())
print("Buttons:", cyd.list_buttons())

while True:

    cyd.poll()

    # After 10 minutes with no button presses, go to lightsleep.
    if time.ticks_diff(
        time.ticks_ms(), last_button_activity
    ) >= LIGHTSLEEP_AFTER_MS:
        enter_lightsleep()
        cyd.reopen_last_screen()
        # If the backlight was already on before sleep, the backlight
        # callback won't fire, so reconnect BLE explicitly.
        connect_remote()
        # Restart the idle timer from the moment we woke up.
        last_button_activity = time.ticks_ms()

    process_button_code(read_button_code())

    time.sleep_ms(20)
