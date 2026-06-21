#include <ESP32Servo.h>

Servo myServo;
const int servoPin = 5;  // Connect Servo Signal wire here
int pos = 90;            // Initial position (center)

// Use Serial0 (USB) for debug, Serial1 for Pi communication if needed
// On ESP32-S3, standard Serial usually goes to USB. 
// We will use Serial1 for communication with Pi to keep USB free for debugging.
// RX = GPIO 44, TX = GPIO 43 (Check your specific board pinout!)
#define RXD2 18  // Change to your board's RX pin connected to Pi TX
#define TXD2 17  // Change to your board's TX pin connected to Pi RX

void setup() {
  // Debug Serial (USB)
  Serial.begin(115200);
  Serial.println("🌿 ESP32 Plant Guard Bot Ready");

  // Communication Serial (Connected to Raspberry Pi)
  Serial2.begin(9600, SERIAL_8N1, RXD2, TXD2);

  // Servo Setup
  myServo.attach(servoPin);
  myServo.write(pos);
}

void loop() {
  if (Serial2.available() > 0) {
    char cmd = Serial2.read();
    Serial.print("Received: ");
    Serial.println(cmd);

    if (cmd == 'L') {
      moveLeft();
    } else if (cmd == 'R') {
      moveRight();
    }
  }
}

void moveLeft() {
  if (pos < 180) {
    pos += 10;
    myServo.write(pos);
    Serial.println("⬅️ Moving Left");
  }
}

void moveRight() {
  if (pos > 0) {
    pos -= 10;
    myServo.write(pos);
    Serial.println("➡️ Moving Right");
  }
}
