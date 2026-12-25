#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <WebSocketsClient.h>
#include <ArduinoJson.h>
#include "pet_engine.h"
#include "usb_hid_ctrl.h"
#include "audio_i2s.h"

class HoloPetAIClient {
public:
  WebSocketsClient ws;

  // Set by sendVoiceWav(): the server dropped a hands-free clip because it had no wake word.
  // That is the normal outcome of background noise, so callers keep the screen as it was.
  bool lastVoiceQuietIgnore = false;

  void begin(const char* ssid, const char* pass, const char* host, uint16_t port, PetEngine* pet, UsbHidController* hid) {
    _pet = pet;
    _hid = hid;
    _host = host ? host : "";
    _port = port;
    WiFi.begin(ssid, pass);
    _connectWs();
    ws.onEvent([this](WStype_t type, uint8_t* payload, size_t len) {
      if (type == WStype_CONNECTED) {
        _lastWsConnectedMs = millis();
      } else if (type == WStype_TEXT && _pet) {
        _lastWsConnectedMs = millis();
        JsonDocument doc;
        if (!deserializeJson(doc, payload, len)) {
          if (!doc["mode"].isNull()) {
            _pet->mode = uint8_t(doc["mode"].as<int>() % 3);
          }
          String cmd = doc["pc_cmd"] | (doc["cmd"] | "");
          _runPcCmd(cmd, _jsonText(doc["turn_id"]), "PC: ");
          JsonObject st = doc["state"];
          if (!st.isNull()) {
            _pet->sizeLevel = st["size_level"] | _pet->sizeLevel;
            _pet->fullness = st["fullness"] | _pet->fullness;
            _pet->stuck = st["stuck"] | _pet->stuck;
            if (!st["mode"].isNull()) {
              _pet->mode = uint8_t(st["mode"].as<int>() % 3);
            }
            if (!st["last_caption"].isNull()) {
              _pet->caption = st["last_caption"].as<String>();
            }
            if (!st["last_reply"].isNull()) {
              _pet->aiReply = st["last_reply"].as<String>();
            }
          }
          _showPendingFailure();
        }
      }
    });
    ws.setReconnectInterval(kWsRetryFastMs);
  }

  void setApiToken(const char* token) {
    String nextTok = token ? String(token) : "";
    nextTok.trim();
    if (nextTok != _apiToken) {
      _apiToken = nextTok;
      if (_host.length() > 0) _connectWs();
    }
  }

  void setRemoteRelay(const char* relayUrl, const char* relayToken) {
    _relayUrl = relayUrl ? String(relayUrl) : "";
    _relayUrl.trim();
    _relayToken = relayToken ? String(relayToken) : "";
    _relayToken.trim();
  }

  void loop() {
    bool wifiUp = (WiFi.status() == WL_CONNECTED);
    // A reconnect attempt blocks for the TCP connect timeout whenever the PC is unreachable,
    // so it is skipped while Wi-Fi is down and spaced out once the PC looks asleep.
    if (wifiUp || ws.isConnected()) ws.loop();
    unsigned long now = millis();
    if (ws.isConnected()) {
      _lastWsConnectedMs = now;
      if (_wsSlowRetry) {
        _wsSlowRetry = false;
        ws.setReconnectInterval(kWsRetryFastMs);
      }
      if (_relayOpen) {
        _relayOpen = false;
        _relayTls.stop();  // PC is back: release the idle TLS session to the relay
      }
      return;
    }
    if (!_wsSlowRetry && now - _lastWsConnectedMs > 10000) {
      _wsSlowRetry = true;
      ws.setReconnectInterval(kWsRetrySlowMs);
    }
    // When Wi-Fi is online but local PC WS is offline >10s (PC asleep/off),
    // poll Cloudflare Worker relay every 5s for remote wake / HID commands.
    if (_relayUrl.length() > 0 && wifiUp) {
      if (now - _lastWsConnectedMs > 10000 && now - _lastRelayPollMs > 5000) {
        _lastRelayPollMs = now;
        pollRemoteRelayOnce();
      }
    }
  }

  void sendEvent(const char* eventType, const char* message = "") {
    if (!ws.isConnected()) return;
    JsonDocument doc;
    doc["type"] = eventType;
    if (message && message[0] != '\0') doc["message"] = message;
    String out;
    serializeJson(doc, out);
    ws.sendTXT(out);
  }

