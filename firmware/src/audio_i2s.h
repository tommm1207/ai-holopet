#pragma once
#include <Arduino.h>
#include <math.h>
#include <driver/i2s.h>
#include "pinout.h"

namespace HoloPetAudio {
  inline void initSpeaker() {
    i2s_config_t cfg = {};
    cfg.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_TX);
    cfg.sample_rate = 16000;
    cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
    cfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
    cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
    cfg.dma_buf_count = 6;
    cfg.dma_buf_len = 256;
    // Send silence when the TX buffer runs dry. Without this the driver keeps replaying
    // the last DMA buffers (~96 ms) after every tone or reply until the next sound.
    cfg.tx_desc_auto_clear = true;

    i2s_pin_config_t pins = {};
    pins.bck_io_num = HoloPetPins::SPK_BCLK;
    pins.ws_io_num = HoloPetPins::SPK_LRC;
    pins.data_out_num = HoloPetPins::SPK_DIN;
    pins.data_in_num = I2S_PIN_NO_CHANGE;

    i2s_driver_install(I2S_NUM_0, &cfg, 0, nullptr);
    i2s_set_pin(I2S_NUM_0, &pins);
  }

  inline void initMic() {
    i2s_config_t cfg = {};
    cfg.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_RX);
    cfg.sample_rate = 16000;
    cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
    cfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
    cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
    cfg.dma_buf_count = 6;
    cfg.dma_buf_len = 256;

    i2s_pin_config_t pins = {};
    pins.bck_io_num = HoloPetPins::MIC_SCK;
    pins.ws_io_num = HoloPetPins::MIC_WS;
    pins.data_out_num = I2S_PIN_NO_CHANGE;
    pins.data_in_num = HoloPetPins::MIC_SD;

    i2s_driver_install(I2S_NUM_1, &cfg, 0, nullptr);
    i2s_set_pin(I2S_NUM_1, &pins);
  }

  inline void playTone(float freqHz, uint16_t durationMs, float amplitude = 0.16f) {
    constexpr int kRate = 16000;
    constexpr int kChunk = 64;
    int totalSamples = (kRate * int(durationMs)) / 1000;
    int16_t buf[kChunk];
    float phase = 0.0f;
    const float phaseInc = (2.0f * 3.14159265f * freqHz) / float(kRate);
    const float peak = 32767.0f * constrain(amplitude, 0.0f, 0.9f);

    int done = 0;
    while (done < totalSamples) {
      int n = min(kChunk, totalSamples - done);
      for (int i = 0; i < n; i++) {
        // Quick fade-in/out over 32 samples avoids speaker click/pop
        float env = 1.0f;
        int idx = done + i;
        if (idx < 32) env = float(idx) / 32.0f;
        else if (totalSamples - idx < 32) env = float(totalSamples - idx) / 32.0f;
        buf[i] = int16_t(sinf(phase) * peak * env);
        phase += phaseInc;
        if (phase > 6.2831853f) phase -= 6.2831853f;
      }
      size_t written = 0;
      i2s_write(I2S_NUM_0, buf, size_t(n) * sizeof(int16_t), &written, pdMS_TO_TICKS(20));
      done += n;
    }

    // 10 ms zero-fill tail prevents speaker pop when DMA finishes
    int16_t zeros[kChunk] = {};
    size_t written = 0;
    for (int z = 0; z < 3; z++) {
      i2s_write(I2S_NUM_0, zeros, sizeof(zeros), &written, pdMS_TO_TICKS(10));
    }
  }

  inline void playBootChime() {
    playTone(523.25f, 70, 0.14f);
    playTone(783.99f, 90, 0.14f);
  }

  inline void playInteractBeep(bool happy = true) {
    playTone(happy ? 660.0f : 440.0f, 45, 0.14f);
  }

  inline uint8_t readMicLevel() {
    static float smoothed = 0.0f;
    int32_t samples[64];
    size_t bytesRead = 0;
    if (i2s_read(I2S_NUM_1, samples, sizeof(samples), &bytesRead, pdMS_TO_TICKS(2)) == ESP_OK && bytesRead >= sizeof(int32_t)) {
      size_t count = bytesRead / sizeof(int32_t);
      uint64_t sum = 0;
      for (size_t i = 0; i < count; i++) {
        int32_t v = samples[i] >> 14;
        sum += uint32_t(v < 0 ? -v : v);
      }
      float meanAmp = float(sum) / float(count);
      float pct = constrain((meanAmp / 1800.0f) * 100.0f, 0.0f, 100.0f);
      smoothed = smoothed * 0.65f + pct * 0.35f;
    } else {
      smoothed *= 0.85f;
    }
    return uint8_t(constrain(int(smoothed + 0.5f), 0, 100));
  }

  inline size_t capturePcm16(int16_t* dst, size_t maxSamples, uint32_t timeoutMs = 40) {
    if (!dst || maxSamples == 0) return 0;
    int32_t rawBuf[64];
    size_t captured = 0;
    while (captured < maxSamples) {
      size_t want = min(size_t(64), maxSamples - captured);
      size_t bytesRead = 0;
      if (i2s_read(I2S_NUM_1, rawBuf, want * sizeof(int32_t), &bytesRead, pdMS_TO_TICKS(timeoutMs)) != ESP_OK ||
          bytesRead < sizeof(int32_t)) {
        break;
      }
      size_t got = bytesRead / sizeof(int32_t);
      for (size_t i = 0; i < got; i++) {
        int32_t sample = rawBuf[i] >> 14;
        dst[captured++] = static_cast<int16_t>(constrain(sample, -32768L, 32767L));
      }
    }
    return captured;
  }

  inline size_t captureUntilSilence(
      int16_t* dst,
      size_t maxSamples,
      uint32_t minMs = 600,
      uint32_t silenceMs = 700,
      uint16_t silenceThresh = 220,
      uint32_t noSpeechMs = 3000) {
    if (!dst || maxSamples == 0) return 0;
    const size_t minSamples = (16000UL * minMs) / 1000UL;
    const size_t maxSilentSamples = (16000UL * silenceMs) / 1000UL;
    const size_t noSpeechSamples = (16000UL * noSpeechMs) / 1000UL;
    int32_t rawBuf[64];
    size_t captured = 0;
    size_t silentRun = 0;
    bool speechSeen = false;

    while (captured < maxSamples) {
      size_t want = min(size_t(64), maxSamples - captured);
      size_t bytesRead = 0;
      if (i2s_read(I2S_NUM_1, rawBuf, want * sizeof(int32_t), &bytesRead, pdMS_TO_TICKS(40)) != ESP_OK ||
          bytesRead < sizeof(int32_t)) {
        break;
      }
      size_t got = bytesRead / sizeof(int32_t);
      uint64_t chunkAbs = 0;
      for (size_t i = 0; i < got; i++) {
        int32_t sample = rawBuf[i] >> 14;
        int16_t clamped = static_cast<int16_t>(constrain(sample, -32768L, 32767L));
        dst[captured++] = clamped;
        chunkAbs += uint32_t(clamped < 0 ? -clamped : clamped);
      }
      uint32_t meanAbs = got > 0 ? uint32_t(chunkAbs / got) : 0;
      if (meanAbs >= silenceThresh) {
        speechSeen = true;
        silentRun = 0;
      } else {
        silentRun += got;
      }
      if (captured >= minSamples && speechSeen && silentRun >= maxSilentSamples) {
        break;
      }
      // Nobody started talking: stop here instead of filling a buffer that can now hold several seconds.
      if (!speechSeen && captured >= noSpeechSamples) {
        break;
      }
    }
    return captured;
  }

  inline void playPcm16Chunk(const int16_t* src, size_t sampleCount, float gain = 0.90f) {
    if (!src || sampleCount == 0) return;
    constexpr size_t kChunk = 128;
    int16_t outBuf[kChunk];
    size_t offset = 0;
    while (offset < sampleCount) {
      size_t n = min(kChunk, sampleCount - offset);
      for (size_t i = 0; i < n; i++) {
        int32_t scaled = int32_t(float(src[offset + i]) * gain);
        outBuf[i] = static_cast<int16_t>(constrain(scaled, -32768L, 32767L));
      }
      size_t written = 0;
      i2s_write(I2S_NUM_0, outBuf, n * sizeof(int16_t), &written, pdMS_TO_TICKS(40));
      offset += n;
    }
  }

  inline void flushSpeakerTail() {
    int16_t zeros[64] = {};
    size_t written = 0;
    for (int z = 0; z < 3; z++) {
      i2s_write(I2S_NUM_0, zeros, sizeof(zeros), &written, pdMS_TO_TICKS(10));
    }
  }

  // Speaker clock for clips that are not 16 kHz; callers restore 16000 afterwards.
  inline void setSpeakerSampleRate(uint32_t rate) {
    i2s_set_sample_rates(I2S_NUM_0, rate);
  }

  // Incremental RIFF/WAVE header reader for streamed audio.
  // Feed it bytes as they arrive; once inData() is true, the bytes it did not consume are PCM.
  // It walks the chunk list instead of assuming a 44-byte header, because encoders add
  // chunks before "data" (ffmpeg writes a LIST chunk, giving a 78-byte header).
  struct WavHeaderParser {
    uint16_t audioFormat = 1;      // 1 = integer PCM
    uint16_t channels = 1;
    uint32_t sampleRate = 16000;
    uint16_t bitsPerSample = 16;
    uint32_t dataBytes = 0;        // 0 or 0xFFFFFFFF = length unknown (streamed encoder output)

    bool inData() const { return _state == kData; }
    bool failed() const { return _state == kBad; }
    bool playable() const {
      return audioFormat == 1 && bitsPerSample == 16 && channels >= 1 && channels <= 2 &&
             sampleRate >= 8000 && sampleRate <= 48000;
    }

    // Consumes header bytes from p[0..n) and returns how many were used.
    size_t consume(const uint8_t* p, size_t n) {
      size_t i = 0;
      while (i < n && _state != kData && _state != kBad) {
        const uint8_t b = p[i++];
        switch (_state) {
          case kRiff:
            _buf[_have++] = b;
            if (_have == 12) {
              _have = 0;
              _state = (memcmp(_buf, "RIFF", 4) == 0 && memcmp(_buf + 8, "WAVE", 4) == 0) ? kChunkHeader : kBad;
            }
            break;
          case kChunkHeader:
            _buf[_have++] = b;
            if (_have == 8) {
              _have = 0;
              const uint32_t size = le32(_buf + 4);
              if (memcmp(_buf, "data", 4) == 0) {
                dataBytes = size;
                _state = kData;
              } else {
                _skip = size + (size & 1u);          // chunks are padded to an even length
                _isFmt = (memcmp(_buf, "fmt ", 4) == 0);
                if (_skip > 0) _state = kChunkBody;  // an empty chunk is followed directly by the next header
              }
            }
            break;
          case kChunkBody:
            if (_isFmt && _have < 16) {
              _buf[_have++] = b;
              if (_have == 16) {
                audioFormat = uint16_t(_buf[0] | (_buf[1] << 8));
                channels = uint16_t(_buf[2] | (_buf[3] << 8));
                sampleRate = le32(_buf + 4);
                bitsPerSample = uint16_t(_buf[14] | (_buf[15] << 8));
              }
            }
            if (--_skip == 0) {
              _have = 0;
              _state = kChunkHeader;
            }
            break;
          default:
            break;
        }
      }
      return i;
    }

  private:
    enum State : uint8_t { kRiff, kChunkHeader, kChunkBody, kData, kBad };
    static uint32_t le32(const uint8_t* q) {
      return uint32_t(q[0]) | (uint32_t(q[1]) << 8) | (uint32_t(q[2]) << 16) | (uint32_t(q[3]) << 24);
    }
    State _state = kRiff;
    uint8_t _buf[16] = {};
    uint8_t _have = 0;
    uint32_t _skip = 0;
    bool _isFmt = false;
  };

  inline void playPcm16(const int16_t* src, size_t sampleCount, float gain = 0.85f) {
    if (!src || sampleCount == 0) return;
    constexpr size_t kChunk = 128;
    int16_t outBuf[kChunk];
    size_t offset = 0;
    while (offset < sampleCount) {
      size_t n = min(kChunk, sampleCount - offset);
      for (size_t i = 0; i < n; i++) {
        float env = gain;
        size_t idx = offset + i;
        if (idx < 32) env *= float(idx) / 32.0f;
        else if (sampleCount - idx < 32) env *= float(sampleCount - idx) / 32.0f;
        int32_t scaled = int32_t(float(src[idx]) * env);
        outBuf[i] = static_cast<int16_t>(constrain(scaled, -32768L, 32767L));
      }
      size_t written = 0;
      i2s_write(I2S_NUM_0, outBuf, n * sizeof(int16_t), &written, pdMS_TO_TICKS(40));
      offset += n;
    }
    int16_t zeros[64] = {};
    size_t written = 0;
    for (int z = 0; z < 3; z++) {
      i2s_write(I2S_NUM_0, zeros, sizeof(zeros), &written, pdMS_TO_TICKS(10));
    }
  }
}
