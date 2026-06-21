from flask import Flask, Response, jsonify, request, render_template_string
import cv2
import time
import threading
import numpy as np
import os
import serial

# Import configuration and modules
from config import *
from camera import CameraStream
# Try importing inference
try:
    from inference import TFLitePlantClassifier
except ImportError:
    TFLitePlantClassifier = None

app = Flask(__name__)

# ==========================================
# GLOBAL STATE
# ==========================================
state = {
    'prediction': {'label': 'Initializing...', 'confidence': 0.0, 'probs': {}},
    'bot_status': 'IDLE',  # MOVING, STOPPED, SPRAYING
    'serial_connected': False
}
state_lock = threading.Lock()

# Load Labels
LABELS = ['Bacteria', 'Fungi', 'Healthy', 'Pests', 'Virus']
if os.path.exists(LABELS_PATH):
    try:
        with open(LABELS_PATH, 'r') as f:
            LABELS = [l.strip() for l in f.readlines() if l.strip()]
    except:
        pass

# ==========================================
# HARDWARE INITIALIZATION
# ==========================================
# 1. Camera
camera = CameraStream(src=0, resolution=CAMERA_RESOLUTION, fps=CAMERA_FPS).start()

# 2. Serial (UART)
ser = None
try:
    # On Pi 4, primary UART is commonly /dev/ttyS0 or /dev/serial0
    ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
    state['serial_connected'] = True
    print(f"🔌 Serial connected on {SERIAL_PORT} @ {BAUD_RATE}")
except Exception as e:
    print(f"⚠️ Serial connection failed: {e}")

def send_serial_command(cmd):
    """Send a command string to ESP32."""
    if ser and state['serial_connected']:
        try:
            full_cmd = cmd + "\n"
            ser.write(full_cmd.encode('utf-8'))
            print(f"📤 Sent Serial: {cmd}")
            return True
        except Exception as e:
            print(f"❌ Serial write error: {e}")
            return False
    else:
        print(f"🚫 Serial mocked: {cmd}")
        return False

# 3. Model
classifier = None
if TFLitePlantClassifier and os.path.exists(TFLITE_MODEL_PATH):
    try:
        print(f"🔄 Loading model from {TFLITE_MODEL_PATH}...")
        classifier = TFLitePlantClassifier(model_path=TFLITE_MODEL_PATH, labels=LABELS, input_size=MODEL_INPUT_SIZE)
        print("✅ Model loaded successfully")
    except Exception as e:
        print(f"❌ Failed to load model: {e}")
else:
    print(f"⚠️ Model not found.")

