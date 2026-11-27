#include <Arduino.h>
#include <Wire.h>
#include <SPI.h>
#include <SD.h>
#include <driver/i2s_std.h>
#include <freertos/FreeRTOS.h>
#include <freertos/ringbuf.h>
#include <esp_timer.h>

constexpr int PIN_BTN_REC  = 1;
constexpr int PIN_BTN_MARK = 2;
constexpr int PIN_I2S_BCLK = 4;
constexpr int PIN_I2S_WS   = 5;
constexpr int PIN_I2S_DIN  = 6;
constexpr int PIN_ACC_INT  = 7;
constexpr int PIN_SDA      = 8;
constexpr int PIN_SCL      = 9;
constexpr int PIN_SD_CS    = 10;
constexpr int PIN_SD_MOSI  = 11;
constexpr int PIN_SD_SCK   = 12;
constexpr int PIN_SD_MISO  = 13;
constexpr int PIN_VBAT     = 14;
constexpr int PIN_LED      = 15;

constexpr uint16_t AUDIO_FS    = 16000;
constexpr int      AUDIO_BLOCK = 512;
constexpr uint16_t ACC_ODR     = 800;
constexpr uint8_t  ACC_RANGE_G = 2;
constexpr size_t   RING_BYTES  = 64 * 1024;

constexpr uint8_t ACC_REG_WHO_AM_I  = 0x0F;
constexpr uint8_t ACC_REG_CTRL1     = 0x20;
constexpr uint8_t ACC_REG_CTRL2     = 0x21;
constexpr uint8_t ACC_REG_CTRL6     = 0x25;
constexpr uint8_t ACC_REG_OUT_X_L   = 0x28;
constexpr uint8_t ACC_REG_FIFO_CTRL = 0x2E;
constexpr uint8_t ACC_REG_FIFO_SMPL = 0x2F;
constexpr uint8_t ACC_WHO_AM_I_VAL  = 0x44;
uint8_t accAddr = 0x18;

struct __attribute__((packed)) FileHdr {
  char     magic[4];
  uint16_t version;
  uint16_t audioFs;
  uint16_t accOdr;
  uint8_t  accRangeG;
  uint8_t  reserved;
  uint64_t unusedZero;
};
struct __attribute__((packed)) PktHdr {
  uint8_t  type;
  uint16_t len;
  uint64_t tUs;
  uint32_t idx;
};

enum : uint8_t { T_AUDIO = 1, T_ACC = 2, T_MARK = 3, T_BATT = 4, T_START = 5, T_SUMMARY = 6 };

static i2s_chan_handle_t rxChan = nullptr;
static RingbufHandle_t   ring   = nullptr;
static volatile bool     recording = false;
static volatile uint8_t  cmd = 0;
static volatile int64_t  t0Us = 0;
static volatile uint32_t audioDrops = 0, accDrops = 0, accOverflows = 0;
static volatile bool     fatalError = false;
static File              outFile;

static inline int64_t nowRel() { return esp_timer_get_time() - t0Us; }

static bool sendPkt(uint8_t type, uint32_t idx, int64_t tUs, const void* payload, uint16_t len) {
  void* p = nullptr;
  if (xRingbufferSendAcquire(ring, &p, sizeof(PktHdr) + len, 0) != pdTRUE) return false;
  PktHdr h{type, len, (uint64_t)tUs, idx};
  memcpy(p, &h, sizeof(h));
  if (len) memcpy((uint8_t*)p + sizeof(h), payload, len);
  xRingbufferSendComplete(ring, p);
  return true;
}

static bool accWrite(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(accAddr); Wire.write(reg); Wire.write(val);
  return Wire.endTransmission() == 0;
}
static bool accRead(uint8_t reg, uint8_t* buf, uint8_t n) {
  Wire.beginTransmission(accAddr); Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)accAddr, (int)n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}
