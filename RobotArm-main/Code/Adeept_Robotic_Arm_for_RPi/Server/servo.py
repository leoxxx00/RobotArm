#!/usr/bin/env python3
"""Run the single-servo sweep from the tutorial."""
import time

from RPIservo import ServoOutput


def test(output, channel):
    for sweep in (range(180), range(180, 0, -1)):
        for angle in sweep:
            output(channel, angle)
            time.sleep(0.01)
        time.sleep(0.5)


if __name__ == "__main__":
    output = ServoOutput()
    try:
        while True:
            test(output, 0)
    except KeyboardInterrupt:
        pass
    finally:
        output.close()
