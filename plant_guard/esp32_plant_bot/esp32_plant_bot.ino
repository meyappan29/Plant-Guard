#include <ESP32Servo.h>

#define RXD1 18
#define TXD1 17

// CAMERA STEPPER (A4988)
#define CAM_STEP 13
#define CAM_DIR  12

// NOZZLE STEPPER (A4988)
#define NOZ_STEP 11
#define NOZ_DIR  10

// SERVO (nozzle sweep)
#define SERVO_PIN 9

// PUMP + DRIVE
#define PUMP_PIN 5
#define MOTOR_EN 4   // updated from 6

// ---------------- Stepper settings ----------------
int camSteps = 0;
int camSweepLimit = 100;
bool camForward = true;
bool camScanning = true;

// Servo
Servo nozzleServo;

// Command state
String lastCmd = "";

void setup() {
  Serial.begin(115200);
  Serial1.begin(115200, SERIAL_8N1, RXD1, TXD1);

  pinMode(CAM_STEP, OUTPUT);
  pinMode(CAM_DIR, OUTPUT);

  pinMode(NOZ_STEP, OUTPUT);
  pinMode(NOZ_DIR, OUTPUT);

  pinMode(PUMP_PIN, OUTPUT);
  pinMode(MOTOR_EN, OUTPUT);

  digitalWrite(PUMP_PIN, LOW);
  digitalWrite(MOTOR_EN, HIGH); // move by default

  nozzleServo.attach(SERVO_PIN);
  nozzleServo.write(90); // center
}

void loop() {
  // 1) Receive command from Pi
  if (Serial1.available()) {
    String cmd = Serial1.readStringUntil('\n');
    cmd.trim();

    if (cmd.length() > 0 && cmd != lastCmd) {
      Serial.println("Pi Cmd: " + cmd);
      lastCmd = cmd;

      if (cmd == "MOVE") {
        digitalWrite(MOTOR_EN, HIGH);
        camScanning = true;
      }
      else if (cmd == "STOP") {
        digitalWrite(MOTOR_EN, LOW);
        camScanning = false;
      }
      else if (cmd == "SPRAY") {
        executeTreatment();
      }
      // OPTIONAL: aim nozzle from Pi
      else if (cmd == "LEFT") {
        stepNozzle(false, 30); // 30 steps left
      }
      else if (cmd == "RIGHT") {
        stepNozzle(true, 30);  // 30 steps right
      }
    }
  }

  // 2) Autonomous camera scan when moving
  if (camScanning) {
    performCameraSweepStep();
  }
}

// -------- Camera scanning stepper sweep ----------
void performCameraSweepStep() {
  digitalWrite(CAM_DIR, camForward ? HIGH : LOW);

  // one step
  digitalWrite(CAM_STEP, HIGH);
  delayMicroseconds(1500);
  digitalWrite(CAM_STEP, LOW);
  delayMicroseconds(1500);

  camSteps += (camForward ? 1 : -1);

  if (camSteps >= camSweepLimit || camSteps <= 0) {
    camForward = !camForward;
  }
}

// -------- Nozzle stepper movement ----------
void stepNozzle(bool dirRight, int steps) {
  digitalWrite(NOZ_DIR, dirRight ? HIGH : LOW);
  for (int i = 0; i < steps; i++) {
    digitalWrite(NOZ_STEP, HIGH);
    delayMicroseconds(1200);
    digitalWrite(NOZ_STEP, LOW);
    delayMicroseconds(1200);
  }
}

// -------- Treatment sequence ----------
void executeTreatment() {
  // Stop rover + stop camera scan
  camScanning = false;
  digitalWrite(MOTOR_EN, LOW);

  // Turn ON pump
  digitalWrite(PUMP_PIN, HIGH);

  // Servo sweep action while spraying
  for (int angle = 60; angle <= 120; angle += 5) {
    nozzleServo.write(angle);
    delay(80);
  }
  for (int angle = 120; angle >= 60; angle -= 5) {
    nozzleServo.write(angle);
    delay(80);
  }

  // Stop pump
  digitalWrite(PUMP_PIN, LOW);

  // Resume moving + scanning
  digitalWrite(MOTOR_EN, HIGH);
  camScanning = true;
}
