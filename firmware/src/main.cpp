#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include <WiFi.h>
#include "pinout.h"
#include "pet_engine.h"
#include "oled_hud.h"
#include "audio_i2s.h"
#include "usb_hid_ctrl.h"
#include "ai_client.h"
#include "halo_led.h"

// Load local credentials from git-ignored secrets.h if present; fall back to placeholders
#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef WIFI_SSID
#define WIFI_SSID "YOUR_WIFI_SSID"
#endif
#ifndef WIFI_PASS
#define WIFI_PASS "YOUR_WIFI_PASSWORD"
#endif
#ifndef AGENT_HOST
#define AGENT_HOST "192.168.1.10"
#endif
#ifndef AGENT_PORT
#define AGENT_PORT 8765
#endif
#ifndef AGENT_API_TOKEN
#define AGENT_API_TOKEN ""
#endif
#ifndef REMOTE_RELAY_URL
#define REMOTE_RELAY_URL ""
#endif
#ifndef REMOTE_RELAY_TOKEN
#define REMOTE_RELAY_TOKEN ""
#endif

LGFX_HoloPet tft(
  HoloPetPins::TFT_SCLK,
  HoloPetPins::TFT_MOSI,
  HoloPetPins::TFT_DC,
  HoloPetPins::TFT_CS,
  HoloPetPins::TFT_RST,
  HoloPetPins::TFT_BLK
);
HoloOledHud oledHud;
HaloRingLed haloLed;
PetEngine pet;
UsbHidController usbHid;
HoloPetAIClient aiClient;
SPIClass sdSpi(HSPI);
bool sdReady = false;

unsigned long lastHallMs = 0;
unsigned long lastTouchMs = 0;
unsigned long lastFrameMs = 0;
unsigned long lastOledMs = 0;
unsigned long lastMicMs = 0;
unsigned long bootBtnDownMs = 0;
bool bootBtnHandled = false;
unsigned long touchDownMs = 0;
bool touchPttHandled = false;
unsigned long vadHighStartMs = 0;
unsigned long lastVadTriggerMs = 0;
bool handsfreeVadEnabled = false;
uint8_t micLevel = 0;
String serialBuf = "";

// Supply monitor on BAT_SENSE (see pinout.h). Below ~3.5 V the 3.3 V regulator runs out of headroom
// and Wi-Fi bursts start to brown the board out, so warn a little above that.
static const uint32_t kSupplyPresentMv = 1000;   // lower = divider not fitted (dev kit) -> ignore
static const uint32_t kBatteryLowMv = 3550;
static const uint32_t kUsbPowerMv = 4350;        // a LiPo never exceeds 4.2 V; USB gives about 4.6 V
unsigned long lastSupplyMs = 0;
uint32_t supplyMv = 0;
uint8_t lowSupplyCount = 0;
bool lowSupplyWarned = false;

static uint32_t readSupplyMilliVolts() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogReadMilliVolts(HoloPetPins::BAT_SENSE);
  }
  return (sum / 8) * 2;  // the divider halves VSYS
}

static const char* supplyLabel(uint32_t mv) {
  if (mv < kSupplyPresentMv) return "not measured (no divider on this board)";
  if (mv >= kUsbPowerMv) return "USB power";
  if (mv < kBatteryLowMv) return "battery LOW";
  return "battery";
}

static const char* const kStatusListening = "Listening...";
static const char* const kStatusThinking = "Thinking...";

// The voice turn blocks the main loop, so its status is drawn right away on both screens.
static void showStatusNow(const char* text) {
  pet.caption = text;
  pet.render(tft);
  if (oledHud.ready) {
    oledHud.renderHud(pet, WiFi.status() == WL_CONNECTED, sdReady, micLevel);
  }
}

// Longest push-to-talk clip. With PSRAM a full sentence fits (6 s = 192 KB); without it the
// buffer below falls back to DRAM and caps at 2 s. Recording still ends early on silence.
static uint32_t pttMaxMs() {
  return psramFound() ? 6000UL : 3000UL;
}

