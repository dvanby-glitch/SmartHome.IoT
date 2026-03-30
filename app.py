import time
import threading
from datetime import datetime
from flask import Flask, render_template, jsonify, request
import mysql.connector
from gpiozero import OutputDevice, Button
import board
import adafruit_dht
from RPLCD.i2c import CharLCD

# Khởi tạo Flask App
app = Flask(__name__)

# --- CẤU HÌNH PHẦN CỨNG ---
# Màn hình LCD I2C (Địa chỉ mặc định thường là 0x27)
lcd = CharLCD('PCF8574', 0x27)

# Cảm biến DHT11 ở GPIO 4
dht_device = adafruit_dht.DHT11(board.D4)

# Relay (Lưu ý: Đa số module relay là Active Low, nên đặt active_high=False)
relay1 = OutputDevice(17, active_high=False, initial_value=False)
relay2 = OutputDevice(27, active_high=False, initial_value=False)

# Nút bấm ở GPIO 22, 23 (dùng điện trở kéo lên, chống dội phím 0.2s)
btn1 = Button(22, pull_up=True, bounce_time=0.2)
btn2 = Button(23, pull_up=True, bounce_time=0.2)

# --- BIẾN TOÀN CỤC CHIA SẺ DỮ LIỆU ---
system_data = {
    "temperature": 0.0,
    "humidity": 0.0,
    "relay1": False,
    "relay2": False
}

# --- HÀM TƯƠNG TÁC DATABASE ---
def insert_db(temp, hum):
    try:
        conn = mysql.connector.connect(host='localhost', user='pi', password='123456', database='smarthome')
        cursor = conn.cursor()
        sql = "INSERT INTO sensor_history (temperature, humidity) VALUES (%s, %s)"
        cursor.execute(sql, (temp, hum))
        conn.commit()
        conn.close()
    except Exception as e:
        print("Lỗi DB:", e)

# --- HÀM XỬ LÝ PHẦN CỨNG (CHẠY NGẦM) ---
def toggle_relay1():
    relay1.toggle()
    system_data["relay1"] = relay1.value

def toggle_relay2():
    relay2.toggle()
    system_data["relay2"] = relay2.value

# Gán sự kiện khi bấm nút
btn1.when_pressed = toggle_relay1
btn2.when_pressed = toggle_relay2

def hardware_loop():
    last_db_save = time.time()
    while True:
        # 1. Đọc DHT11
        try:
            temp = dht_device.temperature
            hum = dht_device.humidity
            if temp is not None and hum is not None:
                system_data["temperature"] = temp
                system_data["humidity"] = hum
                
                # Lưu Database mỗi 60 giây để tránh đầy ổ cứng
                if time.time() - last_db_save > 60:
                    insert_db(temp, hum)
                    last_db_save = time.time()
        except RuntimeError as e:
            # Lỗi đọc DHT11 là bình thường, chỉ cần bỏ qua và thử lại
            pass

        # 2. Cập nhật LCD
        now = datetime.now().strftime("%H:%M")
        r1_status = "ON " if system_data["relay1"] else "OFF"
        r2_status = "ON " if system_data["relay2"] else "OFF"
        
        # Dòng 1: Giờ Nhiệt_độ Độ_ẩm
        line1 = f"{now} {system_data['temperature']:.1f}C {system_data['humidity']:.0f}%".ljust(16)
        # Dòng 2: Trạng thái Relay
        line2 = f"R1:{r1_status} R2:{r2_status}".ljust(16)
        
        lcd.cursor_pos = (0, 0)
        lcd.write_string(line1)
        lcd.cursor_pos = (1, 0)
        lcd.write_string(line2)

        time.sleep(2) # DHT11 chỉ đọc được tối đa 1 lần mỗi 2 giây

# --- ROUTER CỦA WEB SERVER ---
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/data')
def get_data():
    return jsonify({
        "time": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "temperature": system_data["temperature"],
        "humidity": system_data["humidity"],
        "relay1": system_data["relay1"],
        "relay2": system_data["relay2"]
    })

@app.route('/api/toggle/<int:relay_id>', methods=['POST'])
def api_toggle(relay_id):
    if relay_id == 1:
        toggle_relay1()
    elif relay_id == 2:
        toggle_relay2()
    return jsonify({"status": "success"})

if __name__ == '__main__':
    # Khởi động luồng phần cứng
    hw_thread = threading.Thread(target=hardware_loop, daemon=True)
    hw_thread.start()
    
    # Khởi động Web Server (Chạy ở Port 5000)
    app.run(host='0.0.0.0', port=5000, debug=False)