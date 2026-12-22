#!/usr/bin/env python3
import time


class PCF8591:
    def __init__(self, address=0x48):
        from smbus import SMBus

        self.address = address
        self.bus = SMBus(1)

    def read(self, channel):
        if not 0 <= channel < 4:
            raise ValueError("ADC channel must be between 0 and 3")
        self.bus.write_byte(self.address, 0x40 | channel)
        self.bus.read_byte(self.address)  # First read returns the previous conversion.
        return self.bus.read_byte(self.address)

    def close(self):
        self.bus.close()


if __name__ == "__main__":
    adc = PCF8591()
    try:
        while True:
            print("Light intensity:", adc.read(0))
            print("temperature:", adc.read(1) - 234)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        adc.close()
