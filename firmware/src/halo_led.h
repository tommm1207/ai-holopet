#pragma once
#include <Arduino.h>
#include "esp32-hal-rmt.h"
#include "pinout.h"

class HaloRingLed {
  rmt_obj_t* _rmt = nullptr;
  rmt_data_t _tx[HoloPetPins::HALO_LED_COUNT * 24];
  unsigned long _lastPushMs = 0;

  void encodeColor(int idx, uint8_t r, uint8_t g, uint8_t b) {
    // SK6812MINI / WS2812B expects GRB bit order MSB-first at ~100ns tick
    const uint8_t bytes[3] = {g, r, b};
    int base = idx * 24;
    for (int bi = 0; bi < 3; bi++) {
      uint8_t v = bytes[bi];
      for (int bit = 7; bit >= 0; bit--) {
        bool one = (v >> bit) & 0x01;
        _tx[base].level0 = 1;
        _tx[base].duration0 = one ? 8 : 4;
        _tx[base].level1 = 0;
        _tx[base].duration1 = one ? 5 : 9;
        base++;
      }
    }
  }

public:
  bool begin() {
    _rmt = rmtInit(HoloPetPins::HALO_LED_PIN, RMT_TX_MODE, RMT_MEM_128);
    if (_rmt == nullptr) return false;
    rmtSetTick(_rmt, 100.0f);
    setSolid(0, 180, 235);
    return true;
  }

  void setSolid(uint8_t r, uint8_t g, uint8_t b) {
    if (!_rmt) return;
    for (int i = 0; i < HoloPetPins::HALO_LED_COUNT; i++) {
      encodeColor(i, r, g, b);
    }
    rmtWrite(_rmt, _tx, HoloPetPins::HALO_LED_COUNT * 24);
  }

  void update(bool stuck, uint8_t mode, float phase) {
    unsigned long now = millis();
    if (!_rmt || (now - _lastPushMs < 33)) return;
    _lastPushMs = now;

    if (stuck) {
      uint8_t pulse = static_cast<uint8_t>(90 + 140 * fabsf(sinf(phase * 2.2f)));
      setSolid(pulse, 18, 28);
      return;
    }

    float wave = 0.55f + 0.45f * sinf(phase * 0.9f);
    if (mode == 0) {
      // Cyan HoloCore breathing
      setSolid(static_cast<uint8_t>(10 * wave), static_cast<uint8_t>(185 * wave), static_cast<uint8_t>(240 * wave));
    } else if (mode == 1) {
      // Ice-blue + Sunset-Orange accent pulse
      for (int i = 0; i < HoloPetPins::HALO_LED_COUNT; i++) {
        if (i % 2 == 0) encodeColor(i, 12, static_cast<uint8_t>(185 * wave), static_cast<uint8_t>(245 * wave));
        else            encodeColor(i, static_cast<uint8_t>(240 * wave), static_cast<uint8_t>(95 * wave), 15);
      }
      rmtWrite(_rmt, _tx, HoloPetPins::HALO_LED_COUNT * 24);
    } else {
      // Matrix emerald shimmer
      setSolid(15, static_cast<uint8_t>(210 * wave), static_cast<uint8_t>(110 * wave));
    }
  }
};
