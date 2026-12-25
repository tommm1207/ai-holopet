#pragma once

// Pinout synchronized with the 2-layer main PCB (hardware/pcb/build_pro_pcb.py): 62 parts + 3 M3 holes,
// I2C pull-ups R14/R15, supply monitor R12/R13/C16 on GPIO3.
namespace HoloPetPins {
  // Screen #1: 2.0" IPS TFT ST7789 320x240 Landscape (SPI2_HOST - J2, 33R damping on SCLK)
  constexpr int TFT_SCLK = 9;
  constexpr int TFT_MOSI = 10;
  constexpr int TFT_RST  = 11;
  constexpr int TFT_DC   = 12;
  constexpr int TFT_CS   = 14;
  constexpr int TFT_BLK  = 21;

  // Sensors, Touch, Button & Screen #2 I2C OLED HUD (J5/J8/J9/D1/SW1)
  constexpr int HALL_SENSE = 1;   // Hall switch on J5, open-drain active-LOW, powered from 3.3 V
                                  // (an A3144 is specified for 4.5 V and up - use a 3.3 V-rated part)
  constexpr int LED_STATUS = 2;   // Status LED (active-LOW)
  constexpr int BOOT_BTN   = 0;   // SW1 physical tactile button (active-LOW)
  constexpr int TOUCH_PAD  = 5;   // Capacitive touch pin (J9)
  constexpr int I2C_SDA    = 6;   // I2C Expansion & OLED SDA (J8)
  constexpr int I2C_SCL    = 7;   // I2C Expansion & OLED SCL (J8)
  // Supply monitor: VSYS (battery, or USB minus a diode drop) through R12/R13 = 100k/100k, so the
  // pin sees VSYS / 2. ADC1_CH2 keeps working while Wi-Fi is on. Taken after the power switch.
  constexpr int BAT_SENSE  = 3;
  constexpr uint8_t OLED_I2C_ADDR     = 0x3C;
  constexpr uint8_t OLED_I2C_ADDR_ALT = 0x3D;

  // MicroSD Card Reader (SPI HSPI - J7)
  constexpr int SD_CS   = 15;
  constexpr int SD_MOSI = 16;
  constexpr int SD_CLK  = 17;
  constexpr int SD_MISO = 18;

  // Spare AUX GPIO Expansion Header (J11) + 4x Perimeter Halo SK6812MINI LEDs (GPIO4)
  constexpr int HALO_LED_PIN   = 4;
  constexpr int HALO_LED_COUNT = 4;
  constexpr int AUX_IO4  = 4;
  constexpr int AUX_IO8  = 8;
  constexpr int AUX_IO13 = 13;
  constexpr int AUX_IO47 = 47;

  // INMP441 I2S Microphone (ESP32-S3 right edge facing J3)
  constexpr int MIC_SCK = 42;
  constexpr int MIC_WS  = 41;
  constexpr int MIC_SD  = 40;

  // MAX98357A I2S Speaker Amplifier (ESP32-S3 right/bottom edge facing J4)
  constexpr int SPK_BCLK = 38;
  constexpr int SPK_LRC  = 39;
  constexpr int SPK_DIN  = 48;
}
