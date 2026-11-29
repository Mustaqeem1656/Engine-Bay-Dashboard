/*
  ============================================================
  ENGINE BAY GUARDIAN  -  Phase 2 firmware
  ------------------------------------------------------------
  Watches a parked car's engine bay and decides, before every
  start, whether cranking the engine is SAFE, needs a WARNING,
  or must be BLOCKED.

  Modules
    Phase 1 (start-blockers)
      1. Waterlogging   - ultrasonic water depth + float switch at air intake
      2. Rodent/wiring  - PIR motion in the bay + continuity loops on the harness
      3. CNG/fuel leak  - gas sensor (potentiometer in Wokwi)
    Phase 2
      4. Fire risk      - bay temperature, rate of rise, smoke, short-circuit current
      5. Battery health - resting voltage, charge %, time-to-flat, parasitic drain
      6. Cross-checks   - combines modules, e.g. rodent activity + current spike
                          = likely chewed wire shorting

  Target board: ESP32 DevKit-C (runs in the Wokwi simulator)
  Every status line and event is printed to Serial as JSON, so
  Phase 3 can forward the same messages to the backend unchanged.

  Phase 3 (network): the same JSON is also published over Wi-Fi to an
  MQTT broker. All network work runs in its own task on the ESP32's
  other CPU core, so the network can never delay or change a
  SAFE / WARN / BLOCK decision. See the NETWORK sections.
  ============================================================
*/

#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <math.h>
#include <WiFi.h>          // Phase 3
#include <PubSubClient.h>  // Phase 3: MQTT client

// ===================== PIN MAP =====================
const int PIN_US_TRIG      = 5;   // ultrasonic trigger
const int PIN_US_ECHO      = 18;  // ultrasonic echo (real HC-SR04 needs a 5V->3.3V divider)
const int PIN_INTAKE_FLOAT = 19;  // float switch at air intake: LOW = water reached intake
const int PIN_LOOP_CRIT    = 25;  // critical harness loop (ignition/fuel line): LOW = intact
const int PIN_LOOP_AUX     = 26;  // auxiliary harness loop (lights etc.): LOW = intact
const int PIN_PIR          = 27;  // PIR motion sensor: HIGH = motion
const int PIN_GAS          = 34;  // gas sensor analog output
const int PIN_TEMP         = 35;  // engine bay temperature (analog)          [Phase 2]
const int PIN_SMOKE        = 36;  // smoke sensor (analog, pin "VP")          [Phase 2]
const int PIN_BATT         = 39;  // battery voltage divider (analog, "VN")   [Phase 2]
const int PIN_CURRENT      = 32;  // current sensor on the 12V feed (analog)  [Phase 2]
const int PIN_START_BTN    = 4;   // driver's START button: LOW = pressed
const int PIN_SERVICE_BTN  = 16;  // mechanic SERVICE button: LOW = pressed
const int PIN_BUZZER       = 17;
const int PIN_RELAY        = 23;  // starter interlock relay: HIGH = starter circuit closed
const int PIN_LED_GREEN    = 13;
const int PIN_LED_YELLOW   = 14;
const int PIN_LED_RED      = 33;
// All analog inputs are on ADC1 (GPIO 32-39): ADC2 stops working when Wi-Fi is on (Phase 3).

// ===================== THRESHOLDS =====================
// --- Water: ultrasonic mounted under the front bumper, pointing down ---
const float MOUNT_HEIGHT_CM  = 50.0;  // sensor height above dry ground
const float WATER_WARN_CM    = 15.0;  // water touching the underbody of a low hatchback
const float WATER_BLOCK_CM   = 30.0;  // approaching air-intake height (with safety margin)
const float WATER_RISE_WARN  = 5.0;   // cm per minute = "flash flood" warning

// --- Gas: methane (CNG). Lower explosive limit (LEL) = 5% = 50,000 ppm ---
const float GAS_MAX_PPM      = 10000;
const float GAS_WARN_PPM     = 1000;  // 2% of LEL
const float GAS_BLOCK_PPM    = 5000;  // 10% of LEL, a typical gas-alarm trip point
const unsigned long GAS_WARMUP_MS     = 10000;  // MQ sensors need warm-up (shortened for demo)
const unsigned long GAS_CLEAR_HOLD_MS = 30000;  // gas must stay low this long before unblocking

// --- Rodents ---
const unsigned long RODENT_WINDOW_MS = 120000;  // demo time-scale: last 2 minutes
const int RODENT_WARN_EVENTS         = 3;
const unsigned long ANIMAL_RECENT_MS = 30000;

// --- Fire (Phase 2) ---
const float TEMP_MIN_C       = 20;    // simulated sensor range: knob at 0 = 20 C
const float TEMP_MAX_C       = 150;   //                          knob at max = 150 C
const float TEMP_WARN_C      = 90;    // hotter than normal heat-soak after parking
const float TEMP_ALERT_C     = 120;   // fire risk
const float TEMP_ROR_ALERT   = 8.0;   // C per minute: rate-of-rise, like a heat detector
const float TEMP_ROR_MIN_C   = 60;    // rate-of-rise only counts above this temperature
const float SMOKE_WARN_PCT   = 15;
const float SMOKE_ALERT_PCT  = 35;

// --- Electrical (Phase 2) ---
const float CURRENT_MAX_MA   = 5000;  // simulated sensor full scale
const float DRAIN_WARN_MA    = 100;   // parked cars normally draw only tens of mA
const float SHORT_MA         = 2000;  // a 2 A draw while parked = short circuit
const unsigned long DRAIN_HOLD_MS = 30000;  // drain must last this long (demo time-scale)