static bool accInit() {
  Wire.begin(PIN_SDA, PIN_SCL, 400000);
  for (uint8_t a : {0x18, 0x19}) {
    accAddr = a;
    uint8_t id = 0;
    if (accRead(ACC_REG_WHO_AM_I, &id, 1) && id == ACC_WHO_AM_I_VAL) {
      accWrite(ACC_REG_CTRL2, 0x40);
      delay(10);
      accWrite(ACC_REG_CTRL2, 0x0C);
      accWrite(ACC_REG_CTRL6, 0x04);
      accWrite(ACC_REG_FIFO_CTRL, 0x00);
      accWrite(ACC_REG_CTRL1, 0x84);
      Serial.printf("LIS2DW12 found at 0x%02X\n", accAddr);
      return true;
    }
  }
  return false;
}
static void accFifoRestart() {
  accWrite(ACC_REG_FIFO_CTRL, 0x00);
  accWrite(ACC_REG_FIFO_CTRL, 0xC0);
}

static void micTask(void*) {
  static int32_t buf[AUDIO_BLOCK];
  uint32_t idx = 0;
  while (true) {
    size_t got = 0;
    if (i2s_channel_read(rxChan, buf, sizeof(buf), &got, 1000) != ESP_OK) continue;
    int64_t t = nowRel();
    if (!recording) { idx = 0; continue; }
    size_t n = got / sizeof(int32_t);
    for (size_t i = 0; i < n; i++) buf[i] >>= 8;
    if (!sendPkt(T_AUDIO, idx, t, buf, n * sizeof(int32_t))) audioDrops++;
    idx += n;
  }
}

static void accTask(void*) {
  int16_t buf[32 * 3];
  uint32_t idx = 0;
  bool wasRec = false;
  while (true) {
    vTaskDelay(pdMS_TO_TICKS(10));
    if (!recording) { wasRec = false; continue; }
    if (!wasRec) { accFifoRestart(); idx = 0; wasRec = true; continue; }
    uint8_t s = 0;
    if (!accRead(ACC_REG_FIFO_SMPL, &s, 1)) continue;
    if (s & 0x40) accOverflows++;
    uint8_t n = s & 0x3F;
    if (n == 0) continue;
    if (n > 32) n = 32;
    uint8_t raw[6];
    uint8_t got = 0;
    for (; got < n; got++) {
      if (!accRead(ACC_REG_OUT_X_L, raw, 6)) break;
      memcpy(&buf[got * 3], raw, 6);
    }
    if (got == 0) continue;
    int64_t t = nowRel();
    if (!sendPkt(T_ACC, idx, t, buf, got * 6)) accDrops++;
    idx += got;
  }
}

static String nextFileName() {
  char name[24];
  for (int i = 1; i < 10000; i++) {
    snprintf(name, sizeof(name), "/rec_%04d.bin", i);
    if (!SD.exists(name)) return String(name);
  }
  return String("/rec_9999.bin");
}
static void writeItem(size_t size, void* item) {
  if (outFile.write((const uint8_t*)item, size) != size) fatalError = true;
  vRingbufferReturnItem(ring, item);
}
static void writerTask(void*) {
  uint32_t lastFlush = 0;
  while (true) {
    if (cmd == 1) {
      String fn = nextFileName();
      outFile = SD.open(fn, FILE_WRITE);
      if (!outFile) { fatalError = true; cmd = 0; continue; }
      FileHdr h{{'S', 'W', 'L', 'G'}, 1, AUDIO_FS, ACC_ODR, ACC_RANGE_G, 0, 0};
      outFile.write((const uint8_t*)&h, sizeof(h));
      audioDrops = accDrops = accOverflows = 0;
      t0Us = esp_timer_get_time();
      sendPkt(T_START, 0, 0, nullptr, 0);
      Serial.printf("Recording to %s\n", fn.c_str());
      recording = true;
      cmd = 0;
      lastFlush = millis();
    } else if (cmd == 2) {
      recording = false;
      vTaskDelay(pdMS_TO_TICKS(150));
      size_t size; void* item;
      while ((item = xRingbufferReceive(ring, &size, 0)) != nullptr) writeItem(size, item);
      uint32_t sum[3] = {audioDrops, accDrops, accOverflows};
      PktHdr h{T_SUMMARY, sizeof(sum), (uint64_t)nowRel(), 0};
      outFile.write((const uint8_t*)&h, sizeof(h));
      outFile.write((const uint8_t*)sum, sizeof(sum));
      outFile.close();
      Serial.printf("Stopped. Dropped audio packets: %u, accel packets: %u, FIFO overflows: %u\n",
                    (unsigned)audioDrops, (unsigned)accDrops, (unsigned)accOverflows);
      cmd = 0;
    }
    size_t size; void* item = xRingbufferReceive(ring, &size, pdMS_TO_TICKS(50));
    if (item) {
      if (outFile) writeItem(size, item); else vRingbufferReturnItem(ring, item);
    }
    if (recording && millis() - lastFlush > 2000) { outFile.flush(); lastFlush = millis(); }
  }
}