  void sendModeSync(uint8_t mode) {
    uint8_t safeMode = mode % 3;
    if (ws.isConnected()) {
      JsonDocument doc;
      doc["type"] = "mode";
      doc["mode"] = safeMode;
      String out;
      serializeJson(doc, out);
      ws.sendTXT(out);
      return;
    }
    if (WiFi.status() != WL_CONNECTED || _host.length() == 0) return;

    HTTPClient http;
    WiFiClientSecure tls;
    String url = _httpBase() + "/event";
    if (!_beginHttp(http, tls, url)) return;
    // Best-effort sync: do not stall the animation for long when the PC is off.
    http.setConnectTimeout(kQuickConnectTimeoutMs);
    http.setTimeout(3000);
    http.addHeader("Content-Type", "application/json");
    if (_apiToken.length() > 0) {
      http.addHeader("Authorization", "Bearer " + _apiToken);
    }
    JsonDocument req;
    req["type"] = "mode";
    req["mode"] = safeMode;
    String body;
    serializeJson(req, body);
    http.POST(body);
    http.end();
  }

  void sendChatText(const String& message) {
    if (ws.isConnected()) {
      sendEvent("chat", message.c_str());
      return;
    }
    if (WiFi.status() != WL_CONNECTED || _host.length() == 0) return;

    HTTPClient http;
    WiFiClientSecure tls;
    String url = _httpBase() + "/api/agent/chat";
    if (!_beginHttp(http, tls, url)) return;
    http.setConnectTimeout(kConnectTimeoutMs);
    http.setTimeout(30000);  // the server answers within its <25 s budget
    http.addHeader("Content-Type", "application/json");
    if (_apiToken.length() > 0) {
      http.addHeader("Authorization", "Bearer " + _apiToken);
    }
    JsonDocument req;
    req["message"] = message;
    req["source"] = "esp32_cli";
    String body;
    serializeJson(req, body);
    int code = http.POST(body);
    if (code == 200) {
      JsonDocument resp;
      if (!deserializeJson(resp, http.getString()) && _pet) {
        if (!resp["reply"].isNull()) _pet->aiReply = resp["reply"].as<String>();
        if (!resp["caption"].isNull()) _pet->caption = resp["caption"].as<String>();
        _runPcCmd(_jsonText(resp["pc_cmd"]), _jsonText(resp["turn_id"]), "PC: ");
      }
    }
    http.end();
  }

