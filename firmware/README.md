# Engine Bay Guardian: Phases 1 and 2

Watches a parked car's engine bay and decides, **every time the driver presses START**, whether cranking the engine is:

| State | Meaning | What happens when START is pressed |
|---|---|---|
| 🟢 **SAFE** | Nothing wrong | Engine cranks |
| 🟡 **WARN** | Something needs attention | Beeps twice. Press START again within 5 s to crank anyway |
| 🔴 **BLOCK** | Cranking would cause damage or fire | Starter stays disconnected, long beep |

| Phase | Module | Threat |
|---|---|---|
| 1 | **Waterlogging** | Cranking a flooded engine causes hydrolock |
| 1 | **Rodents and wiring** | A chewed critical wire can short or leave the car unsafe |
| 1 | **CNG/fuel leak** | The starter's spark can ignite leaked gas |
| 2 | **Fire risk** | Overheating, smoke, or a short circuit while parked |
| 2 | **Battery health** | Low charge, a battery about to go flat, abnormal drain |
| 2 | **Cross-checks** | Two weak signals together pointing to one specific cause |

---

## Files

| File | What it is |
|---|---|
| `sketch.ino` | ESP32 firmware (all the logic) |
| `diagram.json` | The Wokwi circuit (every part and wire) |
| `libraries.txt` | Libraries Wokwi needs: the OLED screen, plus **PubSubClient** for MQTT (Phase 3) |

---

## How to run it in Wokwi

1. Open your saved **Engine Bay Guardian** project on wokwi.com. If you don't have one yet, open **wokwi.com/projects/new/esp32**.
2. In the `.ino` tab (it may be called `wifi-scan.ino`, which is fine), select all, delete, and paste in `sketch.ino`.
3. In the `diagram.json` tab, select all, delete, and paste in `diagram.json`. **Phase 2 adds 4 new parts**, so this step is needed.
4. Check that the Library Manager has **Adafruit SSD1306**, **Adafruit GFX Library** and **PubSubClient** (Phase 3).
5. Click **SAVE**, then the green **▶**.

> The 4 new parts appear at the bottom of the circuit. Drag them into a neat layout. The wires follow the parts.

---

## What each part stands for

### Phase 1 parts
| Wokwi part | Represents | How to use it |
|---|---|---|
| **HC-SR04 ultrasonic** | Water-depth sensor under the bumper, 50 cm above ground | Click it, drag **distance**. 30 cm away = 20 cm of water |
| **Slide switch 1 (top)** | Float switch at the air intake | Flip = water at intake |
| **Slide switch 2 (middle)** | Sense wire on the **critical** harness | Flip = chewed through |
| **Slide switch 3 (bottom)** | Sense wire on a **non-critical** harness | Flip = minor damage |
| **PIR sensor** | Motion sensor in the engine bay | Click → **Simulate motion** |
| **Round knob next to the PIR** | CNG gas sensor (MQ-4) | Fully left = 0, 50% = 5,000 ppm, fully right = 10,000 ppm |
| **Green START / blue SERVICE** | Driver's start button / mechanic's reset | Click to press. Ctrl+click to hold |
| **Relay + blue LED** | Starter interlock | Blue LED on = engine cranking |
| **Green / yellow / red LEDs, buzzer, OLED** | Dashboard | Show state and reason |

### Phase 2 parts (new, at the bottom)
| Wokwi part | Represents | Knob mapping |
|---|---|---|
| **Slide pot `pot_temp`** (upper slider) | Engine-bay temperature sensor | Left = 20 °C → right = 150 °C |
| **Slide pot `pot_smoke`** (lower slider) | Smoke sensor (MQ-2) | Left = 0% → right = 100% |
| **Round knob `pot_batt`** | Battery voltage (through a voltage divider) | **Fully left = 12.7 V, full battery**. Turning right = battery draining. Fully right = 10.7 V |
| **Round knob `pot_current`** | Current sensor on the 12 V feed | Fully left = 0 mA. 15% ≈ 110 mA (drain). 63% ≈ 2,000 mA (short circuit). Fully right = 5,000 mA |

> The current knob uses a **square-law** mapping so the small currents of a parked car (tens of mA) are easy to set: 10% of the knob = 50 mA, 20% = 200 mA, 70% = 2,450 mA.