// --- Battery (Phase 2) ---
const float BATT_FULL_V      = 12.7;  // knob at 0 = fully charged battery
const float BATT_SPAN_V      = 2.0;   // knob at max = 10.7 V
const float BATT_LOW_V       = 12.4;  // ~70% charge
const float BATT_NOSTART_V   = 12.0;  // ~20% charge: may not crank
const float BATT_PREDICT_MAX_MIN = 120;  // warn if predicted flat within this (demo minutes)

// --- Start logic ---
const unsigned long CRANK_MS          = 1500;
const unsigned long CONFIRM_WINDOW_MS = 5000;

// --- Loop timing ---
const unsigned long SENSOR_PERIOD_MS  = 200;
const unsigned long REPORT_PERIOD_MS  = 1000;
const unsigned long DISPLAY_PERIOD_MS = 250;
const unsigned long TREND_PERIOD_MS   = 5000;  // trend sample spacing (rate over ~30 s)

// ===================== NETWORK SETTINGS (Phase 3) =====================
const char* WIFI_SSID   = "Wokwi-GUEST";        // Wokwi's simulated internet access (no password)
const char* WIFI_PASS   = "";
const char* MQTT_HOST   = "broker.hivemq.com";  // public broker: anyone who knows the topic can read it
const int   MQTT_PORT   = 1883;                 // plain TCP, no encryption
const char* DEVICE_ID   = "ebg-76ce574a";       // chosen once at random, so the topics are hard to guess
const unsigned long WIFI_RETRY_MS = 10000;      // reconnect attempts never more often than every 5 s
const unsigned long MQTT_RETRY_MS = 5000;
const int EVENT_BUF_SIZE  = 50;    // offline buffer: keeps the last 50 events while disconnected
const int EVENT_JSON_MAX  = 320;   // longest event line we buffer (typical: ~150 chars)
const int STATUS_JSON_MAX = 1280;  // longest status line (typical: ~950 chars)

// ===================== TYPES =====================
// (All types live up here, before any function: the Arduino build adds function
//  prototypes at the top of the file, and they need these types to exist.)
enum Sev : uint8_t { SAFE = 0, WARN = 1, BLOCK = 2 };
const char* SEV_NAME[] = { "SAFE", "WARN", "BLOCK" };

struct Result {
  Sev sev;
  String reason;
};

struct Btn {
  int pin;
  bool stable;
  bool lastRead;
  unsigned long lastChange;
};

enum Edge : uint8_t { EDGE_NONE = 0, EDGE_PRESS = 1, EDGE_RELEASE = 2 };

// Keeps the last 7 samples (5 s apart) of a value and computes its rate per minute
struct Trend {
  float v[7];
  unsigned long t[7];
  int idx;
  int count;
  unsigned long lastPush;
  float ratePerMin;
};

// One event waiting to be published over MQTT (Phase 3 offline buffer)
struct BufferedEvent {
  uint32_t seq;               // message counter, assigned when the event happened
  char json[EVENT_JSON_MAX];  // the exact line printed to Serial
};

// ===================== GLOBAL STATE =====================
Adafruit_SSD1306 display(128, 64, &Wire, -1);
bool displayOk = false;

// Water
float distBuf[5];
int distIdx = 0, distCount = 0, usFaultCount = 0;
float waterDepthCm = 0;
bool waterSensorFault = false;
bool intakeWet = false;
Trend waterTrend = {};

// Rodent / harness
bool critLoopBroken = false, auxLoopBroken = false;
bool pirPrev = false;
unsigned long motionTimes[20];
int motionIdx = 0, motionStored = 0, motionEventsWindow = 0;
unsigned long lastMotionMs = 0;
bool anyMotion = false;

// Gas
float gasPpm = 0;

// Fire (Phase 2)
float tempC = 20, smokePct = 0;
Trend tempTrend = {};

// Electrical + battery (Phase 2)
float currentMa = 0;
bool drainActive = false, shortActive = false;
unsigned long drainSince = 0;
float battV = 12.7, battSoc = 100, minutesToFlat = -1;
Trend battTrend = {};

// Latches (stay active until a mechanic resets them)
bool waterLatched = false;
bool critLatched  = false;
bool fireLatched  = false;
bool gasBlockActive = false;
unsigned long gasClearSince = 0;

// Decision
Result rWater = { SAFE, "" }, rRodent = { SAFE, "" }, rGas = { SAFE, "" };
Result rFire = { SAFE, "" }, rBatt = { SAFE, "" }, rCorr = { SAFE, "" };
bool corrNoOverride = false;     // correlation block involves fire or gas: no override
String prevCorrReason = "";
Sev overall = SAFE, prevOverall = SAFE;
String topReason = "All clear";
String prevReason = "";
bool firstEval = true;

// Start / crank
bool cranking = false;
unsigned long crankStart = 0;
bool pendingConfirm = false;
unsigned long confirmStart = 0;
String banner = "";
unsigned long bannerUntil = 0;
bool serviceUsedForOverride = false;

Btn startBtn   = { PIN_START_BTN,   HIGH, HIGH, 0 };
Btn serviceBtn = { PIN_SERVICE_BTN, HIGH, HIGH, 0 };