  // Uploads the clip and plays the spoken reply. Returns true when Tomi answered.
  // Otherwise pet->caption says why (server unreachable, HTTP error, voice lock, ...),
  // except for the quiet hands-free case flagged by lastVoiceQuietIgnore.
  bool sendVoiceWav(const int16_t* pcm, size_t sampleCount, uint32_t sampleRate = 16000, bool requireWake = false) {
    lastVoiceQuietIgnore = false;
    if (!pcm || sampleCount == 0 || WiFi.status() != WL_CONNECTED || _host.length() == 0) {
      return false;
    }
    uint32_t dataSize = uint32_t(sampleCount * sizeof(int16_t));
    uint32_t totalSize = 44 + dataSize;
    uint8_t* wav = static_cast<uint8_t*>(ps_malloc(totalSize));
    if (!wav) wav = static_cast<uint8_t*>(malloc(totalSize));
    if (!wav) return false;

    uint32_t byteRate = sampleRate * 2;
    uint32_t chunkSize = 36 + dataSize;
    memcpy(wav, "RIFF", 4);
    memcpy(wav + 4, &chunkSize, 4);
    memcpy(wav + 8, "WAVEfmt ", 8);
    uint32_t subchunk1 = 16;
    uint16_t audioFmt = 1;
    uint16_t channels = 1;
    uint16_t blockAlign = 2;
    uint16_t bitsPerSample = 16;
    memcpy(wav + 16, &subchunk1, 4);
    memcpy(wav + 20, &audioFmt, 2);
    memcpy(wav + 22, &channels, 2);
    memcpy(wav + 24, &sampleRate, 4);
    memcpy(wav + 28, &byteRate, 4);
    memcpy(wav + 32, &blockAlign, 2);
    memcpy(wav + 34, &bitsPerSample, 2);
    memcpy(wav + 36, "data", 4);
    memcpy(wav + 40, &dataSize, 4);
    memcpy(wav + 44, pcm, dataSize);

    HTTPClient http;
    WiFiClientSecure tls;
    String url = _httpBase() + "/api/voice/chat?include_tts=true&esp32_stream=true&require_wake=" + String(requireWake ? "true" : "false");
    bool ok = false;
    String audioUrl = "";
    if (_beginHttp(http, tls, url)) {
      http.setConnectTimeout(kConnectTimeoutMs);
      http.setTimeout(30000);
      http.addHeader("Content-Type", "audio/wav");
      if (_apiToken.length() > 0) {
        http.addHeader("Authorization", "Bearer " + _apiToken);
      }
      int code = http.POST(wav, totalSize);
      if (code == 200) {
        JsonDocument resp;
        if (!deserializeJson(resp, http.getString())) {
          bool ignored = resp["ignored"] | false;
          if (ignored) {
            String reason = _jsonText(resp["reason"]);
            if (requireWake && reason == "no_wake_word") {
              lastVoiceQuietIgnore = true;
            } else if (_pet) {
              _pet->caption = "Skip: " + _ignoreReasonText(reason);
            }
          } else if (_pet) {
            ok = resp["ok"] | false;
            if (!resp["reply"].isNull()) _pet->aiReply = resp["reply"].as<String>();
            if (!resp["mode"].isNull()) _pet->mode = uint8_t(resp["mode"].as<int>() % 3);
            String heard = _jsonText(resp["transcript"]);
            if (ok) {
              // Show what was heard; a PC command (below) replaces it with its own status.
              _pet->caption = heard.length() > 0 ? ("> " + heard) : String("");
            } else {
              _pet->caption = "Voice: not understood";  // no transcript; the reply line carries the server's reason
            }
            _runPcCmd(_jsonText(resp["pc_cmd"]), _jsonText(resp["turn_id"]), "PC: ");
            if (!resp["audio_url"].isNull()) {
              audioUrl = resp["audio_url"].as<String>();
            }
          }
        } else if (_pet) {
          _pet->caption = "Voice: bad reply";
        }
      } else if (_pet) {
        if (code == HTTPC_ERROR_READ_TIMEOUT) _pet->caption = "Voice: server timeout";
        else if (code < 0) _pet->caption = "Voice: server offline";
        else if (code == 401 || code == 403) _pet->caption = "Voice: token rejected";
        else _pet->caption = "Voice: HTTP " + String(code);
      }
      http.end();
    }
    free(wav);
    if (ok && audioUrl.length() > 0) {
      _streamAndPlayWav(audioUrl);
    }
    return ok;
  }

private:
  static constexpr unsigned long kWsRetryFastMs = 3000;
  static constexpr unsigned long kWsRetrySlowMs = 15000;   // PC asleep/off: one blocked attempt per 15 s
  static constexpr int32_t kConnectTimeoutMs = 3000;
  static constexpr int32_t kQuickConnectTimeoutMs = 1500;
  static constexpr uint8_t kTurnMemory = 4;
  static constexpr unsigned long kFailCaptionHoldMs = 4000;

  // JSON value as text; "" when missing or null (numeric ids work as well as strings).
  template <typename T>
  static String _jsonText(const T& v) {
    if (v.isNull()) return String();
    return v.template as<String>();
  }

  // Runs a PC command once per server turn. A turn reaches the device twice (HTTP reply and
  // WebSocket broadcast both carry pc_cmd), so a turn_id that was already executed is skipped;
  // otherwise toggles such as play_pause or mute would undo themselves.
  // The last few ids are kept because another client's turn can arrive between the two copies.
  // Messages without turn_id (older server) run as before.
  // `cmd` may hold several commands in order, e.g. "vol_down,lock"; if some fail, only those are shown.
  bool _runPcCmd(const String& cmd, const String& turnId, const char* tag) {
    if (cmd.length() == 0 || !_hid) return false;
    if (turnId.length() > 0) {
      for (uint8_t i = 0; i < kTurnMemory; i++) {
        if (_doneTurnIds[i] == turnId) return false;
      }
      _doneTurnIds[_doneTurnNext] = turnId;
      _doneTurnNext = uint8_t((_doneTurnNext + 1) % kTurnMemory);
    }
    String failed;
    int from = 0;
    while (from < int(cmd.length())) {
      int comma = cmd.indexOf(',', from);
      if (comma < 0) comma = cmd.length();
      String one = cmd.substring(from, comma);
      if (from > 0) delay(120);  // let Windows finish the previous key
      if (!_hid->execPcCmd(one)) {
        if (failed.length() > 0) failed += ',';
        failed += one;
      }
      from = comma + 1;
    }
    bool ok = failed.length() == 0;
    String status = String(tag) + (ok ? cmd : failed + " FAILED");
    if (_pet) _pet->caption = status;
    if (ok) {
      _failCaption = "";
    } else {
      // The server announces the command as done ("PC: <cmd>") in the state update that follows
      // within milliseconds; _showPendingFailure() keeps the truth on screen for a few seconds.
      _failCaption = status;
      _failCaptionMs = millis();
      Serial.printf("PC command '%s' was NOT delivered (no awake USB host / no wake path).\n", failed.c_str());
    }
    return ok;
  }

