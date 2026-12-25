#pragma once
#include <Arduino.h>
#include <LovyanGFX.hpp>
#include "vi_text.h"

class LGFX_HoloPet : public lgfx::LGFX_Device {
  lgfx::Panel_ST7789 _panel_instance;
  lgfx::Bus_SPI      _bus_instance;
  lgfx::Light_PWM    _light_instance;

public:
  LGFX_HoloPet(int sclk, int mosi, int dc, int cs, int rst, int blk) {
    {
      auto cfg = _bus_instance.config();
      cfg.spi_host = SPI2_HOST;
      cfg.spi_mode = 3;
      cfg.freq_write = 40000000;
      cfg.pin_sclk = sclk;
      cfg.pin_mosi = mosi;
      cfg.pin_miso = -1;
      cfg.pin_dc   = dc;
      _bus_instance.config(cfg);
      _panel_instance.setBus(&_bus_instance);
    }
    {
      auto cfg = _panel_instance.config();
      cfg.pin_cs = cs;
      cfg.pin_rst = rst;
      cfg.panel_width = 240;
      cfg.panel_height = 320;
      cfg.offset_x = 0;
      cfg.offset_y = 0;
      cfg.invert = true;
      // Rotation 5 mirrors X horizontally in 320x240 landscape for 45-deg Pepper's Ghost prism (+ optional Fresnel)!
      _panel_instance.config(cfg);
    }
    {
      auto cfg = _light_instance.config();
      cfg.pin_bl = blk;
      cfg.pwm_channel = 0;
      _light_instance.config(cfg);
      _panel_instance.setLight(&_light_instance);
    }
    setPanel(&_panel_instance);
  }
};

struct PetEngine {
  int sizeLevel = 1;      // 1..5
  int fullness = 20;      // 0..130
  bool stuck = false;
  bool mirrorForPrism = true;
  uint8_t mode = 0;       // 0=Jellyfish, 1=HoloCore Orb, 2=Tomi+Matrix
  float fishX = 160.0f;
  float fishVx = 2.0f;
  float phase = 0.0f;
  String caption = "";
  String aiReply = "HoloCore V4 ready!";

  void applyFeed() {
    if (stuck) {
      caption = "*squeak* too big";
      return;
    }
    fullness = min(130, fullness + 26);
    recompute();
    caption = stuck ? "*squeak* too big" : "*chomp*";
  }

  void applyTouch() {
    if (stuck) {
      fullness = max(55, fullness - 45);
      recompute();
      caption = "phew";
    } else {
      caption = "<3";
    }
  }

  void cycleMode() {
    mode = (mode + 1) % 3;
    caption = mode == 0 ? "3D Jellyfish" : (mode == 1 ? "AI HoloCore" : "Tomi Matrix");
  }

  void tick() {
    phase += 0.12f;
    if (!stuck) {
      fishX += fishVx;
      if (fishX > 265.0f) { fishX = 265.0f; fishVx = -fabsf(fishVx); }
      if (fishX < 55.0f)  { fishX = 55.0f;  fishVx =  fabsf(fishVx); }
    } else {
      fishX = 160.0f;
    }
  }

  void recompute() {
    if (fullness >= 100)      { sizeLevel = 5; stuck = true; }
    else if (fullness >= 75)  { sizeLevel = 4; stuck = false; }
    else if (fullness >= 50)  { sizeLevel = 3; stuck = false; }
    else if (fullness >= 28)  { sizeLevel = 2; stuck = false; }
    else                      { sizeLevel = 1; stuck = false; }
  }

  const char* sprite() const {
    if (stuck) return "><(((@>";
    if (fishVx >= 0) {
      switch (sizeLevel) {
        case 1: return "><(((o>";
        case 2: return "><((((o>";
        case 3: return "><(((((o>";
        default: return "><((((O>";
      }
    }
    switch (sizeLevel) {
      case 1: return "<o)))><";
      case 2: return "<o))))><";
      case 3: return "<o)))))><";
      default: return "<O))))><";
    }
  }

  void renderJellyfish(lgfx::LovyanGFX& tft) {
    int cx = 160;
    int cy = 94 + int(sinf(phase) * 9.0f);
    int rx = 46 + int(sinf(phase * 1.3f) * 6.0f);
    int ry = 30 - int(sinf(phase * 1.3f) * 4.0f);

    // Translucent bell dome rings scaled for 2.0" 320x240 widescreen prism
    tft.drawEllipse(cx, cy, rx, ry, TFT_CYAN);
    tft.drawEllipse(cx, cy - 4, max(16, rx - 12), max(10, ry - 9), 0x05DF);
    tft.fillCircle(cx, cy - 5, 9, 0x07FF);

    // 9 sinusoidal glowing tentacles
    for (int t = -4; t <= 4; t++) {
      int bx = cx + t * 10;
      int by = cy + ry - 4;
      for (int s = 0; s < 5; s++) {
        int nx = bx + int(sinf(phase * 1.6f + s * 0.7f + t) * 8.0f);
        int ny = by + (s + 1) * 14;
        uint16_t col = (s % 2 == 0) ? 0x07FF : 0xF81F;
        tft.drawLine(bx, by, nx, ny, col);
        bx = nx;
        by = ny;
      }
    }
  }

