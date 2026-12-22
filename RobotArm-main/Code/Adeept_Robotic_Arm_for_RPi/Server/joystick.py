#!/usr/bin/env python3
"""Print direction changes for the left joystick."""
from contextlib import ExitStack
import time

from PCF8591 import PCF8591
from joystickControl import LEFT_PIN


def direction(adc, button):
    x, y, reference = (adc.read(channel) for channel in range(3))
    if button.is_pressed:
        return "pressed"
    if y <= 5:
        return "left"
    if y >= 200:
        return "right"
    if abs(y - 125) < 15 and reference == 255:
        return "home"
    if x <= 5:
        return "down"
    if x >= 200:
        return "up"
    return "home"


def main():
    from gpiozero import Button

    with ExitStack() as resources:
        adc = PCF8591()
        resources.callback(adc.close)
        button = resources.enter_context(Button(LEFT_PIN, pull_up=True))
        previous = None
        while True:
            current = direction(adc, button)
            if current != previous:
                print(current)
                previous = current
            time.sleep(0.1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