// Buzzer (non-blocking beep pattern)
int beepsLeft = 0;
bool beepOn = false;
unsigned long beepT = 0;
unsigned int beepOnMs = 0, beepOffMs = 0, beepFreq = 0;
unsigned long lastAlarm = 0;

unsigned long lastSensor = 0, lastReport = 0, lastDraw = 0;

// Network (Phase 3)
// The safety loop runs on core 1 and the network task on core 0. They share only
// the buffers below, protected by netLock, which is held for a quick memory copy and
// never while waiting for the network.
WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);
portMUX_TYPE netLock = portMUX_INITIALIZER_UNLOCKED;
BufferedEvent eventBuf[EVENT_BUF_SIZE];  // ring buffer: oldest event at eventHead
int eventHead = 0, eventCount = 0;
char statusJson[STATUS_JSON_MAX];        // latest status line, waiting to be published
bool statusPending = false;
uint32_t nextSeq = 1;                    // +1 for every message (detects lost/duplicate messages)
uint32_t bootId = 0;                     // random per boot (millis() restarts at 0 on reboot)
char topicStatus[48], topicEvent[48], topicOnline[48];
unsigned long lastWifiTry = 0, lastMqttTry = 0;

// ===================== NETWORK (Phase 3) =====================
// --- Called from the safety loop: only copy text into RAM, never touch the network ---
void netQueueEvent(const String& json) {
  if (json.length() >= (unsigned)EVENT_JSON_MAX) return;  // too long to buffer (Serial still has it)
  portENTER_CRITICAL(&netLock);
  if (eventCount == EVENT_BUF_SIZE) {  // buffer full: drop the oldest event
    eventHead = (eventHead + 1) % EVENT_BUF_SIZE;
    eventCount--;
  }
  BufferedEvent& e = eventBuf[(eventHead + eventCount) % EVENT_BUF_SIZE];
  e.seq = nextSeq++;
  memcpy(e.json, json.c_str(), json.length() + 1);
  eventCount++;
  portEXIT_CRITICAL(&netLock);
}

void netQueueStatus(const String& json) {
  if (json.length() >= (unsigned)STATUS_JSON_MAX) return;
  portENTER_CRITICAL(&netLock);
  memcpy(statusJson, json.c_str(), json.length() + 1);  // only the newest status is kept
  statusPending = true;
  portEXIT_CRITICAL(&netLock);
}

// --- Everything below runs only in the network task (core 0) ---
// Adds device_id, boot_id and seq just before the closing } of a JSON line
String withMeta(const char* json, uint32_t seq) {
  String s(json);
  s.remove(s.length() - 1);
  s += ",\"device_id\":\"";
  s += DEVICE_ID;
  s += "\",\"boot_id\":";
  s += String((unsigned long)bootId);
  s += ",\"seq\":";
  s += String((unsigned long)seq);
  s += "}";
  return s;
}

// Publishes the oldest buffered event. It's removed from the buffer only once it has been sent.
bool netSendOldestEvent() {
  static char buf[EVENT_JSON_MAX];
  uint32_t seq = 0;
  portENTER_CRITICAL(&netLock);
  bool have = eventCount > 0;
  if (have) {
    seq = eventBuf[eventHead].seq;
    memcpy(buf, eventBuf[eventHead].json, EVENT_JSON_MAX);
  }
  portEXIT_CRITICAL(&netLock);
  if (!have) return false;
  if (!mqtt.publish(topicEvent, withMeta(buf, seq).c_str())) return false;  // keep it for later
  portENTER_CRITICAL(&netLock);
  if (eventCount > 0 && eventBuf[eventHead].seq == seq) {  // still there (not dropped meanwhile)
    eventHead = (eventHead + 1) % EVENT_BUF_SIZE;
    eventCount--;
  }
  portEXIT_CRITICAL(&netLock);
  return true;
}

void netSendStatus() {
  static char buf[STATUS_JSON_MAX];
  portENTER_CRITICAL(&netLock);
  bool have = statusPending;
  uint32_t seq = 0;
  if (have) {
    memcpy(buf, statusJson, STATUS_JSON_MAX);
    statusPending = false;
    seq = nextSeq++;
  }
  portEXIT_CRITICAL(&netLock);
  if (have) mqtt.publish(topicStatus, withMeta(buf, seq).c_str());
}

// One pass of the network state machine. Never waits in a loop for a connection.
void netStep() {
  unsigned long now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastWifiTry >= WIFI_RETRY_MS) {
      lastWifiTry = now;
      WiFi.reconnect();
    }
    return;  // events stay in the buffer until we are back online
  }
  if (bootId == 0) {
    // esp_random() is the hardware random generator. Mixing in micros() at the moment
    // Wi-Fi came up adds real network-timing jitter, in case a simulator's RNG repeats.
    bootId = esp_random() ^ micros();
    if (bootId == 0) bootId = 1;
  }
  if (!mqtt.connected()) {
    if (lastMqttTry != 0 && now - lastMqttTry < MQTT_RETRY_MS) return;
    lastMqttTry = now;
    // Last will: if this device vanishes, the broker itself publishes online=false (retained)
    if (!mqtt.connect(DEVICE_ID, topicOnline, 1, true, "false")) return;
    mqtt.publish(topicOnline, "true", true);
  }
  mqtt.loop();
  for (int i = 0; i < 10 && netSendOldestEvent(); i++) {}  // flush the backlog, oldest first
  netSendStatus();
}

void netTask(void* arg) {
  for (;;) {
    netStep();
    vTaskDelay(pdMS_TO_TICKS(10));  // let other tasks (incl. the Wi-Fi stack) run
  }
}

