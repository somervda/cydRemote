
import time
import esp32
from machine import lightsleep
from machine import Pin

WAKE_PIN = 35
LIGHTSLEEP_AFTER_MS = 2 * 60 * 1000
MAX_CONNECTION_ATTEMPTS = 3

bit0 = Pin(22, Pin.IN)
bit1 = Pin(27, Pin.IN)
bit2 = Pin(WAKE_PIN, Pin.IN)



from cyd import CYD
from pico_string import BLETimeoutError, PicoWStringClient

def read_button_code():
    # Returns an integer based on the values of gpio 22,27,35
    return bit0.value() | (bit1.value() << 1) | (bit2.value() << 2)

def connect_remote():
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
    esp32.wake_on_ext1((bit2,), esp32.WAKEUP_ANY_HIGH)
    lightsleep()




def handle_button(callback_id):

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
        # Restart the idle timer from the moment we woke up.
        last_button_activity = time.ticks_ms()

    b= read_button_code()
    if b>0:
        print(b)

    time.sleep_ms(20)