# ==========================================
# AUTONOMOUS CONTROL LOOP
# ==========================================
def bot_control_loop():
    """Main logic loop for the rover."""
    print("🤖 Bot Control Loop Initializing...")
    time.sleep(5) # Wait for camera/model warmup
    print("🚀 Bot Autonomous Mode ACTIVE")
    
    last_action_time = 0
    state['bot_status'] = "MOVING"
    send_serial_command("MOVE") # Initial start

    while True:
        # 1. Fetch current prediction from global state
        with state_lock:
            p = state['prediction'].copy()
        
        label = p['label']
        conf_pct = p['confidence']
        is_plant = conf_pct > (PREDICTION_THRESHOLD * 100) and label != "Initializing..."

        # 2. Logic Execution
        if is_plant:
            # PLANT DETECTED -> STOP
            print(f"\n🌱 [DETECTED] {label} detected. Stopping for high-confidence scan...")
            print("🛑 [SIGNAL] Master -> Slave: STOP")
            send_serial_command("STOP")
            state['bot_status'] = "ANALYZING (Voting...)"
            
            # 3. VOTING WINDOW (Accuracy Boost)
            votes = []
            start_analysis = time.time()
            print(f"🔍 [MASTER] Collecting {VOTING_WINDOW_SIZE} votes over {ANALYSIS_WAIT_SEC}s...")
            
            while time.time() - start_analysis < ANALYSIS_WAIT_SEC:
                with state_lock:
                    votes.append(state['prediction']['label'])
                time.sleep(ANALYSIS_WAIT_SEC / VOTING_WINDOW_SIZE)
            
            # Find the most frequent label (Majority Vote)
            final_label = max(set(votes), key=votes.count)
            print(f"📊 [VOTE RESULT] Majority: {final_label} (Total votes: {len(votes)})")

            # Final Decision
            if final_label in ['Bacteria', 'Fungi', 'Pests', 'Virus', 'Rust']:
                # INFECTED -> SPRAY
                print(f"🚨 [CONFIRMED] {final_label} identified. Starting Treatment...")
                print("🚿 [SIGNAL] Master -> Slave: SPRAY")
                send_serial_command("SPRAY")
                state['bot_status'] = f"SPRAYING ({final_label})"
                
                # Wait for spray completion (ESP handles the 2s spray + sweep)
                time.sleep(3.5) 
                
                print("✅ [FINISH] Treatment complete. Master resuming scan...")
                send_serial_command("MOVE")
                state['bot_status'] = "MOVING"
            else:
                # HEALTHY/NO PLANT -> RESUME
                print("✨ [VOTE FAILED] Results mixed or Healthy. False alarm filtered.")
                print("🚀 [SIGNAL] Master -> Slave: MOVE")
                send_serial_command("MOVE")
                state['bot_status'] = "MOVING"
        
        else:
            # NO PLANT -> ENSURE MOVING
            if state['bot_status'] != "MOVING":
                send_serial_command("MOVE")
                state['bot_status'] = "MOVING"
        
        time.sleep(0.2) # High frequency check loop

# Start Threads
if classifier:
    # Inference Thread
    def inference_thread():
        while True:
            if camera.frame is not None:
                lbl, probs = classifier.predict(camera.frame, threshold=None)
                with state_lock:
                     state['prediction'] = {
                        'label': lbl,
                        'confidence': round(probs.get(lbl, 0)*100, 1),
                        'probs': probs
                    }
            time.sleep(1.0/INFERENCE_FPS)
            
    t1 = threading.Thread(target=inference_thread, daemon=True)
    t1.start()
    
    # Bot Control Thread
    t2 = threading.Thread(target=bot_control_loop, daemon=True)
    t2.start()

# ==========================================
# ROUTES & UI
# ==========================================
@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/api/status')
def api_status():
    with state_lock:
        return jsonify(state)

def generate_frames():
    while True:
        frame = camera.read()
        if frame is None: continue
        
        with state_lock:
            p = state['prediction']
            s = state['bot_status']
            
        # Overlay
        color = (0, 255, 0) if 'Healthy' in p['label'] else (0, 0, 255)
        if p['confidence'] < 40: color = (0, 255, 255)
        
        cv2.putText(frame,f"{p['label']} {p['confidence']}%", (10,30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        cv2.putText(frame,f"STATUS: {s}", (10,450), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,255), 1)
        
        ret, buf = cv2.imencode('.jpg', frame)
        if ret: yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')
        time.sleep(0.04)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Plant Guard Autonomous</title>
    <meta http-equiv="refresh" content="60">
    <style>
        body { background: #111; color: white; font-family: sans-serif; text-align: center; }
        img { border: 2px solid #333; max-width: 100%; }
        .status { margin: 20px; font-size: 1.5em; color: #00ff88; }
    </style>
</head>
<body>
    <h1>🌿 PLANT GUARD AUTONOMOUS</h1>
    <img src="/video_feed">
    <div class="status" id="status">Connecting...</div>
    <script>
        setInterval(() => {
            fetch('/api/status').then(r=>r.json()).then(d => {
                document.getElementById('status').innerText = 
                    `BOT: ${d.bot_status} | PRED: ${d.prediction.label} (${d.prediction.confidence}%)`;
            });
        }, 500);
    </script>
</body>
</html>
"""

if __name__ == '__main__':
    app.run(host=APP_HOST, port=APP_PORT, debug=False, threaded=True)