
import time
import esp32
from machine import lightsleep
from machine import Pin

WAKE_PIN = 35
LIGHTSLEEP_AFTER_MS = 10 * 60 * 1000
MAX_CONNECTION_ATTEMPTS = 3

last_button_code = 0
last_button_time = 0

bit0 = Pin(22, Pin.IN)
bit1 = Pin(27, Pin.IN)
bit2 = Pin(WAKE_PIN, Pin.IN)



from cyd import CYD
from pico_string import BLETimeoutError, PicoWStringClient

def read_button_code():
    # Returns an integer based on the values of gpio 22,27,35.
    # Debounces: if the same button code is seen again within 500ms,
    # it is ignored and 0 is returned instead.
    global last_button_code, last_button_time

    code = bit0.value() | (bit1.value() << 1) | (bit2.value() << 2)
    now = time.ticks_ms()
    if code == last_button_code and time.ticks_diff(now, last_button_time) < 500:
        return 0
    last_button_code = code
    last_button_time = now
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
    """Wake display and reconnect BLE when backlight turns on, or shut both down."""
    print("handle_backlight",enabled)
    if enabled:
        cyd.display.sleep(False)
        # Give the ILI9341 time to settle before polling resumes.
        time.sleep_ms(120)
        connect_remote()
    else:
        remote.deinit()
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
    """Handle a touchscreen button press, sending the IR command if it is one."""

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
    """Send the IR command for a physical button code."""

    if button_code == 1:
        handle_button("IR Y VU")
    elif button_code == 2:
        handle_button("IR Y VM")
    elif button_code == 3:
        handle_button("IR Y VD")
    elif button_code == 0:
        pass
    else:
        print("Unknown button code:", button_code)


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