### OLED layout
```
BLOCK          ENGINE
               BAY
W 35.0cm   G  107ppm      ← water depth | gas
T 24C Smk  0% I  30mA     ← temperature | smoke | current
Rod 0 Wire OK  B12.7V     ← rodent events | wiring | battery
Water near intake level   ← reason (2 lines)
```

---

## Demo script

### Phase 1
| # | Do this | Expected result |
|---|---|---|
| 1 | Wait 10 s, press START | 🟢 SAFE → blue LED flashes, `CRANK_ALLOWED` |
| 2 | Ultrasonic distance → **30 cm** | 🟡 "Water at underbody" |
| 3 | Distance → **15 cm**, press START | 🔴 "Water near intake level", `CRANK_DENIED` |
| 4 | Distance → **400 cm**, press START | Still 🔴 "Flood exposure: inspect intake" (stays latched) |
| 5 | Press SERVICE, then START | 🟢 cranks |
| 6 | Gas knob → **60%** | 🔴 "Fuel gas leak detected" |
| 7 | **Hold** SERVICE + press START | "Override refused: fire/gas risk" |
| 8 | Gas knob → **0** | 🔴 "Gas clearing: wait" for 30 s, then 🟢 |
| 9 | PIR → Simulate motion | 🟡 "Animal may be in bay". START twice to crank |
| 10 | Flip the middle switch, then flip it back | 🔴 "Critical wiring cut" → stays 🔴 until SERVICE |
| 11 | Flip the top switch, **hold** SERVICE + press START | Override **allowed** for water, logged `OVERRIDE_START`. Flip it back + SERVICE afterwards |

### Phase 2
> Wait **2 minutes** after the PIR steps before running these, so old motion events don't trigger the rodent cross-checks. Or simply restart the simulation.

| # | Do this | Expected result |
|---|---|---|
| 12 | Battery knob → **65%** (11.4 V), press START | 🟡 "Battery may not start". START again to crank anyway |
| 13 | Battery knob back to 0. Then turn it **slowly** right, a little every few seconds, for ~30 s | 🟡 "Battery flat in ~N min", a live prediction from how fast the voltage is falling |
| 14 | Battery knob → 0. Current knob → **20%** (200 mA) and wait **30 s** | 🟡 "Abnormal battery drain" |
| 15 | While the drain continues: PIR → Simulate motion | 🔴 **"Rodent + current: chewed wire?"**, a cross-check. Override refused |
| 16 | Current knob → **70%** (2.4 A) | 🔴 "Short circuit: fire risk" + repeating fire alarm. Stays latched after the knob goes back to 0, until SERVICE |
| 17 | Temperature slider → **~70%** (≈110 °C) | 🔴 "Temp rising fast: fire?" (rate-of-rise, like a heat detector). Push to 80%+ (≥120 °C) → "Engine bay overheating". Back to 0, then SERVICE |
| 18 | Smoke slider → **40%** | 🔴 "Smoke in engine bay". Back to 0, SERVICE |
| 19 | Smoke → **20%** and current → **20%**, wait 30 s | 🟡 "Smoke traces" → 🔴 **"Smoke + current: electrical fire"** |
| 20 | Ultrasonic → **30 cm** and current → **20%**, wait 30 s | 🟡 **"Water + drain: wet electrics"** |
| 21 | Gas knob → **15%** (1,500 ppm), then PIR → motion | 🟡 "Gas traces" → 🔴 **"Rodent + gas: fuel line bitten?"** |

---

## How the decision engine works

Each module returns SAFE, WARN or BLOCK with a reason. **The overall state is the worst one.** Ties are resolved in this order: **fire → cross-check → gas → water → rodent → battery**, from most to least dangerous.

| Module | WARN when… | BLOCK when… |
|---|---|---|
| **Water** | Depth ≥ 15 cm, rising ≥ 5 cm/min, or ultrasonic fault | Depth ≥ 30 cm or float switch wet. **Latched** |
| **Rodent / wiring** | Motion in the last 30 s, ≥ 3 events in 2 min, or aux wire cut | Critical wire cut. **Latched** |
| **Gas** | ≥ 1,000 ppm, or sensor warming up | ≥ 5,000 ppm. Clears only after 30 s below 1,000 ppm |
| **Fire** | Bay ≥ 90 °C, or smoke ≥ 15% | Bay ≥ 120 °C, rising ≥ 8 °C/min (above 60 °C), smoke ≥ 35%, or ≥ 2 A drawn while parked. **Latched** |
| **Battery** | Below 12.4 V, below 12.0 V, predicted flat within 120 min, or ≥ 100 mA drain for 30 s | **Never.** A weak battery is an inconvenience, not a danger |

