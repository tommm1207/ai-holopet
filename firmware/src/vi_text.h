#pragma once
#include <Arduino.h>

// Text helpers shared by the TFT (pet_engine.h) and the OLED HUD (oled_hud.h).
//
// None of the fonts bundled with the installed LovyanGFX carries the Vietnamese alphabet
// (134 accented letters; the best bundled font, efontJA, has 35 of them), so text is folded
// to plain ASCII before it is drawn: "Chào bạn, mình là Tomi" -> "Chao ban, minh la Tomi".
// Decoding and truncation stay UTF-8 safe, so a Vietnamese-capable font can replace the fold
// later by changing forDisplay() only.
namespace HoloText {

  // Decodes the UTF-8 sequence at s[i] and advances i past it.
  // Malformed or cut-off input yields U+FFFD and consumes a single byte.
  inline uint32_t nextCodepoint(const char* s, size_t len, size_t& i) {
    const uint8_t b0 = uint8_t(s[i++]);
    if (b0 < 0x80) return b0;
    uint8_t need;
    uint32_t cp;
    if ((b0 & 0xE0) == 0xC0)      { need = 1; cp = b0 & 0x1F; }
    else if ((b0 & 0xF0) == 0xE0) { need = 2; cp = b0 & 0x0F; }
    else if ((b0 & 0xF8) == 0xF0) { need = 3; cp = b0 & 0x07; }
    else return 0xFFFD;
    if (i + need > len) return 0xFFFD;
    for (uint8_t k = 0; k < need; k++) {
      const uint8_t b = uint8_t(s[i + k]);
      if ((b & 0xC0) != 0x80) return 0xFFFD;
      cp = (cp << 6) | (b & 0x3F);
    }
    i += need;
    return cp;
  }

  // Keeps at most maxChars characters and never cuts a multi-byte sequence in half
  // (String::substring() counts bytes, so it can leave a broken tail).
  inline String utf8Truncate(const String& in, size_t maxChars) {
    const char* s = in.c_str();
    const size_t len = in.length();
    size_t i = 0;
    size_t chars = 0;
    while (i < len && chars < maxChars) {
      nextCodepoint(s, len, i);
      chars++;
    }
    return i >= len ? in : in.substring(0, i);
  }

  // ASCII stand-in for one code point. 0 means "draw nothing".
  inline char foldCodepoint(uint32_t cp) {
    // Base letters for U+00C0..U+017F (Latin-1 letters + Latin Extended-A), generated from Unicode NFD.
    static const char kLatin[] =
      "AAAAAAACEEEEIIIIDNOOOOOxOUUUUYTsaaaaaaaceeeeiiiidnooooo/ouuuuyty"
      "AaAaAaCcCcCcCcDdDdEeEeEeEeEeGgGgGgGgHhHhIiIiIiIiIiIiJjKkkLlLlLlL"
      "lLlNnNnNnnNnOoOoOoOoRrRrRrSsSsSsSsTtTtTtUuUuUuUuUuUuWwYyYZzZzZzs";
    if (cp < 0x80) {
      if (cp == '\n' || cp == '\r' || cp == '\t') return ' ';
      return (cp < 0x20 || cp == 0x7F) ? 0 : char(cp);  // other control codes draw nothing
    }
    if (cp == 0xA0) return ' ';
    if (cp < 0xC0) return 0;                        // Latin-1 signs (degree, copyright, ...)
    if (cp < 0x180) return kLatin[cp - 0xC0];
    if (cp == 0x1A0) return 'O';                    // O with horn
    if (cp == 0x1A1) return 'o';
    if (cp == 0x1AF) return 'U';                    // U with horn
    if (cp == 0x1B0) return 'u';
    if (cp >= 0x300 && cp < 0x370) return 0;        // combining marks of decomposed text
    if (cp >= 0x1EA0 && cp <= 0x1EF9) {             // Vietnamese block: even = upper case, odd = lower case
      const char base = cp <= 0x1EB7 ? 'A' : cp <= 0x1EC7 ? 'E' : cp <= 0x1ECB ? 'I'
                      : cp <= 0x1EE3 ? 'O' : cp <= 0x1EF1 ? 'U' : 'Y';
      return (cp & 1) ? char(base + 32) : base;
    }
    switch (cp) {
      case 0x2018: case 0x2019: return '\'';
      case 0x201C: case 0x201D: return '"';
      case 0x2010: case 0x2011: case 0x2012: case 0x2013: case 0x2014: return '-';
      case 0x2022: return '*';
      default: break;
    }
    if (cp < 0x2000) return '?';                    // other scripts: show that something is unreadable
    return 0;                                       // emoji, symbols, joiners
  }

  // Folds UTF-8 text to printable ASCII (Vietnamese letters lose their marks, runs of spaces collapse).
  inline String foldToAscii(const String& in) {
    const char* s = in.c_str();
    const size_t len = in.length();
    String out;
    out.reserve(len);
    size_t i = 0;
    while (i < len) {
      const uint32_t cp = nextCodepoint(s, len, i);
      if (cp == 0x2026) {                           // horizontal ellipsis
        out += "...";
        continue;
      }
      const char c = foldCodepoint(cp);
      if (c == 0) continue;
      if (c == ' ' && (out.length() == 0 || out[out.length() - 1] == ' ')) continue;
      out += c;
    }
    return out;
  }

  // Text ready for drawString(): folded for the bundled fonts and cut to maxChars.
  inline String forDisplay(const String& in, size_t maxChars) {
    String out = utf8Truncate(foldToAscii(in), maxChars);
    out.trim();  // a cut can end on a space, which would push centred text off centre
    return out;
  }
}