static bool recordAndSendVoice(uint32_t maxMs, bool requireWake) {
  aiClient.lastVoiceQuietIgnore = false;
  size_t maxSamples = (16000UL * maxMs) / 1000UL;
  int16_t* pcm = static_cast<int16_t*>(ps_malloc(maxSamples * sizeof(int16_t)));
  if (!pcm) {
    if (maxSamples > 32000) maxSamples = 32000; // cap 64KB on DRAM-only ESP32-S3
    pcm = static_cast<int16_t*>(malloc(maxSamples * sizeof(int16_t)));
  }
  if (!pcm) {
    Serial.println("Voice buffer alloc failed.");
    pet.caption = "Voice: out of memory";
    return false;
  }
  const String captionBefore = pet.caption;
  if (!requireWake) {
    HoloPetAudio::playInteractBeep(true);
  }
  showStatusNow(kStatusListening);
  size_t got = HoloPetAudio::captureUntilSilence(pcm, maxSamples, 600, 700, 220);
  int32_t peak = 0;
  for (size_t i = 0; i < got; i++) {
    int32_t a = abs(pcm[i]);
    if (a > peak) peak = a;
  }
  Serial.printf("Captured %u samples (peak=%ld, wake=%s)\n", (unsigned)got, (long)peak, requireWake ? "ON" : "OFF");
  bool ok = false;
  if (WiFi.status() != WL_CONNECTED) {
    pet.caption = "Voice: no Wi-Fi";
  } else if (got == 0) {
    pet.caption = "Voice: mic gave no audio";
  } else {
    showStatusNow(kStatusThinking);
    ok = aiClient.sendVoiceWav(pcm, got, 16000, requireWake);
    if (ok) {
      Serial.printf("Tomi reply -> %s\n", pet.aiReply.c_str());
    } else if (aiClient.lastVoiceQuietIgnore) {
      pet.caption = captionBefore;  // background noise without the wake word: leave the screen alone
    }
    // Never leave the progress text behind, whatever path the request took.
    if (pet.caption == kStatusThinking) {
      pet.caption = ok ? "" : "Voice: no answer";
    }
  }
  free(pcm);
  if (!ok && !aiClient.lastVoiceQuietIgnore) {
    Serial.printf("Voice turn failed -> %s\n", pet.caption.c_str());
    if (!requireWake) HoloPetAudio::playInteractBeep(false);
  }
  return ok;
}

static void printHelp() {
  Serial.println("=== HoloCore V4 Bring-up CLI ===");
  Serial.println("  help   - Show commands");
  Serial.println("  status - Show Wi-Fi, SD, OLED, Hall, Touch, Mic, Mode, Supply, Heap/PSRAM");
  Serial.println("  beep   - Play 880Hz 120ms test tone on MAX98357A");
  Serial.println("  mic    - Print 5 live INMP441 microphone RMS samples");
  Serial.println("  i2c    - Scan J8 I2C bus (GPIO6 SDA, GPIO7 SCL)");
  Serial.println("  mode   - Cycle hologram display mode (Jellyfish / Orb / Tomi)");
  Serial.println("  mirror - Toggle prism horizontal mirror");
  Serial.println("  feed       - Trigger pet feed event");
  Serial.println("  touch      - Trigger pet touch event");
  Serial.println("  wake       - Send USB-HID Wake + Wake-on-LAN to PC");
  Serial.println("  lock       - Send USB-HID Win+L lock screen to PC");
  Serial.println("  chat <msg> - Send Vietnamese prompt to Tomi Agent Server");
  Serial.println("  ptt        - Record clip and speak with Tomi (VieNeu-TTS/Edge-TTS playback)");
  Serial.println("  handsfree  - Toggle hands-free 'Ê Tomi' wake-word listener");
}

