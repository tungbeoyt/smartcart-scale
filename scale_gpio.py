"""GPIO và xử lý số đo cho scale_fast.py."""
import argparse
from collections import deque
import hashlib
import hmac
import http.client
import json
import math
import os
from pathlib import Path
from statistics import median
import time
from urllib.request import Request, build_opener, ProxyHandler

CAL = Path(__file__).resolve().with_name("calibration_gpio.json")
DT, SCK = 17, 27  # BCM, header pins 11 and 13 on Pi 4


class Lines:
    """Linux GPIO character device v1, no Python packages needed on Pi 4."""
    def __init__(self):
        import fcntl
        import struct
        self.ioctl = fcntl.ioctl
        self.buf = bytearray(64)
        self.states = [bytes(64), bytes([1])+bytes(63)]
        def claim(pin, flag):
            req = bytearray(struct.pack("=64II64s32sIi", pin, *([0]*63),
                                       flag, b"", b"SmartCart HX711", 1, 0))
            self.ioctl(chip, 0xc000b403 | (len(req)<<16), req)
            return struct.unpack_from("=i", req, len(req)-4)[0]
        with open("/dev/gpiochip0","rb",buffering=0) as chip:
            self.dt = claim(DT,1)
            self.sck = claim(SCK,2)

    def get(self):
        self.ioctl(self.dt,0xc040b408,self.buf)
        return self.buf[0]

    def set(self, level):
        self.ioctl(self.sck,0xc040b409,self.states[level])


class HX:
    def __init__(self):
        self.lines = Lines()
        self.reset()

    def reset(self):
        self.lines.set(1)
        try:
            time.sleep(.002)
        finally:
            self.lines.set(0)
        time.sleep(.45)

    def frame(self):
        get, put = self.lines.get, self.lines.set
        deadline = time.monotonic()+1.25
        while get():
            if time.monotonic() > deadline:
                raise OSError("DT stuck HIGH, check pin 11 and power")
            time.sleep(.002)
        n = 0
        clock = time.perf_counter_ns
        for i in range(25):
            start = clock()
            try:
                put(1)
                while clock()-start < 1800:
                    pass
            finally:
                put(0)
            if clock()-start > 49000:
                raise OSError("SCK timing overrun")
            bit = get()
            if i < 24:
                n = (n<<1) | bit
            elif not bit:
                raise OSError("DT LOW after pulse 25, check pins 11/13")
        if n in (0x800000,0x7fffff):
            raise OSError("ADC saturated, check A+/A- and E+/E-")
        return n-(1<<24) if n & 0x800000 else n

    def read(self):
        for attempt in range(3):
            try:
                return self.frame()
            except OSError as exc:
                if attempt == 2:
                    raise
                print("Retry:",exc,flush=True)
                self.reset()


def check():
    hx = HX()
    vals = []
    start = time.monotonic()
    for i in range(30):
        try:
            x = hx.frame()
        except OSError as exc:
            print("Error",i,exc)
            if i >= 3 and not vals:
                break
            hx.reset()
            continue
        vals.append(x)
        print(i, round(time.monotonic()-start,3), x)
    print("Frames",len(vals),"of 30")
    if vals:
        print("min, median, max",min(vals),median(vals),max(vals))


def capture(hx, label):
    input(label + " Chờ đứng yên 5 giây rồi Enter ...")
    for _ in range(3):
        hx.read()
    data = [hx.read() for _ in range(31)]
    print("raw median/min/max:", median(data), min(data), max(data))
    return median(data), max(data) - min(data)


def save_cfg(cfg):
    tmp = CAL.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg))
    tmp.replace(CAL)


def tare(hx):
    cfg = json.loads(CAL.read_text())
    k = cfg["factor"]
    if not math.isfinite(k) or not k:
        raise SystemExit("Hệ số không hợp lệ, cần calibrate lại.")
    input("Lấy hết hàng ra, giữ cân đứng yên rồi nhấn Enter ...")
    print("Đang đo và kiểm tra điểm 0 ...", flush=True)
    for _ in range(20):
        hx.read()
    groups = deque(maxlen=9)
    for _ in range(60):
        block = [hx.read() for _ in range(5)]
        if max(block)-min(block) > 15*abs(k):
            groups.clear()
            continue
        groups.append(median(block))
        if len(groups)<9:
            continue
        a,b,c = [median(list(groups)[i:i+3]) for i in (0,3,6)]
        zero = (a+b)/2
        spread = (max(groups)-min(groups))/abs(k)
        drift = (b-a)/k
        offset = (c-zero)/k
        if spread <= 10 and abs(drift) <= 2 and abs(offset) <= 2:
            cfg["zero"] = zero
            save_cfg(cfg)
            print(f"Zero ADC {zero}, offset {offset:+.2f} g, span {spread:.2f} g")
            return
    raise SystemExit("Cân còn trôi hoặc rung, giữ nguyên điểm 0 cũ.")


