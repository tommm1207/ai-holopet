#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

// secrets.h may define WOL_TARGET_MAC. It has to be seen before the default below,
// otherwise the all-zero placeholder wins and Wake-on-LAN silently never sends.
#if __has_include("secrets.h")
#include "secrets.h"
#endif

#if CONFIG_TINYUSB_HID_ENABLED
#include "USB.h"
#include "USBHIDKeyboard.h"
#include "USBHIDConsumerControl.h"
#include "USBHIDSystemControl.h"
#include "tusb.h"
#endif

// Optional target MAC bytes for Wake-on-LAN magic packet over UDP port 9.
#ifndef WOL_TARGET_MAC
#define WOL_TARGET_MAC {0x00, 0x00, 0x00, 0x00, 0x00, 0x00}
#endif

class UsbHidController {
public:
#if CONFIG_TINYUSB_HID_ENABLED
  USBHIDKeyboard keyboard;
  USBHIDConsumerControl consumer;
  USBHIDSystemControl sysctrl;
#endif
  bool initialized = false;
  bool remoteWakeAdvertised = false;  // the running USB descriptor carries the remote-wakeup attribute
  bool lastWakeUsb = false;           // last "wake": a USB path was issued
  bool lastWakeWol = false;           // last "wake": a Wake-on-LAN packet left the radio

  UsbHidController() {
#if CONFIG_TINYUSB_HID_ENABLED
    // A sleeping host accepts resume signalling only from a device whose configuration descriptor
    // declares remote wakeup, and the descriptor is fixed once USB starts. With
    // ARDUINO_USB_CDC_ON_BOOT=1 the core starts USB in app_main(), i.e. before setup(), so the
    // attribute is requested here: the controller is a global object and its constructor runs
    // earlier still. begin() reads back whether the request took effect.
    USB.usbAttributes(TUSB_DESC_CONFIG_ATT_SELF_POWERED | TUSB_DESC_CONFIG_ATT_REMOTE_WAKEUP);
#endif
  }

  void begin() {
#if CONFIG_TINYUSB_HID_ENABLED
    if (initialized) return;
    keyboard.begin();
    consumer.begin();
    sysctrl.begin();
    USB.begin();
    remoteWakeAdvertised = (USB.usbAttributes() & TUSB_DESC_CONFIG_ATT_REMOTE_WAKEUP) != 0;
    initialized = true;
#endif
  }

  bool wolConfigured() const {
    const uint8_t mac[6] = WOL_TARGET_MAC;
    for (int i = 0; i < 6; i++) {
      if (mac[i] != 0) return true;
    }
    return false;
  }

  // True when a host has configured the device and the bus is awake, i.e. HID reports can be delivered.
  bool usbHostActive() const {
#if CONFIG_TINYUSB_HID_ENABLED
    return initialized && tud_mounted() && !tud_suspended();
#else
    return false;
#endif
  }

  // True when the host is asleep with the bus suspended (the only state remote wakeup applies to).
  bool usbHostSuspended() const {
#if CONFIG_TINYUSB_HID_ENABLED
    return initialized && tud_mounted() && tud_suspended();
#else
    return false;
#endif
  }

  // Returns true only when a magic packet was actually handed to the network stack.
  bool sendWakeOnLan() {
    const uint8_t mac[6] = WOL_TARGET_MAC;
    if (!wolConfigured() || WiFi.status() != WL_CONNECTED) return false;

    uint8_t pkt[102];
    memset(pkt, 0xFF, 6);
    for (int i = 0; i < 16; i++) {
      memcpy(&pkt[6 + i * 6], mac, 6);
    }
    // Limited broadcast plus the subnet's directed broadcast (some access points drop the former).
    const IPAddress targets[2] = {IPAddress(255, 255, 255, 255), WiFi.broadcastIP()};
    bool sent = false;
    WiFiUDP udp;
    for (const IPAddress& target : targets) {
      if (!udp.beginPacket(target, 9)) continue;
      udp.write(pkt, sizeof(pkt));
      if (udp.endPacket()) sent = true;
    }
    return sent;
  }

  // Wakes the PC. Returns true only if at least one wake path was really issued:
  //  - USB remote wakeup: the bus is suspended and the host armed this device for wake
  //    (Windows: Device Manager > keyboard > Power Management > "Allow this device to wake the computer"),
  //  - a key event to a host that is already awake (turns the display back on), or
  //  - a Wake-on-LAN packet (needs WOL_TARGET_MAC in secrets.h and Wi-Fi).
  bool wakeHost() {
    bool usbOk = false;
#if CONFIG_TINYUSB_HID_ENABLED
    if (!initialized) begin();
    if (tud_mounted()) {
      if (tud_suspended()) {
        // HID reports cannot travel on a suspended bus; resume signalling is the only way in.
        // TinyUSB refuses (returns false) unless the host armed this device for wake.
        usbOk = tud_remote_wakeup();
        if (usbOk) {
          // Once the host has resumed the bus, one key event tells it a person is there,
          // so the display comes on and the PC does not drop back to sleep.
          const unsigned long t0 = millis();
          while (tud_suspended() && millis() - t0 < 1500) delay(20);
          if (!tud_suspended()) {
            delay(150);
            tapWakeKey();
          }
        }
      } else {
        sysctrl.press(SYSTEM_CONTROL_WAKE_HOST);
        delay(60);
        sysctrl.release();
        delay(80);
        tapWakeKey();
        usbOk = true;
      }
    }
#endif
    bool wolOk = sendWakeOnLan();
    lastWakeUsb = usbOk;
    lastWakeWol = wolOk;
    return usbOk || wolOk;
  }

#if CONFIG_TINYUSB_HID_ENABLED
  // A lone Ctrl turns the display back on without typing into the focused window
  // (the old space key could press a focused button; repeated Shift triggers Sticky Keys).
  void tapWakeKey() {
    keyboard.press(KEY_LEFT_CTRL);
    delay(40);
    keyboard.releaseAll();
  }
#endif

  // Returns true when the command was recognised and could be delivered.
  bool execPcCmd(const String& cmd) {
    String c = cmd;
    c.trim();
    c.toLowerCase();

    if (c == "wake") return wakeHost();

#if CONFIG_TINYUSB_HID_ENABLED
    if (!initialized) begin();
    if (c != "lock" && c != "sleep" && c != "play_pause" && c != "vol_up" && c != "vol_down" && c != "mute") {
      return false;
    }
    if (!usbHostActive()) return false;  // no PC on the USB port, or it is asleep
    if (c == "lock") {
      keyboard.press(KEY_LEFT_GUI);
      keyboard.press('l');
      delay(80);
      keyboard.releaseAll();
    } else if (c == "sleep") {
      sysctrl.press(SYSTEM_CONTROL_STANDBY);
      delay(60);
      sysctrl.release();
    } else if (c == "play_pause") {
      consumer.press(CONSUMER_CONTROL_PLAY_PAUSE);
      delay(50);
      consumer.release();
    } else if (c == "vol_up") {
      consumer.press(CONSUMER_CONTROL_VOLUME_INCREMENT);
      delay(40);
      consumer.release();
    } else if (c == "vol_down") {
      consumer.press(CONSUMER_CONTROL_VOLUME_DECREMENT);
      delay(40);
      consumer.release();
    } else {
      consumer.press(CONSUMER_CONTROL_MUTE);
      delay(50);
      consumer.release();
    }
    return true;
#else
    return false;
#endif
  }
};