static void printStatus() {
  Serial.println("--- HoloCore V4 Status ---");
  Serial.printf("Wi-Fi : %s (IP=%s)\n",
                WiFi.status() == WL_CONNECTED ? "CONNECTED" : "DISCONNECTED",
                WiFi.localIP().toString().c_str());
  if (sdReady) {
    uint64_t mb = SD.cardSize() / (1024ULL * 1024ULL);
    Serial.printf("SD    : OK (%llu MB)\n", (unsigned long long)mb);
  } else {
    Serial.println("SD    : NOT PRESENT");
  }
  Serial.printf("OLED  : %s (0x%02X)\n", oledHud.ready ? "READY" : "NONE", oledHud.detectedAddr);
  Serial.printf("Hall  : %s\n", digitalRead(HoloPetPins::HALL_SENSE) == LOW ? "MAGNET(LOW)" : "IDLE(HIGH)");
  Serial.printf("Touch : %lu\n", (unsigned long)touchRead(HoloPetPins::TOUCH_PAD));
  Serial.printf("Mic   : %u%%\n", micLevel);
  uint32_t mvNow = readSupplyMilliVolts();
  Serial.printf("Supply: %lu.%02lu V (%s)\n",
                (unsigned long)(mvNow / 1000), (unsigned long)((mvNow % 1000) / 10), supplyLabel(mvNow));
  Serial.printf("Pet   : mode=%u size=%d fullness=%d mirror=%s\n",
                pet.mode, pet.sizeLevel, pet.fullness, pet.mirrorForPrism ? "ON" : "OFF");
  Serial.printf("Memory: FreeHeap=%lu | PSRAM=%lu free of %lu | frame buffer=%s\n",
                (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getFreePsram(),
                (unsigned long)ESP.getPsramSize(), pet.usesFrameBuffer() ? "ON" : "OFF (direct draw)");
  Serial.printf("USB   : %s | remote wakeup %s | Wake-on-LAN MAC %s\n",
                usbHid.usbHostActive() ? "HOST ACTIVE" : (usbHid.usbHostSuspended() ? "HOST ASLEEP (suspended)" : "NO HOST"),
                usbHid.remoteWakeAdvertised ? "advertised" : "not advertised",
                usbHid.wolConfigured() ? "set" : "not set");
}

static void handleSerialCommand(String rawCmd) {
  rawCmd.trim();
  if (rawCmd.length() == 0) return;
  String cmd = rawCmd;
  cmd.toLowerCase();

  if (cmd == "help" || cmd == "?") {
    printHelp();
  } else if (cmd == "status") {
    printStatus();
  } else if (cmd == "beep") {
    Serial.println("Playing 880Hz 120ms test tone...");
    HoloPetAudio::playTone(880.0f, 120, 0.18f);
  } else if (cmd == "mic") {
    Serial.println("Sampling INMP441 mic (5x):");
    for (int i = 0; i < 5; i++) {
      micLevel = HoloPetAudio::readMicLevel();
      Serial.printf("  [%d] level=%u%%\n", i + 1, micLevel);
      delay(40);
    }
  } else if (cmd == "i2c") {
    oledHud.scanI2CBus();
  } else if (cmd == "mode") {
    pet.cycleMode();
    HoloPetAudio::playInteractBeep(true);
    aiClient.sendModeSync(pet.mode);
    Serial.printf("Mode -> %u (%s)\n", pet.mode, pet.caption.c_str());
  } else if (cmd == "mirror") {
    pet.mirrorForPrism = !pet.mirrorForPrism;
    pet.caption = pet.mirrorForPrism ? "Mirror: ON" : "Mirror: OFF";
    Serial.println(pet.caption);
  } else if (cmd == "feed") {
    pet.applyFeed();
    HoloPetAudio::playInteractBeep(!pet.stuck);
    aiClient.sendEvent("feed");
    Serial.printf("Feed -> size=%d fullness=%d (%s)\n", pet.sizeLevel, pet.fullness, pet.caption.c_str());
  } else if (cmd == "touch") {
    pet.applyTouch();
    pet.cycleMode();
    HoloPetAudio::playInteractBeep(true);
    aiClient.sendEvent("touch");
    aiClient.sendModeSync(pet.mode);
    Serial.printf("Touch -> mode=%u (%s)\n", pet.mode, pet.caption.c_str());
  } else if (cmd == "wake") {
    bool woke = usbHid.execPcCmd("wake");
    pet.caption = woke ? "PC: wake" : "PC: wake FAILED";
    if (woke) {
      Serial.printf("Wake sent (USB=%s, Wake-on-LAN=%s).\n",
                    usbHid.lastWakeUsb ? "yes" : "no", usbHid.lastWakeWol ? "yes" : "no");
    } else {
      Serial.println("Wake NOT sent: no USB host armed for remote wakeup, and no WOL_TARGET_MAC / Wi-Fi.");
    }
  } else if (cmd == "lock") {
    bool locked = usbHid.execPcCmd("lock");
    pet.caption = locked ? "PC: lock" : "PC: lock FAILED";
    Serial.println(locked ? "Sent USB HID Win+L lock." : "Lock NOT sent: no awake USB host.");
  } else if (cmd.startsWith("chat ")) {
    String msg = rawCmd.substring(5);
    msg.trim();
    if (msg.length() > 0) {
      aiClient.sendChatText(msg);
      Serial.printf("Sent chat: %s\n", msg.c_str());
    }
  } else if (cmd == "ptt") {
    recordAndSendVoice(pttMaxMs(), false);
  } else if (cmd == "handsfree") {
    handsfreeVadEnabled = !handsfreeVadEnabled;
    Serial.printf("Hands-free Tomi wake listener: %s\n", handsfreeVadEnabled ? "ON" : "OFF");
  } else {
    Serial.printf("Unknown command '%s' (type 'help')\n", cmd.c_str());
  }
}

static void pollSerialCli() {
  while (Serial.available() > 0) {
    char ch = static_cast<char>(Serial.read());
    if (ch == '\r' || ch == '\n') {
      if (serialBuf.length() > 0) {
        String cmd = serialBuf;
        serialBuf = "";
        handleSerialCommand(cmd);
      }
    } else if (serialBuf.length() < 256) {
      serialBuf += ch;
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(HoloPetPins::BOOT_BTN, INPUT_PULLUP);
  pinMode(HoloPetPins::HALL_SENSE, INPUT_PULLUP);
  pinMode(HoloPetPins::LED_STATUS, OUTPUT);
  digitalWrite(HoloPetPins::LED_STATUS, LOW);  // Active-LOW status LED ON at boot

  Serial.println("\n=== AI HoloCore V4 Dual-Screen Boot ===");

  usbHid.begin();
  sdSpi.begin(HoloPetPins::SD_CLK, HoloPetPins::SD_MISO, HoloPetPins::SD_MOSI, HoloPetPins::SD_CS);
  sdReady = SD.begin(HoloPetPins::SD_CS, sdSpi);
  Serial.printf("MicroSD init: %s\n", sdReady ? "OK" : "NOT PRESENT");

  tft.init();
  tft.setBrightness(220);

  oledHud.begin();
  haloLed.begin();

  HoloPetAudio::initSpeaker();
  HoloPetAudio::playBootChime();
  HoloPetAudio::initMic();

  aiClient.begin(WIFI_SSID, WIFI_PASS, AGENT_HOST, AGENT_PORT, &pet, &usbHid);
  aiClient.setApiToken(AGENT_API_TOKEN);
  aiClient.setRemoteRelay(REMOTE_RELAY_URL, REMOTE_RELAY_TOKEN);
  printHelp();
}

void loop() {
  aiClient.loop();
  pollSerialCli();
  unsigned long now = millis();

  // Detect magnet from shaker or wake gesture (Hall switch on J5, open-drain, active LOW)
  if (digitalRead(HoloPetPins::HALL_SENSE) == LOW && (now - lastHallMs > 600)) {
    lastHallMs = now;
    pet.applyFeed();
    HoloPetAudio::playInteractBeep(!pet.stuck);
    aiClient.sendEvent("feed");
  }

  // Capacitive TOUCH_PAD: quick tap (<550ms) cycles mode; hold (>=550ms) starts PTT voice chat with Tomi
  bool touchDown = (touchRead(HoloPetPins::TOUCH_PAD) > 35000);
  if (touchDown) {
    if (touchDownMs == 0) {
      touchDownMs = now;
      touchPttHandled = false;
    } else if (!touchPttHandled && (now - touchDownMs >= 550)) {
      touchPttHandled = true;
      recordAndSendVoice(pttMaxMs(), false);
    }
  } else if (touchDownMs != 0) {
    unsigned long heldTouch = now - touchDownMs;
    touchDownMs = 0;
    if (!touchPttHandled && heldTouch >= 30 && (now - lastTouchMs > 400)) {
      lastTouchMs = now;
      pet.applyTouch();
      pet.cycleMode();
      HoloPetAudio::playInteractBeep(true);
      aiClient.sendEvent("touch");
      aiClient.sendModeSync(pet.mode);
    }
  }

  // Physical BOOT_BTN (SW1 / GPIO0): short release cycles mode; long hold toggles prism mirror
  bool btnDown = (digitalRead(HoloPetPins::BOOT_BTN) == LOW);
  if (btnDown) {
    if (bootBtnDownMs == 0) {
      bootBtnDownMs = now;
      bootBtnHandled = false;
    } else if (!bootBtnHandled && (now - bootBtnDownMs > 1200)) {
      bootBtnHandled = true;
      pet.mirrorForPrism = !pet.mirrorForPrism;
      pet.caption = pet.mirrorForPrism ? "Mirror: ON" : "Mirror: OFF";
      HoloPetAudio::playInteractBeep(true);
    }
  } else if (bootBtnDownMs != 0) {
    unsigned long held = now - bootBtnDownMs;
    bootBtnDownMs = 0;
    if (!bootBtnHandled && held >= 50 && held <= 1000) {
      pet.cycleMode();
      HoloPetAudio::playInteractBeep(true);
      aiClient.sendModeSync(pet.mode);
    }
  }

  if (now - lastMicMs >= 50) {
    lastMicMs = now;
    micLevel = HoloPetAudio::readMicLevel();
    if (handsfreeVadEnabled && WiFi.status() == WL_CONNECTED && (now - lastVadTriggerMs > 2500)) {
      if (micLevel >= 38) {
        if (vadHighStartMs == 0) {
          vadHighStartMs = now;
        } else if (now - vadHighStartMs >= 180) {
          vadHighStartMs = 0;
          lastVadTriggerMs = now;
          recordAndSendVoice(2500, true);
        }
      } else {
        vadHighStartMs = 0;
      }
    }
  }

  // Supply monitor every 10 s. Three low readings in a row (30 s) raise one warning; it re-arms once
  // the voltage has recovered (USB plugged in, or the load dropped).
  if (now - lastSupplyMs >= 10000) {
    lastSupplyMs = now;
    supplyMv = readSupplyMilliVolts();
    bool low = supplyMv >= kSupplyPresentMv && supplyMv < kBatteryLowMv;
    if (low) {
      if (lowSupplyCount < 3) lowSupplyCount++;
      if (lowSupplyCount >= 3 && !lowSupplyWarned) {
        lowSupplyWarned = true;
        pet.caption = "Battery low - plug in USB";
        Serial.printf("Battery low: %lu mV\n", (unsigned long)supplyMv);
        HoloPetAudio::playInteractBeep(false);
      }
    } else {
      lowSupplyCount = 0;
      if (supplyMv > kBatteryLowMv + 150) lowSupplyWarned = false;
    }
  }

  // Screen #1: 2.0" IPS ST7789 320x240 (~30 FPS) + 4x Halo Ring RGB LEDs
  if (now - lastFrameMs >= 33) {
    lastFrameMs = now;
    pet.tick();
    pet.render(tft);
    haloLed.update(pet.stuck, pet.mode, pet.phase);
  }

  // Screen #2: 0.96" I2C OLED Visor HUD (~10 Hz)
  if (oledHud.ready && (now - lastOledMs >= 100)) {
    lastOledMs = now;
    oledHud.renderHud(pet, WiFi.status() == WL_CONNECTED, sdReady, micLevel);
  }
}
