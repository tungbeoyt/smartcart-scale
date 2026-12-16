import ctypes as c
from pathlib import Path
import time
import scale_gpio as scale

read_frame = c.CDLL(str(Path(__file__).resolve().with_name("hx_pulse.so"))).hx_frame
read_frame.argtypes = [c.c_int, c.c_int, c.POINTER(c.c_int)]
read_frame.restype = c.c_int


class FastHX(scale.HX):
    def frame(self):
        deadline = time.monotonic()+1.25
        while self.lines.get():
            if time.monotonic() >= deadline:
                raise OSError("DT stuck HIGH")
            time.sleep(.002)
        result = c.c_int()
        code = read_frame(self.lines.dt, self.lines.sck, c.byref(result))
        if code:
            self.lines.set(0)
            raise OSError(["", "GPIO error", "SCK timing overrun",
                           "DT LOW after pulse 25", "ADC saturated"][code])
        return result.value


if __name__ == "__main__":
    scale.HX = FastHX
    scale.main()