void netSetup() {
  snprintf(topicStatus, sizeof(topicStatus), "ebg/%s/status", DEVICE_ID);
  snprintf(topicEvent,  sizeof(topicEvent),  "ebg/%s/event",  DEVICE_ID);
  snprintf(topicOnline, sizeof(topicOnline), "ebg/%s/online", DEVICE_ID);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(1536);  // status messages are ~1 KB; PubSubClient's default is 256 bytes
  mqtt.setSocketTimeout(2);  // a slow broker only stalls the network task, never the safety loop
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS, 6);  // returns immediately; channel 6 connects faster in Wokwi
  lastWifiTry = millis();
  xTaskCreatePinnedToCore(netTask, "net", 8192, NULL, 1, NULL, 0);  // core 0; loop() runs on core 1
}

// ===================== LOGGING (JSON over Serial) =====================
const char* jbool(bool b) { return b ? "true" : "false"; }

void logEvent(const char* type, const String& detail) {
  String s = String("{\"type\":\"event\",\"t_ms\":") + millis() +
             ",\"event\":\"" + type + "\"" +
             ",\"state\":\"" + SEV_NAME[overall] + "\"" +
             ",\"detail\":\"" + detail + "\"}";
  Serial.println(s);
  netQueueEvent(s);  // Phase 3: also send it over MQTT (buffered if offline)
}

void reportStatus() {
  String s = String("{\"type\":\"status\",\"t_ms\":") + millis() +
             ",\"state\":\"" + SEV_NAME[overall] + "\"" +
             ",\"water_depth_cm\":" + String(waterDepthCm, 1) +
             ",\"water_rise_cm_min\":" + String(waterTrend.ratePerMin, 1) +
             ",\"intake_wet\":" + jbool(intakeWet) +
             ",\"water_sensor_fault\":" + jbool(waterSensorFault) +
             ",\"gas_ppm\":" + String((int)gasPpm) +
             ",\"motion_events_window\":" + String(motionEventsWindow) +
             ",\"harness_critical\":\"" + (critLoopBroken ? "CUT" : "OK") + "\"" +
             ",\"harness_aux\":\"" + (auxLoopBroken ? "CUT" : "OK") + "\"" +
             ",\"temp_c\":" + String(tempC, 1) +
             ",\"temp_rise_c_min\":" + String(tempTrend.ratePerMin, 1) +
             ",\"smoke_pct\":" + String((int)smokePct) +
             ",\"current_ma\":" + String((int)currentMa) +
             ",\"drain_active\":" + jbool(drainActive) +
             ",\"short_active\":" + jbool(shortActive) +
             ",\"battery_v\":" + String(battV, 2) +
             ",\"battery_soc_pct\":" + String((int)battSoc) +
             ",\"battery_rate_v_min\":" + String(battTrend.ratePerMin, 3) +
             ",\"minutes_to_flat\":" + String((int)minutesToFlat) +
             ",\"latched\":{\"water\":" + jbool(waterLatched) +
             ",\"harness\":" + jbool(critLatched) +
             ",\"gas\":" + jbool(gasBlockActive) +
             ",\"fire\":" + jbool(fireLatched) + "}" +
             ",\"modules\":{\"water\":\"" + SEV_NAME[rWater.sev] + "\"" +
             ",\"rodent\":\"" + SEV_NAME[rRodent.sev] + "\"" +
             ",\"gas\":\"" + SEV_NAME[rGas.sev] + "\"" +
             ",\"fire\":\"" + SEV_NAME[rFire.sev] + "\"" +
             ",\"battery\":\"" + SEV_NAME[rBatt.sev] + "\"" +
             ",\"crosscheck\":\"" + SEV_NAME[rCorr.sev] + "\"}" +
             ",\"diagnosis\":\"" + rCorr.reason + "\"" +
             ",\"reason\":\"" + topReason + "\"}";
  Serial.println(s);
  netQueueStatus(s);  // Phase 3: also send it over MQTT
}

// ===================== BUZZER =====================
void startBeep(int count, unsigned int onMs, unsigned int offMs, unsigned int freq) {
  noTone(PIN_BUZZER);
  beepsLeft = count;
  beepOnMs = onMs;
  beepOffMs = offMs;
  beepFreq = freq;
  beepOn = false;
  beepT = 0;  // start the first beep immediately
}

void updateBeep() {
  unsigned long now = millis();
  if (beepOn) {
    if (now - beepT >= beepOnMs) {
      noTone(PIN_BUZZER);
      beepOn = false;
      beepT = now;
      beepsLeft--;
    }
  } else if (beepsLeft > 0 && (beepT == 0 || now - beepT >= beepOffMs)) {
    tone(PIN_BUZZER, beepFreq);
    beepOn = true;
    beepT = now;
  }
}

void setBanner(const String& text, unsigned long ms) {
  banner = text;
  bannerUntil = millis() + ms;
}

// ===================== BUTTONS (debounced) =====================
// Returns EDGE_PRESS when the button goes down, EDGE_RELEASE when it comes back up.
Edge readEdge(Btn& b) {
  bool r = digitalRead(b.pin);
  unsigned long now = millis();
  if (r != b.lastRead) {
    b.lastRead = r;
    b.lastChange = now;
  }
  if (now - b.lastChange > 30 && r != b.stable) {
    b.stable = r;
    return (r == LOW) ? EDGE_PRESS : EDGE_RELEASE;  // buttons pull to GND when pressed
  }
  return EDGE_NONE;
}

