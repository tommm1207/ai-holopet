#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <LovyanGFX.hpp>
#include "pinout.h"
#include "pet_engine.h"
#include "vi_text.h"

class LGFX_HoloOLED : public lgfx::LGFX_Device {
  lgfx::Panel_SSD1306 _panel_instance;
  lgfx::Bus_I2C       _bus_instance;

public:
  explicit LGFX_HoloOLED(uint8_t addr = HoloPetPins::OLED_I2C_ADDR) {
    {
      auto cfg = _bus_instance.config();
      cfg.i2c_port   = 0;
      cfg.freq_write = 400000;
      cfg.freq_read  = 400000;
      cfg.pin_sda    = HoloPetPins::I2C_SDA;
      cfg.pin_scl    = HoloPetPins::I2C_SCL;
      cfg.i2c_addr   = addr;
      _bus_instance.config(cfg);
      _panel_instance.setBus(&_bus_instance);
    }
    {
      auto cfg = _panel_instance.config();
      cfg.panel_width   = 128;
      cfg.panel_height  = 64;
      cfg.memory_width  = 128;
      cfg.memory_height = 64;
      cfg.offset_x = 0;
      cfg.offset_y = 0;
      _panel_instance.config(cfg);
    }
    setPanel(&_panel_instance);
  }
};

class HoloOledHud {
public:
  bool ready = false;
  uint8_t detectedAddr = 0;

  bool begin() {
    Wire.begin(HoloPetPins::I2C_SDA, HoloPetPins::I2C_SCL, 400000);
    detectedAddr = 0;
    for (uint8_t addr : {HoloPetPins::OLED_I2C_ADDR, HoloPetPins::OLED_I2C_ADDR_ALT}) {
      Wire.beginTransmission(addr);
      if (Wire.endTransmission() == 0) {
        detectedAddr = addr;
        break;
      }
    }
    Wire.end();

    if (detectedAddr == 0) {
      ready = false;
      Serial.println("OLED 0.96\" HUD: NOT PRESENT (skipping Screen #2 cleanly)");
      return false;
    }

    _oled = new LGFX_HoloOLED(detectedAddr);
    _oled->init();
    _oled->setRotation(0);
    _oled->setBrightness(200);
    _oled->fillScreen(TFT_BLACK);
    ready = true;
    Serial.printf("OLED 0.96\" HUD ready at 0x%02X (SDA=%d, SCL=%d)\n",
                  detectedAddr, HoloPetPins::I2C_SDA, HoloPetPins::I2C_SCL);
    return true;
  }

  void renderHud(const PetEngine& pet, bool wifiOk, bool sdOk, uint8_t micLevel) {
    if (!ready || !_oled) return;

    _oled->startWrite();
    _oled->fillScreen(TFT_BLACK);
    _oled->setTextSize(1);
    _oled->setTextDatum(top_left);
    _oled->setTextColor(TFT_WHITE, TFT_BLACK);

    const char* modeTag = (pet.mode == 0) ? "JLY" : ((pet.mode == 1) ? "ORB" : "BLP");
    char topLine[32];
    snprintf(topLine, sizeof(topLine), "%s %s %s LV%d",
             modeTag, wifiOk ? "WF" : "--", sdOk ? "SD" : "--", pet.sizeLevel);
    _oled->drawString(topLine, 0, 1);
    _oled->drawFastHLine(0, 12, 128, TFT_WHITE);

    // Fullness bar (0..100%) or STUCK! alert
    _oled->drawString(pet.stuck ? "STCK" : "FULL", 0, 16);
    _oled->drawRect(28, 16, 98, 9, TFT_WHITE);
    int fullPct = constrain(pet.fullness, 0, 100);
    int fullFill = (94 * fullPct) / 100;
    if (fullFill > 0) {
      _oled->fillRect(30, 18, fullFill, 5, TFT_WHITE);
    }

    // Live INMP441 mic bar (0..100%)
    _oled->drawString("MIC ", 0, 30);
    _oled->drawRect(28, 30, 98, 9, TFT_WHITE);
    int micFill = (94 * constrain(int(micLevel), 0, 100)) / 100;
    if (micFill > 0) {
      _oled->fillRect(30, 32, micFill, 5, TFT_WHITE);
    }

    // Bottom status / AI reply (21 chars max at 6px width on 128px screen)
    String cap = pet.caption.length() > 0 ? pet.caption : "HoloCore V4 Ready";
    _oled->drawString(HoloText::forDisplay(cap, 21), 0, 44);
    _oled->drawString(HoloText::forDisplay(pet.aiReply, 21), 0, 55);
    _oled->endWrite();
  }

  void scanI2CBus() {
    if (!lgfx::i2c::isInitialized(0)) {
      lgfx::i2c::init(0, HoloPetPins::I2C_SDA, HoloPetPins::I2C_SCL);
    }
    Serial.printf("Scanning I2C_NUM_0 (SDA=%d, SCL=%d):\n", HoloPetPins::I2C_SDA, HoloPetPins::I2C_SCL);
    int found = 0;
    for (uint8_t addr = 0x03; addr <= 0x77; addr++) {
      if (lgfx::i2c::beginTransaction(0, addr, 400000).has_value()) {
        uint8_t dummy = 0;
        auto res = lgfx::i2c::writeBytes(0, &dummy, 0);
        lgfx::i2c::endTransaction(0);
        if (res.has_value()) {
          Serial.printf("  - Found I2C device at 0x%02X\n", addr);
          found++;
        }
      } else {
        lgfx::i2c::endTransaction(0);
      }
    }
    if (found == 0) {
      Serial.println("  (No I2C devices found)");
    }
  }

  ~HoloOledHud() {
    delete _oled;
    _oled = nullptr;
  }

private:
  LGFX_HoloOLED* _oled = nullptr;
};
