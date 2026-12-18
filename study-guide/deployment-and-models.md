# Where the code runs, and which AI models to use

*Written 2026-11-19. This is an exploration guide, not a decision. Nothing has been installed or changed.*

The goal (from the project notes): **use AI (including an LLM agent) to make energy-saving decisions from room-sensor data, while the AI pipeline itself uses as little energy as possible.** The proposal's measurable target is a ≥30% energy cut of the *sensing + compute + radio* pipeline, compared with "always on".

That target shapes every choice below. A model that makes good decisions but costs more energy than it saves fails the goal.

---

## 1. The places code can run

You have four places that can run code, plus the laptop. Each one is good at a different job.

```
 ┌────────────────────────┐   BLE   ┌────────────────────────────────────────────┐
 │ Thingy:53 (nRF5340)    │ ──────▶ │ Raspberry Pi 5 (16 GB)                     │
 │ battery sensor node    │ ◀────── │                                            │
 │ • reads sensors        │ policy  │  CPU (4× Cortex-A76)        Hailo-10H NPU  │
 │ • decides: send or not │         │  • main "brain" service     (AI HAT+ 2)    │
 │ • tiny model (KB)      │         │  • rules, forecasts         • LLM / VLM    │
 └────────────────────────┘         │  • stores data              • vision       │
 ┌────────────────────────┐   BLE   │  • calls the LLM on events  • 8 GB own RAM │
 │ nRF5340 DK + PIR       │ ──────▶ │                                            │
 │ occupancy node (BOM)   │         └────────────────────────────────────────────┘
 └────────────────────────┘
        Laptop (RTX 4050): build firmware, train models, compile for Hailo. NOT part of the running system.
```

| Place | What it has | Good for | Not good for |
|---|---|---|---|
| **Thingy:53** app core | Cortex-M33 at 128 MHz, 1 MB flash, 512 KB RAM, battery | Reading sensors, deadband/threshold checks, tiny models (a few KB to ~100 KB) | Anything that needs history over days, or big models |
| **nRF5340 DK + PIR** | Same chip as the Thingy, on a dev board, PIR motion sensor | Occupancy events (someone entered/left) | — (it is a sensor node only) |
| **Pi 5 CPU** | 4 cores at 2.4 GHz, 16 GB RAM, Python, Linux | The **main program**: receives BLE data, stores it, runs rules and small forecasting models, decides when to call the LLM | Running an LLM fast (possible, but slow and power-hungry) |
| **Hailo-10H NPU** | 40 TOPS (INT4), 8 GB own memory, runs `.hef` models | LLMs, vision-language models, camera detection | Small models (waking the NPU costs more than running a tiny model on the CPU). Only **one** Hailo app at a time. |
| **Laptop** | RTX 4050 GPU, Windows + WSL | Development, training, compiling | Running in production. The proposal puts all runtime on Thingy + Pi. |

### So where does "the main code" go?

**The main code goes on the Pi 5 CPU, as one Python service.** It is the hub everything else talks to:

1. **BLE gateway:** connects to the Thingy and DK (`bleak` is already in `~/edge-venv`), receives readings, sends back new sampling settings.
2. **Data store:** writes readings to a small local database (SQLite or DuckDB) so the Pi keeps working without internet.
3. **Fast loop (every reading, no LLM):** rules + small models. Example: "room empty for 20 min → lower setpoint recommendation".
4. **Slow loop (only on events):** builds a short summary and asks the LLM on the Hailo what to do.
5. **Energy logger:** records how often each part ran, so we can calculate the KPIs (energy per room-day, per LLM call).

It runs as a `systemd` service so it starts on boot. The firmware on the Thingy is a separate C program (Zephyr), like the gyro firmware you already built.

---

## 2. Which models for which job

Think of it as **three layers**, from cheapest to most expensive. The rule is: *use the cheapest layer that can answer the question, and go up a layer only when it can't.*

### Layer 1: on the Thingy (decide "send or not")

Sending over BLE costs far more energy than computing a few numbers on the chip. So the biggest saving is usually **not sending**.

