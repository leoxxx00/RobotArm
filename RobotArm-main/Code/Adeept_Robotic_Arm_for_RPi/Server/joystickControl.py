#!/usr/bin/env python3
"""Read the two joysticks using the Arm HAT's ADC and GPIO buttons."""
from contextlib import ExitStack
import time

from PCF8591 import PCF8591
from RPIservo import ARM_CHANNELS, ServoOutput

LEFT_PIN = 17
RIGHT_PIN = 18


class Joystick:
    def __init__(self, adc, left, right):
        self.adc = adc
        self.left = left
        self.right = right
        self.use_wrist = False

    def read(self):
        left = self.left.is_pressed
        right = self.right.is_pressed
        if left:
            self.use_wrist = True
        elif right:
            self.use_wrist = False

        channels = (0, 1, 2, 3 if self.use_wrist else 4)
        directions = (1, -1, 1, 1)
        motion = None
        for adc_channel, (servo_channel, direction) in enumerate(zip(channels, directions)):
            reading = self.adc.read(adc_channel)
            if reading <= 30:
                motion = (servo_channel, direction)
            elif reading >= 210:
                motion = (servo_channel, -direction)
        return left, right, motion


def open_joystick(resources):
    from gpiozero import Button

    adc = PCF8591()
    resources.callback(adc.close)
    left = resources.enter_context(Button(LEFT_PIN, pull_up=True))
    right = resources.enter_context(Button(RIGHT_PIN, pull_up=True))
    return Joystick(adc, left, right)


def main():
    with ExitStack() as resources:
        joystick = open_joystick(resources)
        output = ServoOutput()
        resources.callback(output.close)
        angles = [90] * ARM_CHANNELS
        for channel, angle in enumerate(angles):
            output(channel, angle)
        while True:
            _, _, motion = joystick.read()
            if motion is not None:
                channel, direction = motion
                angle = max(0, min(180, angles[channel] + direction))
                if angle != angles[channel]:
                    output(channel, angle)
                    angles[channel] = angle
            time.sleep(0.01)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