// ===================== SENSOR HELPERS =====================
float readDistanceCm() {
  digitalWrite(PIN_US_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_US_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_US_TRIG, LOW);
  unsigned long us = pulseIn(PIN_US_ECHO, HIGH, 30000UL);  // 30 ms timeout (~5 m)
  if (us == 0) return -1;
  return us / 58.0;
}

// Median of the last few readings: ignores single splashes or echoes
float medianOf(const float* a, int n) {
  float t[5];
  for (int i = 0; i < n; i++) t[i] = a[i];
  for (int i = 1; i < n; i++) {
    float k = t[i];
    int j = i - 1;
    while (j >= 0 && t[j] > k) { t[j + 1] = t[j]; j--; }
    t[j + 1] = k;
  }
  return t[n / 2];
}

// Average of 8 ADC samples, returned as a fraction 0.0 - 1.0
float readFrac(int pin) {
  long sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(pin);
  return (sum / 8.0) / 4095.0;
}

// Adds a sample every TREND_PERIOD_MS and updates the rate of change per minute
void pushTrend(Trend& tr, float value, unsigned long now) {
  if (tr.count > 0 && now - tr.lastPush < TREND_PERIOD_MS) return;
  tr.v[tr.idx] = value;
  tr.t[tr.idx] = now;
  tr.idx = (tr.idx + 1) % 7;
  if (tr.count < 7) tr.count++;
  tr.lastPush = now;
  if (tr.count >= 2) {
    int newest = (tr.idx + 6) % 7;
    int oldest = (tr.count < 7) ? 0 : tr.idx;
    float dtMin = (tr.t[newest] - tr.t[oldest]) / 60000.0;
    tr.ratePerMin = dtMin > 0 ? (tr.v[newest] - tr.v[oldest]) / dtMin : 0;
  }
}

// True if the trend has >= 4 samples and never rose between samples (a steady decline).
// Stops a recharge or a sudden jump from producing a nonsense prediction.
bool trendSteadilyFalling(const Trend& tr, float current) {
  if (tr.count < 4) return false;
  if (current > tr.v[(tr.idx + 6) % 7] + 0.005) return false;  // rose since the last sample
  int start = (tr.count < 7) ? 0 : tr.idx;
  for (int k = 0; k < tr.count - 1; k++) {
    int a = (start + k) % 7, b = (start + k + 1) % 7;
    if (tr.v[b] > tr.v[a] + 0.005) return false;
  }
  return true;
}

// Resting 12V lead-acid voltage -> approximate state of charge (standard table)
float socFromVoltage(float v) {
  const float V[] = { 11.89, 12.06, 12.24, 12.45, 12.65 };
  const float P[] = { 0, 25, 50, 75, 100 };
  if (v <= V[0]) return 0;
  if (v >= V[4]) return 100;
  for (int i = 0; i < 4; i++) {
    if (v <= V[i + 1]) return P[i] + (v - V[i]) / (V[i + 1] - V[i]) * (P[i + 1] - P[i]);
  }
  return 100;
}

// ===================== READ ALL SENSORS =====================
void readSensors() {
  unsigned long now = millis();

  // --- Water depth (ultrasonic) ---
  float d = readDistanceCm();
  if (d < 0 || d > 450) {
    usFaultCount++;
  } else {
    usFaultCount = 0;
    distBuf[distIdx] = d;
    distIdx = (distIdx + 1) % 5;
    if (distCount < 5) distCount++;
  }
  waterSensorFault = (usFaultCount >= 5);
  if (distCount > 0) {
    float depth = MOUNT_HEIGHT_CM - medianOf(distBuf, distCount);
    waterDepthCm = depth > 0 ? depth : 0;
  }
  pushTrend(waterTrend, waterDepthCm, now);
  intakeWet = (digitalRead(PIN_INTAKE_FLOAT) == LOW);

  // --- Harness continuity loops (pulled up; intact loop holds pin at GND) ---
  critLoopBroken = (digitalRead(PIN_LOOP_CRIT) == HIGH);
  auxLoopBroken  = (digitalRead(PIN_LOOP_AUX) == HIGH);

  // --- PIR motion: count rising edges ---
  bool pir = (digitalRead(PIN_PIR) == HIGH);
  if (pir && !pirPrev) {
    motionTimes[motionIdx] = now;
    motionIdx = (motionIdx + 1) % 20;
    if (motionStored < 20) motionStored++;
    lastMotionMs = now;
    anyMotion = true;
    logEvent("MOTION", "Movement detected in engine bay");
  }
  pirPrev = pir;
  motionEventsWindow = 0;
  for (int i = 0; i < motionStored; i++) {
    if (now - motionTimes[i] <= RODENT_WINDOW_MS) motionEventsWindow++;
  }

  // --- Gas ---
  gasPpm = readFrac(PIN_GAS) * GAS_MAX_PPM;

  // --- Fire inputs (Phase 2) ---
  tempC = TEMP_MIN_C + (TEMP_MAX_C - TEMP_MIN_C) * readFrac(PIN_TEMP);
  pushTrend(tempTrend, tempC, now);
  smokePct = 100.0 * readFrac(PIN_SMOKE);

  // --- Battery (Phase 2): knob turned up = battery discharging ---
  battV = BATT_FULL_V - BATT_SPAN_V * readFrac(PIN_BATT);
  battSoc = socFromVoltage(battV);
  pushTrend(battTrend, battV, now);
  if (battTrend.ratePerMin < -0.02 && battV > BATT_NOSTART_V && trendSteadilyFalling(battTrend, battV)) {
    minutesToFlat = (battV - BATT_NOSTART_V) / (-battTrend.ratePerMin);
  } else {
    minutesToFlat = -1;
  }

  // --- Current on the 12V feed (Phase 2) ---
  // Square-law knob mapping so small parked currents (tens of mA) are easy to set
  float f = readFrac(PIN_CURRENT);
  currentMa = CURRENT_MAX_MA * f * f;
  if (!cranking) {  // the starter's own draw while cranking is expected, so ignore it
    shortActive = (currentMa >= SHORT_MA);
    if (currentMa >= DRAIN_WARN_MA) {
      if (drainSince == 0) drainSince = now;
      drainActive = (now - drainSince >= DRAIN_HOLD_MS);
    } else {
      drainSince = 0;
      drainActive = false;
    }
  }
}

