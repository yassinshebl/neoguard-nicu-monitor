/*
 * NeoGuard Vibration Controller — Arduino Uno
 * =============================================
 *
 * Controls 5x DRV2605L haptic motor drivers via a TCA9548A I²C multiplexer.
 *
 * Channels:
 *   0–3: SVS (Smart Vibratory Stimulation) — stochastic randomized vibration
 *   4:   Rescue vibration — constant high-frequency burst
 *
 * Serial Protocol (115200 baud, newline-terminated):
 *   Commands:
 *     SVS_START    → Start stochastic vibration on channels 0–3
 *     SVS_STOP     → Stop SVS
 *     RESCUE_START → Start rescue vibration on channel 4
 *     RESCUE_STOP  → Stop rescue vibration
 *     STOP_ALL     → Emergency stop all channels
 *     PING         → Returns OK:PING
 *     STATUS       → Returns JSON-formatted motor status
 *
 *   Responses:
 *     OK:<cmd>      — Success
 *     ERR:<msg>     — Error
 *     STATUS:{...}  — Status JSON
 *
 * Hardware:
 *   - TCA9548A address: 0x70 (default)
 *   - DRV2605L address: 0x5A (default on each mux channel)
 *   - SDA → A4, SCL → A5 (Arduino Uno)
 *
 * IMPORTANT — PROTOTYPE ONLY
 * --------------------------
 * This firmware is for research prototyping. Not clinically validated.
 */

#include <Wire.h>

// --- Hardware Addresses ---
#define TCA9548A_ADDR    0x70
#define DRV2605L_ADDR    0x5A

// --- DRV2605L Registers ---
#define DRV2605_REG_STATUS      0x00
#define DRV2605_REG_MODE        0x01
#define DRV2605_REG_RTPIN       0x02
#define DRV2605_REG_LIBRARY     0x03
#define DRV2605_REG_WAVESEQ1    0x04
#define DRV2605_REG_WAVESEQ2    0x05
#define DRV2605_REG_GO          0x0C
#define DRV2605_REG_OVERDRIVE   0x0D
#define DRV2605_REG_SUSTAINPOS  0x0E
#define DRV2605_REG_SUSTAINNEG  0x0F
#define DRV2605_REG_BREAK       0x10
#define DRV2605_REG_CONTROL1    0x1B
#define DRV2605_REG_CONTROL3    0x1D
#define DRV2605_REG_FEEDBACK    0x1A

// --- Channel Config ---
#define NUM_SVS_CHANNELS   4
#define RESCUE_CHANNEL     4
#define TOTAL_CHANNELS     5

// --- SVS Effect Library (DRV2605 effect IDs for LRA) ---
// Light-to-moderate effects for gentle stochastic stimulation
const uint8_t SVS_EFFECTS[] = {
  1,   // Strong Click – 100%
  14,  // Strong Buzz – 100%
  47,  // Buzz 1 – 100%
  52,  // Pulsing Strong 1 – 100%
  64,  // Transition Hum 1 – 100%
  70,  // Transition Ramp Down Long Smooth 1 – 100%
};
const uint8_t NUM_SVS_EFFECTS = sizeof(SVS_EFFECTS) / sizeof(SVS_EFFECTS[0]);

// Rescue: Strong sustained vibration
const uint8_t RESCUE_EFFECT = 14;  // Strong Buzz – 100%

// --- State ---
bool svs_active = false;
bool rescue_active = false;
unsigned long last_svs_update = 0;
unsigned long svs_update_interval = 500;  // ms between SVS pattern changes

// --- Serial Buffer ---
char serial_buf[64];
uint8_t buf_idx = 0;

// ================================================================
// TCA9548A Multiplexer
// ================================================================
void tca_select(uint8_t channel) {
  if (channel > 7) return;
  Wire.beginTransmission(TCA9548A_ADDR);
  Wire.write(1 << channel);
  Wire.endTransmission();
}