| Option | What it is | Size | Notes |
|---|---|---|---|
| **No model: deadband rule** (benchmark B2) | Send only if temp changed >0.2 °C or RH >2 %, on occupancy events, plus a 1 h heartbeat | ~0 | This is the bar every model must beat |
| **Dual prediction** (recommended to try first) | Thingy *and* Pi run the same tiny predictor. Thingy sends only when the real value differs from the prediction by more than a threshold. The Pi fills in the gaps with the same prediction | <1 KB | Very cheap. Can use a physics model (see Layer 2) as the predictor |
| **Tiny neural net via Edge Impulse** | Small dense or 1-D CNN, exported as C++ (TensorFlow Lite Micro / EON) | 5–100 KB | Officially supports Thingy:53. Good for occupancy from motion/light/sound or anomaly detection |
| **TensorFlow Lite Micro by hand** | Same kind of model, trained in PyTorch/Keras on the laptop, converted yourself | 5–100 KB | More control, more work |
| **Nordic Neuton models** | Nordic's automatic TinyML (bought Neuton.AI in 2025); models often <5 KB | <5 KB | Confirmed for nRF54. **Support for nRF5340 is unclear**: sources disagree. Check before planning on it |

### Layer 2: on the Pi CPU (forecasts and physics)

These are small models. They run on the CPU in milliseconds, so they should **not** use the Hailo.

| Option | What it is | Why it is interesting |
|---|---|---|
| **Persistence / seasonal-naive** | "Next hour = this hour" or "= same time yesterday" | Baseline. Every other model must beat it |
| **RC thermal model (grey-box)** | Physics: the room is a resistor (walls) + capacitor (thermal mass). A few parameters fitted from your temp data | This is the proposal's **physics prior**. Tiny, explainable, also usable on the Thingy |
| **Gradient boosting (LightGBM)** | Trees on features like hour, weekday, last values | Strong, fast, easy to explain |
| **Small GRU / TCN** | Small neural nets for sequences | Can be compressed and compared in the benchmark |
| **Physics + residual NN** | RC model predicts, a small net learns its error | Combines physics and data; matches proposal task T2 |
| **IBM Tiny Time Mixers (TTM)** | Pre-trained time-series model, <1 M parameters | "State-of-the-art reference" that is still edge-sized. Someone already tried it for HVAC (TTM4HVAC). Its uncertainty estimates are reported as poor |
| **Amazon Chronos-Bolt (tiny/mini)** | Pre-trained forecasting model, ~9–21 M parameters | Bigger reference model to compare against, zero-shot (no training needed) |

### Layer 3: on the Hailo-10H (the LLM agent)

The LLM is the "reasoning" part: it looks at a summary of the situation and picks an action, with an explanation a person can read.