// ===================== MODULES =====================
Result evalWater() {
  // Float switch is independent of the ultrasonic, so it still works if the ultrasonic fails
  if (intakeWet || (!waterSensorFault && waterDepthCm >= WATER_BLOCK_CM)) waterLatched = true;
  // A latched flood block is checked first: a sensor fault must never downgrade it
  if (waterLatched) {
    if (intakeWet) return { BLOCK, "Water at air intake" };
    if (!waterSensorFault && waterDepthCm >= WATER_BLOCK_CM) return { BLOCK, "Water near intake level" };
    return { BLOCK, "Flood exposure: inspect intake" };  // water receded, intake may be wet
  }
  if (waterSensorFault) return { WARN, "Water sensor fault: check bay" };
  if (waterDepthCm >= WATER_WARN_CM) return { WARN, "Water at underbody" };
  if (waterTrend.ratePerMin >= WATER_RISE_WARN && waterDepthCm > 2) return { WARN, "Water rising fast" };
  return { SAFE, "" };
}

Result evalRodent() {
  unsigned long now = millis();
  if (critLoopBroken) critLatched = true;
  if (critLatched) {
    if (critLoopBroken) return { BLOCK, "Critical wiring cut" };
    return { BLOCK, "Wiring was cut: service" };
  }
  if (auxLoopBroken) return { WARN, "Aux wiring damaged" };
  if (anyMotion && now - lastMotionMs <= ANIMAL_RECENT_MS) return { WARN, "Animal may be in bay" };
  if (motionEventsWindow >= RODENT_WARN_EVENTS) return { WARN, "Rodent activity in bay" };
  return { SAFE, "" };
}

Result evalGas() {
  unsigned long now = millis();
  if (now < GAS_WARMUP_MS) return { WARN, "Gas sensor warming up" };

  if (gasPpm >= GAS_BLOCK_PPM) {
    gasBlockActive = true;
    gasClearSince = 0;
  } else if (gasBlockActive) {
    // Unblock only after gas has stayed below the WARN level for a while (hysteresis)
    if (gasPpm < GAS_WARN_PPM) {
      if (gasClearSince == 0) gasClearSince = now;
      if (now - gasClearSince >= GAS_CLEAR_HOLD_MS) {
        gasBlockActive = false;
        logEvent("GAS_CLEARED", "Gas below warn level for hold time");
      }
    } else {
      gasClearSince = 0;
    }
  }
  if (gasBlockActive) {
    if (gasPpm >= GAS_BLOCK_PPM) return { BLOCK, "Fuel gas leak detected" };
    return { BLOCK, "Gas clearing: wait" };
  }
  if (gasPpm >= GAS_WARN_PPM) return { WARN, "Gas traces detected" };
  return { SAFE, "" };
}

// Fire risk: any alert condition latches until a mechanic resets it
Result evalFire() {
  String cause = "";
  if (shortActive) cause = "Short circuit: fire risk";
  else if (smokePct >= SMOKE_ALERT_PCT) cause = "Smoke in engine bay";
  else if (tempC >= TEMP_ALERT_C) cause = "Engine bay overheating";
  else if (tempTrend.ratePerMin >= TEMP_ROR_ALERT && tempC >= TEMP_ROR_MIN_C) cause = "Temp rising fast: fire?";

  if (cause.length() > 0) {
    if (!fireLatched) logEvent("FIRE_ALERT", cause);
    fireLatched = true;
    return { BLOCK, cause };
  }
  if (fireLatched) return { BLOCK, "Fire alert: inspect bay" };
  if (tempC >= TEMP_WARN_C) return { WARN, "Engine bay very hot" };
  if (smokePct >= SMOKE_WARN_PCT) return { WARN, "Smoke traces in bay" };
  return { SAFE, "" };
}

// Battery never blocks a start: a weak battery is an inconvenience, not a danger
Result evalBattery() {
  if (drainActive) return { WARN, "Abnormal battery drain" };
  if (battV < BATT_NOSTART_V) return { WARN, "Battery may not start" };
  if (minutesToFlat >= 0 && minutesToFlat <= BATT_PREDICT_MAX_MIN) {
    if (minutesToFlat < 1) return { WARN, "Battery flat in <1 min" };
    return { WARN, String("Battery flat in ~") + (int)minutesToFlat + " min" };
  }
  if (battV < BATT_LOW_V) return { WARN, String("Battery low: ") + (int)battSoc + "%" };
  return { SAFE, "" };
}

