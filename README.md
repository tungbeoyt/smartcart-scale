# SmartCart Scale

Cân điện tử dùng bốn load cell 50 kg loại ba dây, một bộ chuyển đổi HX711 và Raspberry Pi 4. Python xử lý hiệu chuẩn, trừ bì và lọc số đo. Thư viện C tạo xung đọc HX711. Có thể dùng cân độc lập hoặc gửi số gram sang Pi trung tâm qua LAN.

## Đấu dây

Ngắt nguồn trước khi đấu dây. Dùng module HX711 hỗ trợ nguồn và mức logic 3,3 V. Không đưa tín hiệu 5 V vào GPIO.

| HX711 | Raspberry Pi 4 | Chân vật lý |
|---|---|---:|
| VCC | 3,3 V | 1 |
| GND | GND | 6 |
| DT / DOUT | GPIO17 (BCM) | 11 |
| SCK / PD_SCK | GPIO27 (BCM) | 13 |

Ghép bốn cảm biến thành một cầu Wheatstone. Mỗi cảm biến có hai đầu ngoài X, Y và một điểm giữa M. Dùng đồng hồ đo khi đã ngắt nguồn. Điện trở giữa X và Y thường xấp xỉ hai lần điện trở từ M đến mỗi đầu. Xác nhận thứ tự X và Y theo đúng loại cảm biến.

```text
A (M → E+) ─── X nối X ─── B (M → A+)
    │                          │
 Y nối Y                    Y nối Y
    │                          │
D (M → A−) ─── X nối X ─── C (M → E−)
```

Bốn mối nối riêng biệt. Lắp sao cho phần giữa mỗi cảm biến có khoảng trống để uốn. Kiểm tra từng góc với cùng một vật. Nếu chỉ một góc thay đổi ngược chiều, kiểm tra gá và dây của góc đó. Tham khảo [hướng dẫn HX711 của SparkFun](https://learn.sparkfun.com/tutorials/load-cell-amplifier-hx711-breakout-hookup-guide/all).

## Cài trên Pi cân

Bản thử nghiệm dùng Raspberry Pi 4, Raspberry Pi OS 64-bit, Python 3.13 và GPIO character device v1 trên `/dev/gpiochip0`. Cần quyền sử dụng GPIO. Không cần bật SPI.

```bash
sudo apt update
sudo apt install -y git python3 build-essential linux-libc-dev
git clone https://github.com/tungbeoyt/smartcart-scale.git
cd smartcart-scale
cc -O2 -Wall -fPIC -shared hx_pulse.c -o hx_pulse.so
python3 scale_fast.py check
```

Lệnh `check` thử đọc 30 mẫu. Để xem số ADC liên tục, chạy `python3 scale_fast.py raw`. Nhấn Ctrl+C để dừng. Chỉ chạy một chương trình đọc cân tại một thời điểm.

## Hiệu chuẩn và trừ bì

1. Đặt giá đỡ và giỏ rỗng lên cân. Giữ nguyên trong suốt quá trình.
2. Chạy lệnh sau nếu vật chuẩn nặng đúng 1.000 g. Thay 1000 bằng khối lượng đã biết tính theo gram.
3. Nhấn Enter khi cân rỗng. Đợi chương trình yêu cầu rồi đặt thêm vật chuẩn và nhấn Enter lần nữa.

```bash
python3 scale_fast.py calibrate --grams 1000
```

Tệp `calibration_gpio.json` lưu hệ số có dấu và mốc 0 của từng cân. Lấy vật chuẩn ra, giữ nguyên giá đỡ rồi chạy

```bash
python3 scale_fast.py watch --tare
```

Nhấn Enter để trừ bì và tiếp tục xem số đo. Dùng `tare` để chỉ lưu mốc 0 hoặc `watch` để dùng mốc đã lưu. Khi ổn định, màn hình hiển thị 0 nếu trị tuyệt đối không quá 2 g. Dữ liệu gửi qua LAN vẫn giữ giá trị đã lọc.

Nếu cân hiển thị âm khi thêm hàng, hiệu chuẩn lại bằng vật chuẩn. Dùng một vật khác để kiểm tra sai số và thử cả bốn góc. Kết quả có thể trôi khi xe chuyển động, sàn chạm khung hoặc cảm biến chưa ổn định nhiệt. Bản thử nghiệm chưa xác định độ chính xác tối thiểu.

## Gửi số đo sang Pi trung tâm (tùy chọn)

Hai máy cần đồng bộ giờ. Tạo khóa ngẫu nhiên một lần bằng `python3 -c "import secrets; print(secrets.token_hex(32))"`. Nhập cùng khóa ở hai máy qua lệnh read bên dưới. Giữ khóa riêng. HMAC xác thực nội dung, HTTP không mã hóa. Chỉ dùng trên LAN tin cậy và giới hạn TCP 8011 cho Pi cân.

Trên Pi trung tâm, trong thư mục đã clone

```bash
read -rs -p "Khóa chung: " SCALE_KEY && export SCALE_KEY
python3 receiver.py
```

Trên Pi cân, thay PI_HOST bằng IP hoặc hostname của Pi trung tâm

```bash
read -rs -p "Khóa chung: " SCALE_KEY && export SCALE_KEY
export SCALE_URL=http://PI_HOST:8011/weight
python3 scale_fast.py run
```

Trên Pi trung tâm, mở terminal khác và chạy `curl http://127.0.0.1:8011/weight`. API trả về `ts_ms`, `grams`, `stable` và `simulated`. Nếu mẫu quá 2 giây hoặc chưa có dữ liệu, API trả HTTP 503. Hàm `edge_client.read_stable()` trả về cặp thời gian và khối lượng khi mẫu thật đã ổn định, hoặc `None` khi chưa dùng được.

## Kiểm thử phần mềm

Chạy `python3 -m unittest -v` không cần GPIO. Nếu có lỗi `Device or resource busy` trên Pi, kiểm tra `gpioinfo` để biết ứng dụng nào đang giữ GPIO17 hoặc GPIO27 trước khi xử lý.
