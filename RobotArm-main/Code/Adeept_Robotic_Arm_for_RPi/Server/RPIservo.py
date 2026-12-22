#!/usr/bin/env python3
"""PCA9685 output and interruptible motion for the Adeept arm."""
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import time

ARM_CHANNELS = 5
CHANNELS = 16
DEFAULT_PLAN = Path(__file__).with_name("plan.json")
STEP_INTERVAL = 0.01
POSITION_STEPS = 30
WAYPOINT_PAUSE = 1.0

log = logging.getLogger(__name__)


class ServoOutput:
    def __init__(self):
        from adafruit_motor.servo import Servo
        from adafruit_pca9685 import PCA9685
        from board import SCL, SDA
        from busio import I2C

        self.bus = I2C(SCL, SDA)
        self.pca = None
        try:
            self.pca = PCA9685(self.bus, address=0x40)
            self.pca.frequency = 50
            self.servos = [
                Servo(channel, min_pulse=500, max_pulse=2400, actuation_range=180)
                for channel in (self.pca.channels[index] for index in range(CHANNELS))
            ]
        except Exception:
            self.close()
            raise

    def __call__(self, channel, angle):
        self.servos[channel].angle = angle

    def close(self):
        try:
            if self.pca is not None:
                self.pca.deinit()
        finally:
            self.bus.deinit()


def validate_position(position, channels):
    if not isinstance(position, list) or len(position) != channels:
        raise ValueError(f"Expected a position with {channels} angles")
    if any(type(angle) not in (int, float) or not 0 <= angle <= 180 for angle in position):
        raise ValueError("Servo angles must be numbers between 0 and 180")
    return position.copy()


class ServoCtrl(threading.Thread):
    def __init__(self, output, plan_path=DEFAULT_PLAN):
        super().__init__(name="servo-motion")
        self._output = output
        self.plan_path = Path(plan_path)
        self.initAngle = [90] * CHANNELS
        self._angles = self.initAngle.copy()
        self._ready = threading.Condition()
        self._motion = None
        self._owner = None
        self._jog_channel = None
        self._closed = False
        self._failure = None
        self._plan = self._load_plan()

    def _load_plan(self):
        try:
            with self.plan_path.open() as file:
                saved = json.load(file)
            if not isinstance(saved, list):
                raise ValueError("Expected a list of arm positions")
            return [validate_position(position, ARM_CHANNELS) for position in saved]
        except FileNotFoundError:
            return []
        except (ValueError, OSError):
            log.exception("Could not load plan from %s", self.plan_path)
            return []

    def _write(self, channel, angle):
        self._output(channel, angle)
        self._angles[channel] = angle

    def moveInit(self):
        with self._ready:
            self._require_available()
            self._set_motion(None)
            for channel, angle in enumerate(self.initAngle):
                self._write(channel, angle)

    def servoAngle(self):
        with self._ready:
            return self._angles.copy()

    def _require_available(self):
        if self._failure is not None:
            raise RuntimeError("Servo output failed. Restart the controller after checking the HAT.")
        if self._closed:
            raise RuntimeError("Servo controller is closed")

    def _set_motion(self, motion, owner=None, jog_channel=None):
        self._motion = motion
        self._owner = owner
        self._jog_channel = jog_channel
        self._ready.notify_all()

    def singleServo(self, channel, direction, speed, *, owner=None, duration=None):
        if not 0 <= channel < CHANNELS or direction not in (-1, 1) or not 0 < speed <= 180:
            raise ValueError("Invalid servo jog")
        with self._ready:
            self._require_available()
            self._set_motion(self._jog(channel, direction * speed, duration), owner, channel)

    def _jog(self, channel, delta, duration):
        deadline = time.monotonic() + duration if duration is not None else None
        while deadline is None or time.monotonic() < deadline:
            angle = max(0, min(180, self._angles[channel] + delta))
            if angle != self._angles[channel]:
                self._write(channel, angle)
            if angle in (0, 180):
                return
            yield STEP_INTERVAL

    def stopWiggle(self, *, owner=None, channel=None):
        with self._ready:
            if self._jog_channel is None:
                return
            if owner is not None and self._owner is not owner:
                return
            if channel is None or self._jog_channel == channel:
                self._set_motion(None)

    def moveThreadingStop(self, *, owner=None):
        with self._ready:
            if owner is None or self._owner is owner:
                self._set_motion(None)

    def createNewPlan(self):
        with self._ready:
            self._plan.clear()

    def newPlanAppend(self):
        with self._ready:
            self._plan.append(self._angles[:ARM_CHANNELS])

    def savePlanJson(self):
        with self._ready:
            plan = self._plan.copy()
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", dir=self.plan_path.parent, delete=False
            ) as file:
                temporary_path = Path(file.name)
                json.dump(plan, file)
                file.write("\n")
            os.replace(temporary_path, self.plan_path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def planThreadingStart(self, *, owner=None):
        with self._ready:
            self._require_available()
            if self._plan:
                self._set_motion(self._play_plan(self._plan.copy()), owner)

    def _play_plan(self, plan):
        for index, position in enumerate(plan):
            yield from self._move_to(position)
            if index + 1 < len(plan):
                yield WAYPOINT_PAUSE

    def _move_to(self, position):
        start = self._angles[:len(position)]
        for step in range(1, POSITION_STEPS + 1):
            for channel, (initial, target) in enumerate(zip(start, position)):
                angle = target if step == POSITION_STEPS else round(
                    initial + (target - initial) * step / POSITION_STEPS
                )
                if angle != self._angles[channel]:
                    self._write(channel, angle)
                    yield STEP_INTERVAL

    def close(self):
        with self._ready:
            self._closed = True
            self._set_motion(None)
        if self.is_alive():
            self.join()

    def run(self):
        with self._ready:
            while not self._closed:
                self._ready.wait_for(lambda: self._motion is not None or self._closed)
                if self._closed:
                    return
                motion = self._motion
                try:
                    delay = next(motion)
                except StopIteration:
                    self._set_motion(None)
                except Exception as error:
                    log.exception("Motion stopped after a servo output error")
                    self._failure = error
                    self._set_motion(None)
                else:
                    self._ready.wait_for(lambda: self._motion is not motion, timeout=delay)


if __name__ == "__main__":
    output = ServoOutput()
    try:
        controller = ServoCtrl(output)
        while True:
            for goal in (90, 20, 160):
                for delay in controller._move_to([goal, goal]):
                    time.sleep(delay)
                time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        output.close()