// Cross-checks: two weak signals together point to one specific cause
Result evalCorrelation() {
  bool rodentSigns = (motionEventsWindow > 0) || auxLoopBroken || critLoopBroken;
  bool abnormalCurrent = drainActive || shortActive;
  bool gasReliable = millis() >= GAS_WARMUP_MS;
  corrNoOverride = false;

  if (smokePct >= SMOKE_WARN_PCT && abnormalCurrent) {
    corrNoOverride = true;
    return { BLOCK, "Smoke + current: electrical fire" };
  }
  if (gasReliable && gasPpm >= GAS_WARN_PPM && rodentSigns) {
    corrNoOverride = true;
    return { BLOCK, "Rodent + gas: fuel line bitten?" };
  }
  if (abnormalCurrent && rodentSigns) {
    corrNoOverride = true;
    return { BLOCK, "Rodent + current: chewed wire?" };
  }
  if (waterDepthCm >= WATER_WARN_CM && abnormalCurrent) {
    return { WARN, "Water + drain: wet electrics" };
  }
  return { SAFE, "" };
}

// ===================== DECISION ENGINE =====================
// Overall state = the most severe module.
// Ties go in this priority order: fire, cross-check, gas, water, rodent, battery.
void decide() {
  rWater  = evalWater();
  rRodent = evalRodent();
  rGas    = evalGas();
  rFire   = evalFire();
  rBatt   = evalBattery();
  rCorr   = evalCorrelation();

  if (rCorr.reason != prevCorrReason) {
    if (rCorr.reason.length() > 0) logEvent("DIAGNOSIS", rCorr.reason);
    prevCorrReason = rCorr.reason;
  }

  Result ordered[6] = { rFire, rCorr, rGas, rWater, rRodent, rBatt };
  overall = SAFE;
  topReason = "All clear";
  for (int i = 0; i < 6; i++) {
    if (ordered[i].sev > overall) {
      overall = ordered[i].sev;
      topReason = ordered[i].reason;
    }
  }

  if (firstEval || overall != prevOverall) {
    logEvent("STATE_CHANGE", String(SEV_NAME[prevOverall]) + " -> " + SEV_NAME[overall] + ": " + topReason);
    if (!firstEval && overall == BLOCK) startBeep(3, 150, 150, 1800);  // alert anyone nearby
    prevOverall = overall;
    firstEval = false;
  } else if (topReason != prevReason) {
    logEvent("REASON_CHANGE", topReason);  // same severity, new cause: still worth recording
  }
  prevReason = topReason;
}

// Fire or gas danger: starting the engine could ignite something, so no override
bool ignitionDanger() {
  return rFire.sev == BLOCK || rGas.sev == BLOCK || (rCorr.sev == BLOCK && corrNoOverride);
}

// ===================== STARTER INTERLOCK =====================
void crank(const char* mode) {
  cranking = true;
  crankStart = millis();
  digitalWrite(PIN_RELAY, HIGH);
  setBanner("CRANKING", CRANK_MS);
  startBeep(1, 60, 0, 2500);
  logEvent("CRANK_ALLOWED", mode);
}

void deny(const String& why) {
  setBanner("START BLOCKED", 3000);
  startBeep(1, 900, 0, 400);
  logEvent("CRANK_DENIED", why);
}

void handleStart() {
  if (cranking) return;
  bool serviceHeld = (digitalRead(PIN_SERVICE_BTN) == LOW);

  // Emergency override: hold SERVICE + press START.
  // Never allowed when fire or gas is involved: the starter's spark could ignite it.
  if (serviceHeld) {
    serviceUsedForOverride = true;
    if (ignitionDanger()) { deny("Override refused: fire/gas risk"); return; }
    logEvent("OVERRIDE_START", String("Driver overrode: ") + topReason);
    crank("OVERRIDE");
    return;
  }

  switch (overall) {
    case SAFE:
      crank("NORMAL");
      break;
    case WARN:
      if (pendingConfirm && millis() - confirmStart <= CONFIRM_WINDOW_MS) {
        pendingConfirm = false;
        crank("CONFIRMED_AFTER_WARNING");
      } else {
        pendingConfirm = true;
        confirmStart = millis();
        setBanner("Press START again", CONFIRM_WINDOW_MS);
        startBeep(2, 80, 120, 1200);
        logEvent("START_NEEDS_CONFIRM", topReason);
      }
      break;
    case BLOCK:
      deny(topReason);
      break;
  }
}

// Mechanic presses SERVICE after inspecting the car. Latches clear only if the cause is gone.
void handleService() {
  if (!waterLatched && !critLatched && !fireLatched) {
    setBanner("Nothing to reset", 2000);
    return;
  }
  bool cleared = false;
  if (waterLatched && !intakeWet && waterDepthCm < WATER_WARN_CM && !waterSensorFault) {
    waterLatched = false;
    cleared = true;
  }
  if (critLatched && !critLoopBroken) {
    critLatched = false;
    cleared = true;
  }
  if (fireLatched && tempC < TEMP_WARN_C && smokePct < SMOKE_WARN_PCT && !shortActive) {
    fireLatched = false;
    cleared = true;
  }
  if (cleared) {
    setBanner("Service reset OK", 2000);
    logEvent("SERVICE_RESET", "Latch cleared after inspection");
  } else {
    setBanner("Reset refused", 2000);
    logEvent("SERVICE_RESET_REFUSED", "Fault still present");
  }
}