// ================================================================
// DRV2605L Helpers
// ================================================================
void drv_write_reg(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(DRV2605L_ADDR);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

uint8_t drv_read_reg(uint8_t reg) {
  Wire.beginTransmission(DRV2605L_ADDR);
  Wire.write(reg);
  Wire.endTransmission(false);
  Wire.requestFrom(DRV2605L_ADDR, (uint8_t)1);
  if (Wire.available()) return Wire.read();
  return 0;
}

void drv_init(uint8_t channel) {
  tca_select(channel);
  delay(1);

  // Reset
  drv_write_reg(DRV2605_REG_MODE, 0x00);       // Internal trigger mode
  drv_write_reg(DRV2605_REG_RTPIN, 0x00);       // No real-time playback
  drv_write_reg(DRV2605_REG_LIBRARY, 0x06);     // LRA library
  drv_write_reg(DRV2605_REG_OVERDRIVE, 0x00);   // No overdrive
  drv_write_reg(DRV2605_REG_SUSTAINPOS, 0x00);
  drv_write_reg(DRV2605_REG_SUSTAINNEG, 0x00);
  drv_write_reg(DRV2605_REG_BREAK, 0x00);
  drv_write_reg(DRV2605_REG_WAVESEQ1, 0x00);    // No waveform
  drv_write_reg(DRV2605_REG_WAVESEQ2, 0x00);    // End sequence
}

void drv_play_effect(uint8_t channel, uint8_t effect_id) {
  tca_select(channel);
  drv_write_reg(DRV2605_REG_WAVESEQ1, effect_id);
  drv_write_reg(DRV2605_REG_WAVESEQ2, 0x00);  // End
  drv_write_reg(DRV2605_REG_GO, 0x01);         // Fire
}

void drv_stop(uint8_t channel) {
  tca_select(channel);
  drv_write_reg(DRV2605_REG_GO, 0x00);
}

// ================================================================
// SVS Stochastic Pattern
// ================================================================
void svs_update() {
  if (!svs_active) return;

  unsigned long now = millis();
  if (now - last_svs_update < svs_update_interval) return;
  last_svs_update = now;

  // Randomize which channels fire and which effect to use
  for (uint8_t ch = 0; ch < NUM_SVS_CHANNELS; ch++) {
    if (random(100) < 60) {  // 60% chance per channel per tick
      uint8_t effect = SVS_EFFECTS[random(NUM_SVS_EFFECTS)];
      drv_play_effect(ch, effect);
    }
  }

  // Randomize next interval (300–800 ms)
  svs_update_interval = random(300, 800);
}

// ================================================================
// Command Handlers
// ================================================================
void cmd_svs_start() {
  svs_active = true;
  last_svs_update = 0;
  Serial.println("OK:SVS_START");
}

void cmd_svs_stop() {
  svs_active = false;
  for (uint8_t ch = 0; ch < NUM_SVS_CHANNELS; ch++) {
    drv_stop(ch);
  }
  Serial.println("OK:SVS_STOP");
}

void cmd_rescue_start() {
  rescue_active = true;
  drv_play_effect(RESCUE_CHANNEL, RESCUE_EFFECT);
  Serial.println("OK:RESCUE_START");
}

void cmd_rescue_stop() {
  rescue_active = false;
  drv_stop(RESCUE_CHANNEL);
  Serial.println("OK:RESCUE_STOP");
}

void cmd_stop_all() {
  svs_active = false;
  rescue_active = false;
  for (uint8_t ch = 0; ch < TOTAL_CHANNELS; ch++) {
    drv_stop(ch);
  }
  Serial.println("OK:STOP_ALL");
}

void cmd_ping() {
  Serial.println("OK:PING");
}

void cmd_status() {
  Serial.print("STATUS:{\"svs_active\":");
  Serial.print(svs_active ? "true" : "false");
  Serial.print(",\"rescue_active\":");
  Serial.print(rescue_active ? "true" : "false");
  Serial.println("}");
}

void process_command(const char* cmd) {
  if (strcmp(cmd, "SVS_START") == 0) {
    cmd_svs_start();
  } else if (strcmp(cmd, "SVS_STOP") == 0) {
    cmd_svs_stop();
  } else if (strcmp(cmd, "RESCUE_START") == 0) {
    cmd_rescue_start();
  } else if (strcmp(cmd, "RESCUE_STOP") == 0) {
    cmd_rescue_stop();
  } else if (strcmp(cmd, "STOP_ALL") == 0) {
    cmd_stop_all();
  } else if (strcmp(cmd, "PING") == 0) {
    cmd_ping();
  } else if (strcmp(cmd, "STATUS") == 0) {
    cmd_status();
  } else {
    Serial.print("ERR:UNKNOWN_CMD:");
    Serial.println(cmd);
  }
}

// ================================================================
// Arduino Setup & Loop
// ================================================================
void setup() {
  Serial.begin(115200);
  Wire.begin();

  // Initialize all DRV2605L drivers
  for (uint8_t ch = 0; ch < TOTAL_CHANNELS; ch++) {
    drv_init(ch);
  }

  // Seed random with analog noise
  randomSeed(analogRead(A0));

  Serial.println("OK:BOOT");
}

void loop() {
  // Non-blocking serial read
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (buf_idx > 0) {
        serial_buf[buf_idx] = '\0';
        process_command(serial_buf);
        buf_idx = 0;
      }
    } else if (buf_idx < sizeof(serial_buf) - 1) {
      serial_buf[buf_idx++] = c;
    }
  }

  // Non-blocking SVS stochastic update
  svs_update();

  // Keep rescue vibration alive (re-trigger effect periodically)
  if (rescue_active) {
    static unsigned long last_rescue = 0;
    if (millis() - last_rescue > 1000) {
      drv_play_effect(RESCUE_CHANNEL, RESCUE_EFFECT);
      last_rescue = millis();
    }
  }
}