def calibrate(hx, grams):
    if not math.isfinite(grams) or grams <= 0:
        raise SystemExit("Khối lượng chuẩn phải dương, đơn vị g")
    zero, noise = capture(hx, "Để giỏ rỗng trên bàn cân.")
    full, noise2 = capture(hx, f"Đặt thêm đúng {grams} g giữa giỏ.")
    if abs(full - zero) <= 20 * max(1, noise, noise2):
        raise SystemExit("Tín hiệu quá yếu hoặc nhiễu lớn, không lưu.")
    cfg = dict(zero=zero, factor=(full-zero)/grams, reference_g=grams)
    save_cfg(cfg)
    print(cfg)


def sample(window, value, now, tolerance):
    if window and now - window[-1][0] > 0.35:
        window.clear()
    window.append((now, value))
    while now - window[0][0] > 1.0:
        window.popleft()
    vals = [v for _, v in window]
    stable = (len(vals) >= 6 and now-window[0][0] >= 0.7
              and max(vals)-min(vals) <= tolerance)
    return round(median(vals), 2), stable


def send(client, url, key, payload):
    body = json.dumps(payload, allow_nan=False).encode()
    sig = hmac.new(key, body, hashlib.sha256).hexdigest()
    req = Request(url, data=body, headers={"X-Signature": sig,
                                         "Content-Type": "application/json"})
    with client.open(req, timeout=0.6) as response:
        if response.status != 204:
            raise OSError(f"HTTP {response.status}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["check","raw","calibrate","tare","watch","run","simulate"])
    parser.add_argument("--grams", type=float)
    parser.add_argument("--tare", action="store_true", help="Tare rồi theo dõi trong cùng phiên")
    args = parser.parse_args()
    if args.tare and args.mode != "watch":
        parser.error("--tare chỉ dùng với watch")
    if args.mode == "check":
        return check()
    if args.mode in ("calibrate","simulate") and args.grams is None:
        parser.error("Thiếu --grams")
    sim = args.mode == "simulate"
    push = args.mode in ("run","simulate")
    if push:
        key = os.environ["SCALE_KEY"].encode()
        if len(key) < 32:
            parser.error("SCALE_KEY quá ngắn")
        url = os.environ["SCALE_URL"]
        client = build_opener(ProxyHandler({}))
    hx = None if sim else HX()
    if args.mode == "raw":
        while True:
            print(hx.read(), flush=True)
    if args.mode == "calibrate":
        return calibrate(hx, args.grams)
    if args.mode == "tare" or args.tare:
        tare(hx)
        if args.mode == "tare":
            return
    elif not sim:
        for _ in range(20):
            hx.read()
    if not sim:
        cfg = json.loads(CAL.read_text())
    tolerance = float(os.getenv("STABLE_G","10"))
    window = deque()
    last = 0
    while True:
        if sim:
            time.sleep(0.1)
            value = args.grams
        else:
            value = (hx.read()-cfg["zero"])/cfg["factor"]
        now = time.monotonic()
        weight, stable = sample(window, value, now, tolerance)
        if args.mode == "watch" and not stable and now-window[0][0] < 0.7:
            continue
        if now-last < 0.24:
            continue
        last = now
        msg = dict(ts_ms=time.time_ns()//1000000, grams=weight, stable=stable, simulated=sim)
        if args.mode == "watch":
            shown = 0.0 if stable and abs(weight) <= 2 else weight
            print(f"{shown:8.2f} g   {'ổn định' if stable else 'đang dao động'}", flush=True)
        elif sim:
            print(msg, flush=True)
        if push:
            try:
                send(client, url, key, msg)
            except (OSError, http.client.HTTPException) as e:
                window.clear()
                print("Gửi lỗi, bỏ mẫu:", e, flush=True)
                time.sleep(0.5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