**What runs on the Hailo-10H today** (Hailo's official table, current GenAI model zoo):

| Model | Size | Speed (tokens/s) | Time to first token | Note |
|---|---|---|---|---|
| Llama 3.2 1B Instruct | 1 B | 9.8 | 0.35 s | Fastest; weakest reasoning |
| Qwen2 1.5B Instruct | 1.5 B | 8.0 | 0.32 s | **Installed on your Pi now** |
| **Qwen2 1.5B Function-Calling** | 1.5 B | 7.0 | 0.40 s | Fine-tuned to call tools: fits the agent idea well |
| Qwen2.5 1.5B Instruct | 1.5 B | 7.3 | 0.37 s | General use |
| Qwen3 1.7B Instruct | 1.7 B | 4.7 | 0.62 s | Better reasoning, slower |
| Gemma 4 E2B Instruct | ~2 B effective | 5.5 | 0.55 s | Google, newer |
| Qwen3 4B Instruct 2507 | 4 B | 2.1 | 1.53 s | Best quality on the list; slow |
| Qwen2-VL / Qwen3-VL 2B, Qwen3-VL 4B | 2–4 B | 2.3–7.1 | 1–3.6 s | See images too (camera) |
| Whisper tiny → medium | 39–769 M | — | — | Speech to text; not needed for energy |

Important limits:
- **Context is only 2048 tokens** for every LLM above. You cannot give it raw sensor streams. The Pi must send a short summary (a few hundred tokens of JSON).
- **Your Pi has the older zoo (5.1.1)**, with only 5 models. The newer models (Qwen3, Gemma 4, the function-calling model) need an upgrade. On Hailo's forum someone reported that version 5.3.0 would not install on a Pi, so check before upgrading.
- hailo-ollama now supports **tool calling** (`tools` in `/api/chat`), but only if the model's template supports it.
- Speed is fine for decisions that happen a few times an hour. It is far too slow for a per-reading loop, and that is okay, because it should not be in that loop.

**Other LLM options to compare against** (benchmark B4/B5):
- **Same model on the Pi CPU** (llama.cpp, 16 GB RAM is enough for 4 B at 4-bit). Slower, but it shows how much energy the Hailo saves.
- **A cloud LLM** (e.g. Claude) as a *quality upper bound* only: how good can decisions get? It costs radio energy and needs internet, so it is a reference, not the deployed system. It can also act as a "teacher" to produce example decisions for fine-tuning the small model.

---

## 3. How the LLM should be used (so it saves energy, not wastes it)

The LLM is the most expensive part per call, so it must be **called on events, never on a timer for every reading**.

```
 Thingy reading ─▶ Layer 1: send? ──no──▶ (nothing sent, energy saved)
                        │ yes
                        ▼
              Pi: store + Layer 2 rules/forecast ──normal──▶ done (no LLM)
                        │ event (room emptied, anomaly, forecast says too warm,
                        ▼        daily review, rules disagree)
              Pi builds short JSON summary
                        ▼
              Hailo LLM with tools ──▶ checked by guardrails ──▶ action / new policy
                        │ fails or times out
                        ▼
                  fall back to rules
```

Example tools the LLM could call (the Pi code implements them):
- `get_room_summary(room)`: last hours of temp/RH/occupancy, compressed
- `get_forecast(room, hours)`: from the Layer 2 model
- `set_sampling_policy(node, interval_s, deadband)`: tells the Thingy to sample/send less or more
- `recommend_action(room, action, reason)`: e.g. "lower setpoint 1 °C, room empty until 13:00"

**Guardrails:** the Pi checks every LLM answer (valid JSON, values inside safe ranges, comfort limits). If the answer is bad, it uses the rule instead. That keeps the system reliable even when a 1.5 B model makes a mistake.

---

## 4. How this fits the benchmark ladder you already agreed

| Step | What runs | Where |
|---|---|---|
| B0 always-on 5 min | Thingy sends everything | Thingy |
| B1 fixed 15 min | Thingy sends less often | Thingy |
| B2 rule P3 (deadband + events + heartbeat) | The bar to beat | Thingy |
| B3 offload-all | Thingy sends raw, Pi does everything | Thingy → Pi |
| B4 reference model on Pi | Layer 2 forecasters (RC, LightGBM, TTM, Chronos-Bolt) | Pi CPU |
| B5 rules-only vs LLM | Same system with and without the Layer 3 agent; LLM on Hailo vs on CPU | Pi CPU + Hailo |

For each step we measure: Thingy energy per room-day (PPK2), Pi energy above idle (including per LLM call), and the quality guardrails (temperature error, occupancy correct and fast).

---

## 5. Open questions for you

1. **Hailo upgrade:** stay on zoo 5.1.1 (5 models) for now, or try the newer zoo to get the function-calling and Qwen3 models?
2. **Thingy model route:** Edge Impulse (fastest start), hand-made TFLite Micro (more control), or first just the dual-prediction idea with no neural net?
3. **Camera:** use it at all? It could give occupancy ground truth, but it shares the Hailo with the LLM (only one at a time) and raises privacy questions.
4. **Cloud LLM as reference:** is a cloud model allowed as a quality upper bound / teacher, or must everything stay local?

## Sources
- Hailo GenAI model zoo and model table: <https://github.com/hailo-ai/hailo_model_zoo_genai> (docs/MODELS.rst)
- Hailo forum, zoo 5.3.0 install issue on Pi: <https://community.hailo.ai/t/bug-report-hailo-gen-ai-model-zoo-5-3-0-uninstallable-on-raspberry-pi-with-hailo-10h/19226>
- Nordic Neuton models: <https://www.nordicsemi.com/Products/Technologies/Edge-AI/Neuton-models>, CES 2026 note: <https://iotm2mcouncil.org/iot-library/news/iot-newsdesk/nordic-brings-ai-to-battery-powered-iot-devices/>
- Time-series foundation models on consumer hardware (TTM, Chronos-Bolt): <https://arxiv.org/html/2602.10848>
- TTM for HVAC: <https://huggingface.co/gft/ttm4hvac-source-default/blob/main/README.md>