### Cross-checks: why this is a system, not six separate alarms
| Signals seen together | Diagnosis | Result |
|---|---|---|
| Smoke traces + abnormal current | Electrical fire starting | 🔴 BLOCK, no override |
| Gas traces + rodent signs | Rodent bit a fuel/CNG line | 🔴 BLOCK, no override |
| Abnormal current + rodent signs | Chewed wire shorting | 🔴 BLOCK, no override |
| Water at underbody + abnormal current | Water got into the electrics | 🟡 WARN |

Each of these signals alone is only a warning. Together they point to a specific cause, and that's more useful to the owner and mechanic than "something is wrong". Every new diagnosis is logged as a `DIAGNOSIS` event.

### Design decisions (these will come up in the viva)
- **Latching:** water at the intake, a cut critical wire, and any fire alert stay blocked until a mechanic presses SERVICE, and only clear if the cause is actually gone.
- **No override when fire or gas is involved:** the starter motor sparks. Water can be overridden for an emergency escape, and every override is logged.
- **Battery never blocks:** blocking a start because of a weak battery would strand people for no safety reason.
- **Rate-of-rise fire detection:** a fire is often detected by how *fast* temperature rises before it reaches a fixed limit. Heat detectors work this way.
- **Current is ignored while cranking:** the starter draws a large current by design, so it isn't counted as a short.
- **Battery prediction only during a steady decline:** if the voltage rises at all (recharging, a jump start), the prediction stops instead of guessing.
- **Two independent water sensors:** a sensor fault never downgrades an existing block.
- **Hysteresis on gas** and a **median filter on water depth** stop false alarms and flickering.
- **Fail-safe relay:** the starter circuit is open by default.
- **All analog inputs on ADC1:** the ESP32's ADC2 stops working when Wi-Fi is on, and Phase 3 will use Wi-Fi.

### Thresholds and where they come from
| Threshold | Value | Reasoning |
|---|---|---|
| Water warn / block | 15 / 30 cm | Underbody of a low hatchback / below intake height with margin. **Set per car model** |
| Gas warn / block | 1,000 / 5,000 ppm | 2% / 10% of methane's lower explosive limit (5% = 50,000 ppm) |
| Bay temp warn / alert | 90 / 120 °C | Above normal heat-soak after parking. **Should be calibrated on a real car** |
| Rate of rise | 8 °C/min | Close to the rate common rate-of-rise heat detectors trip at |
| Smoke warn / alert | 15 / 35 % | Normalised sensor reading. Needs calibration on a real sensor |
| Battery low / no-start | 12.4 / 12.0 V | Standard resting-voltage table for 12 V lead-acid: ≈ 70% / ≈ 20% charge |
| Parked drain | 100 mA for 30 s | Parked cars normally draw only tens of mA. 30 s is the demo time-scale; a real car would use minutes |
| Short circuit | 2,000 mA | Far above any normal parked load |

---

## Pin map
| GPIO | Connected to | GPIO | Connected to |
|---|---|---|---|
| 5 / 18 | Ultrasonic TRIG / ECHO | 4 | START button |
| 19 | Float switch (intake) | 16 | SERVICE button |
| 25 / 26 | Critical / aux harness loop | 17 | Buzzer |
| 27 | PIR motion | 23 | Starter relay |
| 34 | Gas sensor | 13 / 14 / 33 | Green / yellow / red LED |
| 35 | Temperature **(P2)** | 21 / 22 | OLED SDA / SCL |
| 36 (VP) | Smoke **(P2)** | | |
| 39 (VN) | Battery voltage **(P2)** | | |
| 32 | Current **(P2)** | | |

---

## Serial output (used by Phase 3)

A **status** line every second, plus an **event** line whenever something happens.