  void renderHoloCoreOrb(lgfx::LovyanGFX& tft) {
    int cx = 160, cy = 116;
    float a = phase * 0.8f;
    // Rotating 3D wireframe decagon/dodecahedron projection
    int px[10], py[10];
    for (int i = 0; i < 10; i++) {
      float th = a + i * 0.6283185f;
      px[i] = cx + int(cosf(th) * 64.0f);
      py[i] = cy + int(sinf(th) * 64.0f * (0.65f + 0.3f * sinf(phase * 0.5f)));
    }
    for (int i = 0; i < 10; i++) {
      int n = (i + 1) % 10;
      tft.drawLine(px[i], py[i], px[n], py[n], TFT_CYAN);
      tft.drawLine(px[i], py[i], cx, cy, 0x0418);
    }
    int pulseR = 18 + int(fabsf(sinf(phase * 1.8f)) * 12.0f);
    tft.drawCircle(cx, cy, pulseR, 0x7FFF);
    tft.fillCircle(cx, cy, 11, 0x07FF);
  }

  void renderTomiMatrix(lgfx::LovyanGFX& tft) {
    // Falling Matrix glyphs around Tomi Fish (8 columns across 320px width)
    tft.setTextSize(1);
    tft.setTextColor(0x05E0, TFT_BLACK);
    for (int c = 0; c < 8; c++) {
      int gx = 24 + c * 38;
      int gy = (int(phase * 22.0f) + c * 41) % 180 + 24;
      tft.drawString(c % 2 == 0 ? "01" : "10", gx, gy);
    }

    // Seaweed at bottom
    tft.drawLine(50, 238, 54 + int(sinf(phase) * 5), 208, TFT_CYAN);
    tft.drawLine(270, 238, 266 - int(sinf(phase) * 5), 210, TFT_CYAN);

    // Fish sprite
    int y = 120 + int(sinf(phase) * (stuck ? 2.0f : 7.0f));
    tft.setTextDatum(middle_center);
    tft.setTextColor(stuck ? TFT_RED : TFT_CYAN, TFT_BLACK);
    tft.setTextSize(1 + sizeLevel / 2);
    tft.drawString(sprite(), int(fishX), y);
  }

  // Draws one complete frame onto any LovyanGFX target (off-screen sprite or the panel itself).
  void drawFrame(lgfx::LovyanGFX& tft) {
    tft.fillScreen(TFT_BLACK);
    tft.setTextDatum(middle_center);

    if (mode == 0) {
      renderJellyfish(tft);
    } else if (mode == 1) {
      renderHoloCoreOrb(tft);
    } else {
      renderTomiMatrix(tft);
    }

    tft.setTextSize(1);
    tft.setTextColor(TFT_WHITE, TFT_BLACK);
    if (caption.length() > 0) {
      tft.drawString(HoloText::forDisplay(caption, 36), 160, 20);
    }
    tft.setTextColor(TFT_SKYBLUE, TFT_BLACK);
    tft.drawString(HoloText::forDisplay(aiReply, 44), 160, 218);
  }

  void render(LGFX_HoloPet& tft) {
    // Rotation 5 mirrors X for the prism. It only changes when the mirror is toggled.
    const int8_t rotation = mirrorForPrism ? 5 : 1;
    if (rotation != _rotation) {
      tft.setRotation(rotation);
      _rotation = rotation;
    }

    // Clearing and redrawing the panel directly shows every frame half-drawn (visible flicker).
    // The frame is composed off-screen and sent in one transfer instead. 320x240 RGB565 needs
    // 150 KB, so the buffer lives in PSRAM; without PSRAM the old direct drawing is kept.
    if (!_frameTried) {
      _frameTried = true;
      if (psramFound()) {
        _frame = new lgfx::LGFX_Sprite(&tft);
        _frame->setPsram(true);
        _frame->setColorDepth(16);
        if (_frame->createSprite(320, 240) == nullptr) {
          delete _frame;
          _frame = nullptr;
        }
      }
    }

    if (_frame) {
      drawFrame(*_frame);
      // Returns once the transfer is finished (the library waits in its outermost endWrite),
      // so the next frame may redraw the buffer straight away.
      _frame->pushSprite(&tft, 0, 0);
    } else {
      drawFrame(tft);
    }
  }

  bool usesFrameBuffer() const { return _frame != nullptr; }

private:
  lgfx::LGFX_Sprite* _frame = nullptr;
  bool _frameTried = false;
  int8_t _rotation = -1;
};