  void _showPendingFailure() {
    if (_failCaption.length() == 0) return;
    if (millis() - _failCaptionMs < kFailCaptionHoldMs) {
      if (_pet) _pet->caption = _failCaption;
    } else {
      _failCaption = "";
    }
  }

  static String _ignoreReasonText(const String& reason) {
    if (reason == "no_wake_word") return "no wake word";
    if (reason == "speaker_mismatch") return "voice not recognized";
    if (reason == "voice_profile_not_enrolled") return "no voice profile yet";
    if (reason == "speaker_neural_model_unavailable") return "voice model missing";
    if (reason == "speaker_audio_required") return "voice check needs audio";
    if (reason == "speaker_profile_backend_mismatch") return "re-enroll voice profile";
    String text = reason.length() > 0 ? reason : String("ignored");
    text.replace('_', ' ');
    return text;
  }

  void pollRemoteRelayOnce() {
    String url = _relayUrl + "/esp32/poll";
    bool started = false;
    if (url.startsWith("https://")) {
      // Prototype DIY TLS without bundled root CA; pin CA cert for production deployments.
      _relayTls.setInsecure();
      started = _relayHttp.begin(_relayTls, url);
    } else {
      started = _relayHttp.begin(url);
    }
    if (!started) return;
    // Keep-alive: the TLS session is reused between polls, so only the first poll pays for a
    // handshake (which freezes the animation for about a second each time otherwise).
    _relayOpen = true;
    _relayHttp.setReuse(true);
    _relayHttp.setConnectTimeout(kConnectTimeoutMs);
    _relayHttp.setTimeout(2500);
    if (_relayToken.length() > 0) {
      _relayHttp.addHeader("Authorization", "Bearer " + _relayToken);
    }
    int code = _relayHttp.GET();
    if (code == 200) {
      JsonDocument doc;
      if (!deserializeJson(doc, _relayHttp.getString())) {
        String cmd = doc["pc_cmd"] | "";
        _runPcCmd(cmd, _jsonText(doc["turn_id"]), "RELAY: ");
      }
    }
    _relayHttp.end();
  }

  bool _useSsl() const {
    return _port == 443;
  }

  String _httpBase() const {
    String scheme = _useSsl() ? "https://" : "http://";
    String portPart = (_port == 443 || _port == 80) ? "" : (":" + String(_port));
    return scheme + _host + portPart;
  }

  void _connectWs() {
    if (_useSsl()) {
      ws.beginSSL(_host.c_str(), _port, "/ws");
    } else {
      ws.begin(_host.c_str(), _port, "/ws");
    }
    // The library adds "Origin: file://" by default; this is a device, not a web page.
    ws.setExtraHeaders("");
    // The token travels in a header instead of "?token=", so it stays out of the server's
    // access log. begin() clears the header, hence it is set after every (re)begin.
    if (_apiToken.length() > 0) {
      String auth = "Bearer " + _apiToken;
      ws.setAuthorization(auth.c_str());
    }
  }

  bool _beginHttp(HTTPClient& http, WiFiClientSecure& tls, const String& url) {
    if (url.startsWith("https://")) {
      tls.setInsecure();
      return http.begin(tls, url);
    }
    return http.begin(url);
  }