static bool micInit() {
  i2s_chan_config_t chan = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
  chan.dma_desc_num = 8;
  chan.dma_frame_num = 256;
  if (i2s_new_channel(&chan, nullptr, &rxChan) != ESP_OK) return false;
  i2s_std_config_t cfg = {
    .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_FS),
    .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO),
    .gpio_cfg = {
      .mclk = I2S_GPIO_UNUSED,
      .bclk = (gpio_num_t)PIN_I2S_BCLK,
      .ws   = (gpio_num_t)PIN_I2S_WS,
      .dout = I2S_GPIO_UNUSED,
      .din  = (gpio_num_t)PIN_I2S_DIN,
      .invert_flags = {false, false, false},
    },
  };
  cfg.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;
  if (i2s_channel_init_std_mode(rxChan, &cfg) != ESP_OK) return false;
  return i2s_channel_enable(rxChan) == ESP_OK;
}

static void errorBlink(const char* msg) {
  Serial.println(msg);
  while (true) { digitalWrite(PIN_LED, !digitalRead(PIN_LED)); delay(100); }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BTN_REC, INPUT_PULLUP);
  pinMode(PIN_BTN_MARK, INPUT_PULLUP);
  analogReadResolution(12);
  delay(500);

  SPI.begin(PIN_SD_SCK, PIN_SD_MISO, PIN_SD_MOSI, PIN_SD_CS);
  if (!SD.begin(PIN_SD_CS, SPI, 10000000)) errorBlink("ERROR: no microSD card found");
  if (!accInit())  errorBlink("ERROR: LIS2DW12 not answering, check SDA/SCL, power and address");
  if (!micInit())  errorBlink("ERROR: I2S failed to start");

  ring = xRingbufferCreate(RING_BYTES, RINGBUF_TYPE_NOSPLIT);
  if (!ring) errorBlink("ERROR: out of memory for the ring buffer");

  xTaskCreatePinnedToCore(micTask,    "mic", 4096, nullptr, 5, nullptr, 1);
  xTaskCreatePinnedToCore(accTask,    "acc", 4096, nullptr, 4, nullptr, 1);
  xTaskCreatePinnedToCore(writerTask, "sd",  8192, nullptr, 3, nullptr, 0);
  Serial.println("Ready. Press REC to start.");
}

static bool pressed(int pin, bool& last, uint32_t& tChange) {
  bool now = digitalRead(pin) == LOW;
  if (now != last && millis() - tChange > 40) { last = now; tChange = millis(); return now; }
  return false;
}

void loop() {
  static bool lastRec = false, lastMark = false;
  static uint32_t tRec = 0, tMark = 0, tBatt = 0, tLed = 0;

  if (fatalError) { recording = false; errorBlink("ERROR: SD write failed"); }

  if (pressed(PIN_BTN_REC, lastRec, tRec) && cmd == 0) cmd = recording ? 2 : 1;
  if (pressed(PIN_BTN_MARK, lastMark, tMark) && recording) {
    sendPkt(T_MARK, 0, nowRel(), nullptr, 0);
    Serial.println("marker");
  }
  if (recording && millis() - tBatt > 10000) {
    tBatt = millis();
    uint16_t mv = analogReadMilliVolts(PIN_VBAT) * 2;
    sendPkt(T_BATT, 0, nowRel(), &mv, sizeof(mv));
  }
  if (recording) digitalWrite(PIN_LED, HIGH);
  else if (millis() - tLed > 700) { tLed = millis(); digitalWrite(PIN_LED, !digitalRead(PIN_LED)); }
  delay(5);
}