// ===================== OUTPUTS =====================
void updateLeds() {
  digitalWrite(PIN_LED_GREEN,  overall == SAFE  ? HIGH : LOW);
  digitalWrite(PIN_LED_YELLOW, overall == WARN  ? HIGH : LOW);
  digitalWrite(PIN_LED_RED,    overall == BLOCK ? HIGH : LOW);
}

void drawDisplay() {
  if (!displayOk) return;
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);

  display.setTextSize(2);
  display.setCursor(0, 0);
  display.print(SEV_NAME[overall]);

  display.setTextSize(1);
  display.setCursor(80, 0);
  display.print("ENGINE");
  display.setCursor(80, 8);
  display.print("BAY");

  // Line 1: water + gas
  display.setCursor(0, 17);
  if (waterSensorFault) display.print("W FAULT");
  else if (intakeWet) display.print("W INTAKE");
  else display.printf("W%5.1fcm", waterDepthCm);
  display.setCursor(60, 17);
  display.printf("G%5dppm", (int)gasPpm);

  // Line 2: temperature, smoke, current
  int shownMa = currentMa > 9999 ? 9999 : (int)currentMa;
  display.setCursor(0, 26);
  display.printf("T%3dC Smk%3d%% I%4dmA", (int)tempC, (int)smokePct, shownMa);

  // Line 3: rodents, wiring, battery
  display.setCursor(0, 35);
  display.printf("Rod%2d Wire %-3s B%4.1fV", motionEventsWindow,
                 critLoopBroken ? "CUT" : (auxLoopBroken ? "AUX" : "OK"), battV);

  // Lines 4-5: banner, or the main reason (wraps to two lines)
  display.setCursor(0, 46);
  String msg = (millis() < bannerUntil) ? banner : topReason;
  display.print(msg.substring(0, 42));
  display.display();
}

// ===================== SETUP / LOOP =====================
void setup() {
  Serial.begin(115200);

  pinMode(PIN_US_TRIG, OUTPUT);
  pinMode(PIN_US_ECHO, INPUT);
  pinMode(PIN_INTAKE_FLOAT, INPUT_PULLUP);
  pinMode(PIN_LOOP_CRIT, INPUT_PULLUP);
  pinMode(PIN_LOOP_AUX, INPUT_PULLUP);
  pinMode(PIN_PIR, INPUT);
  pinMode(PIN_START_BTN, INPUT_PULLUP);
  pinMode(PIN_SERVICE_BTN, INPUT_PULLUP);
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(PIN_LED_GREEN, OUTPUT);
  pinMode(PIN_LED_YELLOW, OUTPUT);
  pinMode(PIN_LED_RED, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_RELAY, LOW);  // starter circuit open by default (fail-safe)
  analogReadResolution(12);

  displayOk = display.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (displayOk) {
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 20);
    display.print("Engine Bay Guardian");
    display.setCursor(0, 34);
    display.print("Self-test...");
    display.display();
  }

  // Self-test: lamp check + report any input that is abnormal at boot
  digitalWrite(PIN_LED_GREEN, HIGH);
  digitalWrite(PIN_LED_YELLOW, HIGH);
  digitalWrite(PIN_LED_RED, HIGH);
  delay(600);
  readSensors();
  logEvent("BOOT", "Engine Bay Guardian phase 2");
  if (critLoopBroken)   logEvent("SELF_TEST", "Critical loop reads CUT at boot");
  if (auxLoopBroken)    logEvent("SELF_TEST", "Aux loop reads CUT at boot");
  if (intakeWet)        logEvent("SELF_TEST", "Intake float reads WET at boot");
  if (waterSensorFault) logEvent("SELF_TEST", "Ultrasonic not responding");

  netSetup();  // Phase 3: start Wi-Fi + MQTT in the background (does not wait)
}

void loop() {
  unsigned long now = millis();

  if (now - lastSensor >= SENSOR_PERIOD_MS) {
    lastSensor = now;
    readSensors();
    decide();
  }

  // SERVICE acts on release, so holding it for an override does not also attempt a reset
  Edge svc = readEdge(serviceBtn);
  if (svc == EDGE_PRESS) serviceUsedForOverride = false;
  if (svc == EDGE_RELEASE) {
    if (!serviceUsedForOverride) handleService();
    serviceUsedForOverride = false;
  }
  if (readEdge(startBtn) == EDGE_PRESS) handleStart();

  // Stop cranking after CRANK_MS, or immediately if fire/gas danger appears mid-crank
  if (cranking) {
    bool danger = ignitionDanger();
    if (millis() - crankStart >= CRANK_MS || danger) {
      cranking = false;
      digitalWrite(PIN_RELAY, LOW);
      logEvent(danger ? "CRANK_ABORTED" : "CRANK_END", danger ? topReason : String(""));
    }
  }

  // A pending WARN confirmation expires, or is cancelled if the state changes
  if (pendingConfirm && (millis() - confirmStart > CONFIRM_WINDOW_MS || overall != WARN)) {
    pendingConfirm = false;
  }

  // Fire alarm keeps sounding while a fire alert is active
  if (rFire.sev == BLOCK && beepsLeft == 0 && !beepOn && now - lastAlarm >= 2000) {
    startBeep(3, 200, 100, 2200);
    lastAlarm = now;
  }

  updateLeds();
  updateBeep();

  if (now - lastReport >= REPORT_PERIOD_MS) {
    lastReport = now;
    reportStatus();
  }
  if (now - lastDraw >= DISPLAY_PERIOD_MS) {
    lastDraw = now;
    drawDisplay();
  }
}