  bool _streamAndPlayWav(const String& audioPath) {
    if (audioPath.length() == 0 || WiFi.status() != WL_CONNECTED) return false;
    HTTPClient http;
    WiFiClientSecure tls;
    String url = audioPath.startsWith("http") ? audioPath : (_httpBase() + audioPath);
    if (!_beginHttp(http, tls, url)) return false;
    http.setConnectTimeout(kConnectTimeoutMs);
    http.setTimeout(10000);
    if (_apiToken.length() > 0) {
      http.addHeader("Authorization", "Bearer " + _apiToken);
    }
    int code = http.GET();
    bool played = false;
    if (code == 200) {
      WiFiClient* stream = http.getStreamPtr();
      int remaining = http.getSize();
      uint8_t rawBuf[512];
      int16_t pcmBuf[256];
      HoloPetAudio::WavHeaderParser wav;
      bool formatChecked = false;
      bool rateChanged = false;
      bool pcmBounded = false;   // the data chunk states its length
      uint32_t pcmLeft = 0;      // bytes of it still to play
      uint16_t channel = 0;
      bool hasOdd = false;
      uint8_t oddByte = 0;
      unsigned long lastDataMs = millis();

      while (http.connected() && (remaining > 0 || remaining == -1)) {
        size_t avail = stream ? stream->available() : 0;
        if (avail > 0) {
          size_t toRead = avail > sizeof(rawBuf) ? sizeof(rawBuf) : avail;
          int n = stream->readBytes(rawBuf, toRead);
          if (n <= 0) break;
          lastDataMs = millis();
          if (remaining > 0) remaining -= n;

          // Walk the RIFF chunks until "data"; whatever the parser leaves is audio.
          size_t start = wav.inData() ? 0 : wav.consume(rawBuf, size_t(n));
          if (wav.failed()) break;      // not a WAV stream
          if (!wav.inData()) continue;  // header continues in the next read
          if (!formatChecked) {
            formatChecked = true;
            if (!wav.playable()) break; // only 16-bit integer PCM can go to the amplifier
            pcmBounded = (wav.dataBytes != 0 && wav.dataBytes != 0xFFFFFFFFu);
            pcmLeft = wav.dataBytes;
            if (wav.sampleRate != 16000) {
              HoloPetAudio::setSpeakerSampleRate(wav.sampleRate);
              rateChanged = true;
            }
          }
          size_t end = size_t(n);
          if (pcmBounded) {
            if (end - start > pcmLeft) end = start + pcmLeft;  // chunks after "data" are not audio
            pcmLeft -= uint32_t(end - start);
          }

          size_t sampleIdx = 0;
          for (size_t i = start; i < end; i++) {
            if (!hasOdd) {
              oddByte = rawBuf[i];
              hasOdd = true;
            } else {
              int16_t sample = static_cast<int16_t>(uint16_t(oddByte) | (uint16_t(rawBuf[i]) << 8));
              hasOdd = false;
              if (channel == 0) pcmBuf[sampleIdx++] = sample;  // mono amplifier: first channel only
              if (++channel >= wav.channels) channel = 0;
            }
          }
          if (sampleIdx > 0) {
            HoloPetAudio::playPcm16Chunk(pcmBuf, sampleIdx, 0.90f);
            played = true;
          }
          if (pcmBounded && pcmLeft == 0) break;
        } else {
          if (millis() - lastDataMs > 1200) break;
          delay(2);
        }
      }
      HoloPetAudio::flushSpeakerTail();
      if (rateChanged) {
        // Up to 6 x 256 queued frames still have to play at the clip's own rate.
        delay(1536000UL / wav.sampleRate + 20);
        HoloPetAudio::setSpeakerSampleRate(16000);
      }
    }
    http.end();
    return played;
  }

  PetEngine* _pet = nullptr;
  UsbHidController* _hid = nullptr;
  String _host = "";
  uint16_t _port = 8765;
  String _apiToken = "";
  String _relayUrl = "";
  String _relayToken = "";
  String _doneTurnIds[kTurnMemory];
  uint8_t _doneTurnNext = 0;
  String _failCaption = "";
  unsigned long _failCaptionMs = 0;
  WiFiClientSecure _relayTls;
  HTTPClient _relayHttp;
  bool _relayOpen = false;
  bool _wsSlowRetry = false;
  unsigned long _lastWsConnectedMs = 0;
  unsigned long _lastRelayPollMs = 0;
};