```json
{"type":"status","t_ms":541400,"state":"BLOCK","water_depth_cm":0.0,"water_rise_cm_min":0.0,"intake_wet":false,"water_sensor_fault":false,"gas_ppm":0,"motion_events_window":0,"harness_critical":"OK","harness_aux":"OK","temp_c":20.0,"temp_rise_c_min":0.0,"smoke_pct":20,"current_ma":200,"drain_active":true,"short_active":false,"battery_v":12.70,"battery_soc_pct":100,"battery_rate_v_min":0.000,"minutes_to_flat":-1,"latched":{"water":false,"harness":false,"gas":false,"fire":false},"modules":{"water":"SAFE","rodent":"SAFE","gas":"SAFE","fire":"WARN","battery":"WARN","crosscheck":"BLOCK"},"diagnosis":"Smoke + current: electrical fire","reason":"Smoke + current: electrical fire"}
{"type":"event","t_ms":541200,"event":"DIAGNOSIS","state":"WARN","detail":"Smoke + current: electrical fire"}
```

**Event types:** `BOOT`, `SELF_TEST`, `STATE_CHANGE`, `REASON_CHANGE`, `MOTION`, `DIAGNOSIS`, `FIRE_ALERT`, `GAS_CLEARED`, `CRANK_ALLOWED`, `CRANK_END`, `CRANK_DENIED`, `CRANK_ABORTED`, `START_NEEDS_CONFIRM`, `OVERRIDE_START`, `SERVICE_RESET`, `SERVICE_RESET_REFUSED`.

---

## Honest limitations
- **Simulated sensors are idealised.** Real MQ-4/MQ-2 gas and smoke sensors need calibration curves and burn-in. Real temperature sensors need calibration, and real current sensors (a shunt or Hall sensor) have to resolve tens of mA alongside hundreds of amps of cranking current.
- **Thresholds are reasoned, not measured.** Temperature, smoke and water levels should be calibrated on a real car.
- **Time is compressed for the demo** (30 s drain, 2 min rodent window). A real car would use hours.
- **PIR can't tell a rat from a cat.** That's why motion alone only causes a WARN.
- **The sense wire detects a chewed-through loop, not every bite.**
- **Real hardware differences:** a waterproof ultrasonic (JSN-SR04T) and a 5 V → 3.3 V divider on its echo line.
- **Testing so far:** the firmware has been compiled the way the Arduino/Wokwi build does it and run through 28 scripted scenarios (every demo step above, plus edge cases like gas appearing mid-crank). Phase 1 also ran correctly in Wokwi itself.

---

## Phase 3: sending the messages over Wi-Fi (MQTT)

The firmware now also publishes every Serial JSON line to an MQTT broker, so the backend
(`../backend`) can store and alert on it. **The Serial output is unchanged.**

| Setting (top of `sketch.ino`) | Value |
|---|---|
| Wi-Fi | `Wokwi-GUEST`, no password (Wokwi's simulated internet) |
| Broker | `broker.hivemq.com:1883` (public, unencrypted) |
| Device ID | `ebg-76ce574a`, chosen once at random |

| Topic | What | When |
|---|---|---|
| `ebg/ebg-76ce574a/status` | The status line | Every second while connected |
| `ebg/ebg-76ce574a/event` | Each event line | As it happens; **buffered while offline** |
| `ebg/ebg-76ce574a/online` | `true` / `false` (retained) | `true` after connecting; `false` is the **last will** |

Each MQTT message is the Serial line plus three fields: `device_id`, `boot_id` (random per boot,
because `t_ms` restarts at 0) and `seq` (+1 per message, to spot lost or duplicate messages).

**How the network is kept away from the safety logic**
- All Wi-Fi and MQTT work runs in its own FreeRTOS task on **core 0**. `loop()`, with every
  sensor read, decision, button and relay, keeps running on **core 1**. If connecting hangs
  (DNS, a slow broker), only the network task waits. The car never does.
- The safety loop only *copies* each JSON line into RAM (`netQueueEvent` / `netQueueStatus`),
  which takes microseconds. Nothing in the decision code reads anything from the network.
- No `while` loops wait for a connection. Wi-Fi reconnects at most every 10 s, MQTT at most every 5 s.
- **Offline buffer:** the last 50 events are kept in a RAM ring buffer and sent oldest-first when
  the connection returns. An event leaves the buffer only after it was published. Status lines
  aren't buffered; only the newest one matters.
- **Last will:** when connecting, the ESP32 asks the broker to publish `online=false` for it if it
  ever disappears without saying goodbye (power cut, simulation stopped).

**Phase 3 limits:** the public broker has no encryption or password, so anyone who knows the topic can
read or fake messages. PubSubClient publishes with QoS 0, so a message sent just as the connection
drops can be lost. The buffer lives in RAM and is lost on reboot.
