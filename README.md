# AI HoloCore (Tomi) — Dual-Screen Holographic Desk AI Companion

Compact **12-Face Regular Dodecahedron** desk AI companion (**Tomi**) built around an **ESP32-S3-WROOM-1-N16R8** on a **2-layer Flat-Bottom Upright Chamfered-Pentagon PCB** (73.2 × 69.8 mm, `R=41mm`, `R_cut=36.6mm`, `1.8mm` fillets; **62 BOM components + 3 M3 mounting holes = 65 KiCad footprints**) with two small 2-layer wing boards (**USB-C**, **MicroSD SPI**), a **Hidden Bottom-Up M2.5 Enclosure (`3× M2.5 × 12` screws, `18°` orange tactile latching power button, `44×35mm` `103040` LiPo tray with a hold-down cover, translucent halo belt)**, **Native USB HID Laptop Wake/Control + Wake-on-LAN**, **3-Mode `2.0"` IPS `320×240` + `0.96"` OLED Dual-Screen Hologram Display**, **Neural `sherpa-onnx` CAM++ Voice Enrollment / Speaker Verification**, and a **Runner + Multi-Provider AI Backend (<25s end-to-end budget)**.

> **Status: designed and simulated, not built yet.** The circuit boards, enclosure, firmware and server are complete as designs and pass their software checks (KiCad ERC/DRC, automated tests, firmware build). No physical device exists yet, so sound, battery life, temperature and frame rate have not been measured. See [Before ordering / first power-up](#before-ordering--first-power-up).

---

## Project Tour

A desk companion designed from the circuit up: schematic, 2-layer PCB, an enclosure for 3D printing, ESP32-S3 firmware, a Vietnamese voice/AI server, a browser simulator and a small language model trained for it.

| Enclosure | Main board and modules |
|---|---|
| ![Enclosure turning](docs/media/enclosure_spin.gif) | ![Main board with every module, turning](docs/media/board_modules_spin.gif) |

*Videos: [enclosure](docs/media/enclosure_spin.mp4) (filmed in SOLIDWORKS), [board](docs/media/board_modules_spin.mp4). The board pictures are computer renders of the CAD files, not photos: nothing has been built yet. The modules are laid out around the board for viewing; in the device they sit in the enclosure and are joined by wires.*

![Main board and modules, rendered from the CAD files](docs/media/board_modules.png)

| Parts only, board hidden | Web simulator |
|---|---|
| ![Parts without the board](docs/media/board_modules_no_board.png) | ![Web simulator](docs/media/web_studio.png) |

*3D models: ESP32-S3-WROOM-1 by [Espressif](https://github.com/espressif/kicad-libraries) (CC-BY-SA 4.0); 2.0" IPS, OLED, amplifier and microphone boards by [Adafruit](https://github.com/adafruit/Adafruit_CAD_Parts) (MIT); connectors and small parts from the KiCad library. The Adafruit boards stand in for the generic modules the enclosure is designed for: the OLED shown is 1.3" (planned: 0.96") and the microphone is an ICS-43434 (planned: INMP441). [Details](hardware/pcb/modules_3d/vendor/README.md).*

![Rear, layers and underside of the enclosure](hardware/cad/exports/holocore_enclosure_views.png)

### Tests

| Check | Result (25 Dec 2026) |
|---|---|
| Server, AI tools and training data (`pytest`) | 248 of 248 passed |
| KiCad ERC / DRC on the three boards | 0 errors, 0 unconnected |
| Real hardware | not built yet |

### Training Tomi's own model

Qwen2.5-1.5B with LoRA on hand-written Vietnamese conversations, scored on questions that are never trained on.

| Run | Exam score | Wrong actions |
|---|---|---|
| Original model | 28 of 91 | - |
| First training run | 78 of 91 | 11 |
| Second run, more sentences | 99 of 126 | 20 |
| Second run + server guard (`tool_guard.py`), estimated from recorded answers | 115 of 126 | 5 (limit: 3) |

The model is not in use yet: it still makes more wrong actions than the limit allows. Details in [Offline Model for Tomi](#offline-model-for-tomi-optional).

### Progress

- [x] Schematic, 2-layer main board, USB-C and MicroSD wing boards
- [x] Enclosure CAD with fit and assembly check
- [x] Firmware, AI server, web simulator
- [x] Dataset, exam and two training runs
- [ ] Bring wrong actions of the offline model under the limit
- [ ] Order the boards and buy the modules
- [ ] First power-up and measurements (with photos and video)
- [ ] Printed enclosure and final assembly

---

## Architecture Overview

| Domain | Stack & Tooling | Key Deliverables |
|---|---|---|
| **Schematic & BOM** | KiCad 10.0.8 CLI + `hardware/pcb/build_schematic.py` | `hardware/pcb/ai_holopet.kicad_sch` (62 BOM components + 3 M3 holes = 65 footprints), `bom.csv` with the LCSC code of every part, `erc_report.json` |
| **Pentagon 2-Layer PCB + Wings** | KiCad `pcbnew` + FreeRouting CLI 2.6.0 | `hardware/pcb/ai_holopet.kicad_pcb` (`F.Cu` signals + GND fill / `B.Cu` GND pour with some signal jumpers, stitched with GND vias), `hardware/pcb_sd_wing/tommm_sd_wing.kicad_pcb` (7 parts), `hardware/pcb_usbc_wing/tommm_usbc_wing.kicad_pcb` (3 parts). Each build stops with an error unless ERC, DRC, unconnected and schematic parity are all `0` |
| **Manufacturing & Excel** | KiCad Gerber/Drill/POS/STEP (`fab/`) + `hardware/build_shopping_excel_vn.py` | `fab/gerbers.zip` for all three boards, `hardware/pcb/fab/positions.csv`, populated PCBA STEP (`ai_holopet_pcba_full.STEP`), `hardware/Tommm_V4_Mua_Linh_Kien_Va_Dat_Gia_Cong_VN.xlsx` (part codes read from the three KiCad BOM files) |
| **12-Face Dodecahedron CAD** | CadQuery (OpenCASCADE B-Rep) | `holocore_shell.STEP/.STL`, `holocore_halo_ring.STEP/.STL` (translucent light belt), `holocore_battery_cover.STEP/.STL`, `holocore_accents.STEP/.STL` (including `18°` orange power push button), `holocore_base.STEP/.STL` (`44×35mm` `103040` LiPo tray, `3×` hidden bottom-up `M2.5` screw bosses), `holocore_mid_chassis.STEP/.STL`, `holocore_assembly.STEP`, `holocore_cad_preview.png`, `holocore_enclosure_views.png`. See [Enclosure and Assembly](#enclosure-and-assembly) |
| **Firmware (USB HID + Cloud TLS)** | ESP32-S3 (`Arduino`/PlatformIO, `ARDUINO_USB_MODE=0`, 16 MB flash + 8 MB octal PSRAM) | `USBHIDKeyboard`, `USBHIDConsumerControl`, `USBHIDSystemControl` with USB remote wakeup, `SD.h` on `HSPI` (`CS=15, MOSI=16, CLK=17, MISO=18`), I2C (`SDA=6, SCL=7`), supply monitor (`GPIO3`), flicker-free frame buffer in PSRAM, mode sync `/event`, Bearer auth + automatic HTTPS/WSS (`port 443`) |
| **AI Server, Voice Lock & Cloud** | FastAPI + WebSocket + `agy_runner` -> `claude_runner` -> `gemini` -> `groq` -> `cloudflare` -> `ollama` | `agent-server/app.py`, `agent-server/speaker_verify.py` (`/api/voice/enroll`, `/api/voice/verify`, `/api/voice/profile`, `SPEAKER_VERIFY_ENABLED`), `agent-server/scripts/download_speaker_model.py`, `AGY_TIMEOUT_S=9`, `CLAUDE_TIMEOUT_S=14`, `CHAT_BUDGET_S=25`, `agent-server/DEPLOY_CLOUD.md`, `agent-server/VOICE_VIENEU_SETUP.md`, `web-studio/` |

---

## Main Board at a Glance

- **Power:** USB-C wing (`J1`) → ferrite `FB1` (220 Ω @ 100 MHz, 2.2 A) → **TP4056** charger (~500 mA via `R6 = 2.4k`, `C15` 10 µF) and `D2`/`Q1` automatic USB/battery power path → power switch `J12` → **AP2112K-3.3** regulator.
- **Battery safety:** `Q2` (AO3401A) blocks a LiPo plugged in with reversed polarity on `J10`; the `+` pin is marked on the silkscreen. `R12/R13/C16` feed half of the supply voltage to `GPIO3`, and the firmware shows a warning below 3.55 V.
- **3.3 V delivery:** `C13` (100 nF) + `C14` (10 µF) sit at the module's 3V3 pin and are fed by a pre-routed 27.5 mm / 0.5 mm track straight from the regulator (the autorouter is not allowed to move it).
- **Connectors:** `J2` 2.0" IPS ST7789 (33 Ω series `R9` on SCLK), `J8` I2C / 0.96" OLED (+ `R14/R15` 4.7k pull-ups), `J3` INMP441 microphone (powered through `SW3`), `J4` MAX98357A + `J6` speaker, `J5` Hall sensor (3.3 V), `J9` touch pad, `J11` `EXP_AUX`, `J7` MicroSD wing (33 Ω series `R10` on CLK), `LED1..4` `SK6812MINI` halo.
- **`SW3`** is a 1-position SMD DIP switch that cuts the microphone supply (hardware privacy switch). It sits inside the enclosure, so it is a service switch set to ON during assembly; the user control is the slide switch hidden under the base (see [Enclosure and Assembly](#enclosure-and-assembly)).
- **Wing boards:** USB-C wing = receptacle + 100 nF + 6-pin JST; MicroSD wing = hinged socket (Molex 47219-2001 land pattern) + `R1..R3` 10k pull-ups + 100 nF + 10 µF + 6-pin JST.

---

## Enclosure and Assembly

Printed parts (`hardware/cad/exports`): `holocore_base` (dark), `holocore_battery_cover` (dark), `holocore_halo_ring` (translucent or natural filament, left unpainted), `holocore_mid_chassis`, `holocore_shell`, `holocore_accents`, `holocore_prism_cap`. `holocore_enclosure_views.png` shows the rear face, the stack and the underside.

- **Halo light path:** the halo is a translucent belt, 3.4 mm high, between base and shell (z = 23.0–26.4 mm). `LED1..4` shine into it through four light tabs that reach over the LEDs and through the open slit above the base lip. Four LEDs give four brighter zones; how even the ring looks can only be judged on a real print.
- **No extra openings on the visible faces:** base and shell are closed apart from what the design already had (USB-C and MicroSD ports, speaker holes, microphone hole, power button). The only addition is underneath: the recess for the microphone switch. The enclosure is not sealed and has no water rating; with these openings it tolerates at most a light splash from above. There are no vent slots: the electronics dissipate roughly 1–2.5 W (highest while charging with the halo at full brightness), which a closed shell of this size should carry with a rise of the order of 10 °C — an estimate to confirm by measurement on the first build. If it runs too warm, lower the charge current or halo brightness first; `HOLOPET_REAR_VENTS=1` rebuilds base and shell with 7 intake slots (63 mm²) and 10 exhaust slots (112 mm²) on the rear.
- **Battery hold-down:** the cell lies in the tray; the printed cover rests on the tray ribs 1 mm above a 10.2 mm cell (room for a foam strip), and its three collars end 0.15 mm under the board, so the screwed-down board keeps the cover in place. Lead route: window in the left tray rib → notch in the cover → across the cover → up through the open board corner beside `H1` → into `J10` from above (about 60 mm of lead).
- **M3 stack:** male-female M3 × 10 mm standoffs with a 6 mm stud. The stud passes the board and cuts its own thread in the Ø2.7 mm pilot hole of the printed boss (4.4 mm deep); the standoff body carries the mid-chassis feet at z = 32.2 mm.
- **Shell screws:** 3 × M2.5 × 12 from below, through base and belt into the shell pillars (about 6 mm of thread).
- **Microphone mute:** an SS12D00G4-type slide switch (body about 8.6 × 4.4 mm, 4 mm lever, 3 pins) sits in a pocket inside the base, behind the battery tray. Its lever points down into a 14 × 6 mm recess, 1.3 mm deep, under the base: the lever tip stays 0.6 mm above the table, nothing shows from the sides, and the marks `|` (on) and `o` (off) are engraved beside it. It switches the data line, so muted means the ESP32 receives no audio at all: middle pin → `J3` pin 5 (`MIC_SD`), outer pin on the `|` side → `SD` of the INMP441 module, outer pin on the `o` side → GND. The three wires (AWG 30) run up behind the battery cover and past the rear edge of the board. Check with a continuity tester which outer pin is connected in which lever position before soldering, and fix the switch in its pocket with a drop of glue. `SW3` on the board stays ON. `HOLOPET_MIC_SWITCH=0` builds a base without the pocket and recess.
- **`BOOT` / `RST`:** service buttons inside the enclosure. Flashing over USB needs neither (`ARDUINO_USB_MODE=0`, CDC on boot); they are only for recovering a board whose firmware no longer enumerates. With the shell taken off (3 screws), a straight 2 mm tool reaches both from the side, through the gap between the halo belt and the mid-chassis (checked in CAD).
- **Wing boards:** the USB-C and MicroSD boards sit in two U-shaped cradles that are part of the mid-chassis. Each board is slid in from its outer end until it meets the stop; the shell then closes the open end (the end of the USB-C board sits 0.5 mm deep in a pocket in the wall with 0.1 mm of play, the MicroSD board ends 0.85 mm short of the wall), so the boards need no screws and plug force is taken by the stop.
- **USB-C port:** the receptacle sits behind a 3 mm wall, so the port has a recess the size of a plug's overmould: 13.9 × 8.1 mm at the surface, narrowing to 13.2 × 7.4 mm at its floor 2.0 mm down (the largest overmould the connector standard allows is about 12.35 × 6.5 mm), with a dark accent frame around it. In the floor is a 9.6 × 3.4 mm opening for the plug's metal shell (at least 0.3 mm clear all round). The receptacle mouth is 1.0 mm behind the floor.
- **Microphone:** the 1.1 mm pin-hole is centred under the OLED visor, 5.4 mm below its edge. A 14 mm round INMP441 board does not fit beside the 27 mm OLED board on that facet, so it sits behind the OLED board plane, in a C-shaped wall, on a printed sound tube: 6.4 mm from the outer surface to the board. Put a 0.5 mm foam ring (Ø5 mm, Ø2 mm hole) between the end of the tube and the board so that the path is sealed, and fix the board with a drop of glue.

Assembly order checked in CAD (each part is moved straight into place without touching anything):

1. Base: press the microphone switch into its pocket, lay the battery in the tray, put the battery cover on.
2. Main board + 3 standoffs, then the halo belt (it cannot pass over the mid-chassis, so it goes on first).
3. Mid-chassis with the amplifier and the 2.0" IPS already on it; slide the two wing boards into their cradles and plug their cables.
4. Shell with speaker, OLED, microphone, Hall sensor and power switch already mounted in it: plug the cables, lower it straight down, fasten the 3 screws from below.

The shell check lowers the shell and everything mounted in it from 60 mm down to its seat in 0.25 mm steps and finds no contact; shifted 0.3 mm sideways in eight directions it still passes everything above the last 5 mm, where the corner pins centre it.

Nothing below can be checked in simulation.

1. **Re-run step 2** and order only from runs that report `0` for ERC, DRC, unconnected and parity on all three boards; upload the three `fab/gerbers.zip` files.
2. **Buy the parts the Excel sheet marks with a note**: `SK6812MINI` 3535 halo LEDs, a 220 Ω / ≥ 2 A ferrite for `FB1`, the 1-position SMD DIP switch for `SW3`, and a **hinged** MicroSD socket (a push-push socket has a different land pattern). For the enclosure: M2.5 × 12 screws, a 1 mm foam strip and the SS12D00G4 slide switch for the microphone.
3. **Hall sensor on `J5`**: use a part that works at 3.3 V (e.g. DRV5023, A3213, AH180). An A3144 needs 4.5 V or more and will not switch.
4. **LiPo on `J10`**: check that the red wire meets the `+` mark before plugging in (JST-PH leads are not wired the same way by every seller). `Q2` protects the board from a reversed pack, but the board will not run from it.
5. **Firmware**: copy `firmware/src/secrets.h.example` to `secrets.h` (Wi-Fi, server address, token, optional `WOL_TARGET_MAC`). The build targets the N16R8 module (16 MB flash, 8 MB PSRAM); without PSRAM the firmware falls back to direct drawing and 3 s voice clips.
6. **Serial `status` command** on the first boot should report a non-zero PSRAM size, `frame buffer=ON`, `remote wakeup advertised`, and a plausible `Supply:` voltage.
7. **USB wake**: in Windows Device Manager enable "Allow this device to wake the computer" for the HoloCore keyboard, and use a USB port that stays powered in sleep.
8. **Measure before trusting**: charge current and regulator temperature, speaker loudness/noise, halo LED colours, MicroSD mount, frame rate, battery life.
9. **Enclosure test print**: print the base, battery cover and halo belt first. Check the M3 stud in the Ø2.7 mm pilot holes, the belt on its lip, the microphone switch in its pocket (lever reachable with a fingernail, device still standing flat), the brightness and evenness of the halo through the belt, and the temperature inside the closed enclosure while charging. Then print the mid-chassis and shell: check that both wing boards slide into their cradles, that the shell goes down without force, and that a USB-C plug seats fully.

## Offline Model for Tomi (optional)

Without a network Tomi can answer through a small Qwen2.5 model in Ollama. `agent-server/training/` holds what is needed to train it. The first 1.5b training run (24 Dec 2026, 721 conversations) went from 28 to 78 of 91 exam questions, but 11 answers called a wrong or unwanted tool, so it is not in use. A second run with more sentences reached 99 of 126 with 20 wrong actions (on the first 91 questions: 81 right, 6 wrong). Most of those mistakes were about time and "don't", so `agent-server/tool_guard.py` now checks every tool call against the user's own words, for the fast matcher and for every LLM: it reads the reminder delay from the sentence and stops an action that the user forbids or wants later. Applied to the recorded answers of the second run this gives an estimated 115 of 126 with 5 wrong actions; the limit is 3, so the model is still not in use. Ollama is not installed on the development PC.

| File | Purpose |
|---|---|
| `tomi_data_commands.py`, `tomi_data_talk.py` | the hand-written Vietnamese sentences: edit these |
| `build_dataset.py` | builds `dataset_tomi_vi.jsonl`, `tools_tomi.json`, the exam file and `tomi_colab_upload.zip` from the sentences and from the server's own prompt and tools |
| `holdout_cases.py`, `tomi_eval.py` | 126 exam questions that are never trained on (91 from the first run, 35 added after it), and the scorer |
| `train_tomi_colab.ipynb`, `train_tomi_lora.py` | training on a Colab GPU, with the score of the original model before and of Tomi after |
| `Modelfile.tomi` | chat template and settings for Ollama |

1. Open `train_tomi_colab.ipynb` in Google Colab, choose a T4 GPU and run the cells from top to bottom; upload `tomi_colab_upload.zip` when asked. Use the result only if the `KẾT LUẬN` line of cell 3 says "dùng được": it must answer more questions than the original and call a wrong tool in at most 3% of them.
2. Install Ollama, unpack the downloaded `tomi-1.5b.zip` and run `ollama create tomi-1.5b -f Modelfile.tomi` in that folder.
3. Score it on the laptop: `.venv\Scripts\python.exe training\tomi_eval.py --model tomi-1.5b` (in `agent-server`). This also shows the real answer times.
4. Set `OLLAMA_MODEL=tomi-1.5b` in `agent-server/.env`.

After changing the system prompt or a tool in `agent_core.py`, run `build_dataset.py` again and train again; a test fails while the files are out of date. Choose the size by memory and licence: 1.5b (Apache 2.0) needs roughly 1.5 GB of free RAM, 3b roughly 3 GB, and Qwen2.5-3B is under a research licence that excludes commercial use. The memory figures are estimates.

## Known Open Items

- **Enclosure — USB-C insertion depth**: with the recess, a plug whose metal shell is 6.65 mm long goes 5.6 mm into the receptacle; full mating is about 6.2 mm. That is normally enough for contact, but it has to be tried with real cables. Closing the last 0.6 mm needs a USB-C wing board whose receptacle overhangs the board edge (on this board the edge is 0.5 mm in front of the receptacle mouth, and the wing board cannot move further out without fouling the corner socket when the shell is lowered).
- **Enclosure — MicroSD slot**: the socket on the wing board is the hinged type, so a card is loaded by opening its lid with the shell off; the slot in the shell does not work as a card slot.
- **Enclosure — module sizes are estimates**: the 8 × 8 mm latching power switch and the 2.0" IPS board are modelled from typical dimensions. Measure the parts you buy before printing the shell and the mid-chassis.
- **Enclosure — untested on a print**: halo brightness with four LEDs, the thread the M3 stud cuts in the Ø2.7 mm pilot, the fit and stiffness of the wing-board cradles under plug force, the microphone switch pocket, the microphone level through the sound tube, and the temperature inside the closed enclosure (it has no vents).
- **Wake word**: the "Ê Tomi" check runs on the server (hands-free mode uploads a clip when the microphone level rises); there is no on-device wake word.
- **Display text**: Vietnamese is shown without diacritics because no bundled font covers the alphabet.
- **3.3 V regulator**: a linear AP2112K (600 mA). A switching regulator would extend battery life; decide after measuring.
