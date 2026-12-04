# Recording the demo video

Record the code tagged `v1.0.1-submission` (later commits change documents only). **Any code change after filming means
filming again.** The words to say, start to finish, are in [Full script](#full-script) at the bottom.

## Before you start
1. Turn on Windows Do not disturb and close other apps. A 1920×1080 display works at 100 % or 125 % scaling; both were
   checked.
2. Nothing else may be on ports 3000 or 8000. This should print nothing:
   `netstat -ano | findstr "LISTENING" | findstr ":3000 :8000"`
3. First PowerShell window (the engine):
```powershell
cd "C:\Users\Aditya Rane\Downloads\YuvaYodha-UshmaShift"
.\.venv\Scripts\Activate.ps1
uvicorn api.main:app --port 8000
```
4. Second PowerShell window (the website). Use these, **not `npm run dev`**, which shows a developer badge and stalls on
   each screen's first visit:
```powershell
cd "C:\Users\Aditya Rane\Downloads\YuvaYodha-UshmaShift\web"
npm run build ; npm run start
```
5. In Chrome press `Ctrl+0` (zoom 100 %), open `http://localhost:3000/recipes?demo=1`, check the top right reads
   **live engine**, wait five seconds, then press `F11` (full screen).
6. Start the screen recorder, click **Restart clock**, then use the number keys. (`Space` also moves on, but not while
   a button has focus, as it does right after that click.)

## The six minutes (cue sheet)
Every figure below is simulated or estimated for an assumed plant. Say that early, once, plainly.

| Key | Wait for | Say |
|---|---|---|
| `1` Hook | the day's bath heat chart | "This is tomorrow's dyeing plan turned into heat. 81 % of the bath heat is heat below 80 °C: a heat pump can supply it, as preheat where a bath goes hotter." |
| `2` Clock flip | the price bars | "The plant burns 6.4 tonnes of coal a day. Heat-pump heat costs ₹651 a gigajoule in solar hours and ₹941 in the evening peak, against coal at ₹737 after boiler fixes; wheeling included. Normal hours, ₹796, lose to coal. Energy per kg of fabric goes from 15.5 to 12.1 to 10.0 MJ." |
| `3` Dispatch | the plan | "The heat pump runs in solar hours only, held at 448 kilowatts of heat, the size that adds no demand charge, and never in the evening peak. The tank covers the start of the evening, the boiler the rest. The day is ₹1,335 cheaper than with no heat pump; running it whenever needed would cost more than not having one." |
| `4` Delay, then `Enter` | "48 slots changed" (about a second) | "Three batches start three hours late. The plan is solved again: 48 slots change, and no batch is lost." |
| `5` Pinch | the two curves | "32 gigajoules a day could be recovered from hot drains on this day. We count on about a fifth of it." |
| `6` Health | the rising stack temperature | "As of day 19, cleaning the boiler pays from day 32." (If asked: the first forecast, on day 8, was far off, at day 68. The cleaning cost is a placeholder.) |
| `7` Planner | **about 11 seconds**, until coal rests on ₹9 | While it moves: "At ₹7 coal, not yet. At ₹12, the whole design pays." When it rests: "At this plant's price: yes up to 448 kilowatts; beyond that, not yet, if the installed price is at most ₹14.7 lakh. That holds only if the plant already holds this contract demand; if it takes it for the heat pump, the answer changes." |
| `8` Evidence | the comparison table | "Over 20 simulated 30-day runs, the middle day saves ₹1,355 against no heat pump, after boiler fixes and effluent recovery, and the plan cost more on none of 600 days. Every number on these screens is tagged with where it comes from." |

The clock at the bottom right turns red past 6:00. If the video must be shorter, keep steps 2, 3, 7 and 8.

## If something goes wrong
- **Retake a step:** press its number again. To reset everything, reload the page.
- **The engine stops mid-take:** the screens keep working from saved results and the badge reads **offline scenario**.
  At step 4 the button reads **Show the pre-solved delay**; press `Enter` as before.
- **"Tariff unverified" on screen:** the rates are read from the regulator's order; how billed demand is set is our
  assumption, so the screen says the tariff is not verified.
- **Optional opening:** the landing page at `http://localhost:3000/` tells the day as a clock when you scroll. It has no
  step bar; go to the step 1 address afterwards.

## After
Press `Ctrl+C` in both PowerShell windows. Watch the whole video once, with sound, before uploading.

## Full script
Read it aloud at an easy pace. *Italic lines in brackets are what your hands do; do not read them.* Every figure comes
from `docs/NUMBERS.md`. If you change a sentence, keep the words "simulated", "estimated" and the conditions.

### Opening and hook
*[Press `1`.]*

This is UshmaShift. Our line is: heat has a clock.

Textile dye houses burn coal mostly to make hot water, then pour hot water down the drain. UshmaShift helps them decide
what to recover, when to make heat, and whether a heat pump is worth buying. Everything you will see is for a simulated
dye house in Tarapur-Boisar, Maharashtra. The figures are simulated or estimated from stated assumptions. They are not
measurements from a real plant.

This is tomorrow's dyeing plan turned into heat, quarter hour by quarter hour. 81 percent of the bath heat is heat below
80 degrees. A heat pump can supply it, as preheat where a bath goes hotter.

### The clock
*[Press `2`.]*

Today this plant burns about 6.4 tonnes of coal a day. Under Maharashtra's time-of-day tariff, with wheeling included,
the same heat from a heat pump costs 651 rupees a gigajoule in solar hours and 941 in the evening peak. Coal, after
boiler fixes, costs 737. So the heat pump wins at noon and loses in the evening. Normal hours, at 796, lose too.

On the left, energy per kilogram of fabric falls from 15.5 megajoules to 12.1 with boiler fixes and heat recovery, and to
10.0 with the heat pump we recommend.

### Tomorrow's plan
*[Press `3`.]*

An optimiser plans the next day. The heat pump runs only in solar hours, held at 448 kilowatts of heat, the size that
adds no demand charge. The hot-water tank carries some of that heat into the start of the evening, and the boiler does
the rest. Compared with the same plant, boiler fixed and heat recovered, but with no heat pump, this day costs 1,335 rupees
less. Running the same heat pump whenever heat is needed
would cost more than not having one.

No batch is moved and no bath is cooler. The plan is only a proposal: a person accepts or rejects it, and nothing here
controls equipment.

### When the day goes wrong
*[Press `4`. Check the box shows three batches, then press `Enter`. Wait for "48 slots changed".]*

Dye houses rarely run to plan. Here, three batches start three hours late. We solve the day again in about a second: 48
quarter-hour slots change, and the same fabric is still processed.

### Heat down the drain
*[Press `5`.]*

Pinch analysis compares the hot drains with the cold fills. On this day, up to 32 gigajoules could be recovered. That is
the theoretical limit, so our plan counts on only about a fifth of it.

### Boiler health
*[Press `6`.]*

We also watch the boiler. The rising stack temperature shows fouling. On this simulated month, as of day 19, cleaning
pays for itself from day 32. On the right are the faults the detectors flagged: too much air, condensate not returning,
a fouled heat exchanger and late batches.

### Should you buy a heat pump?
*[Press `7`. The coal price moves by itself. Speak the first paragraph while it moves.]*

Now the buying question. Watch the coal price. At 7 rupees a kilogram the answer is: not yet. As coal gets dearer, a
heat pump starts to pay. At 12 rupees, the whole design pays.

*[Wait until the price rests on 9.]*

At this plant's price of 9 rupees, the answer is yes up to 448 kilowatts, and beyond that, not yet. With a four-year
payback target, buy it only if the installed price is at most 14.7 lakh rupees. One condition matters: this holds only
if the plant already holds its contract demand of 250 kVA. If it must take that contract for the heat pump, the answer
changes.

### Evidence and close
*[Press `8`.]*

We tested the planner over 20 simulated runs of 30 days. The middle day saves 1,355 rupees against the improved plant with
no heat pump, and on none of the 600 days did our plan cost more. The boiler detectors were tested on faults we put into the simulator. They
caught every excess-air fault and most condensate and heat-exchanger faults, but fewer than half of the late batches.
This was not a blind test.

The bigger savings come first. Boiler fixes and heat recovery save an estimated 44 lakh rupees of coal a year, before
the cost of the equipment. With the recommended heat pump added, energy per kilogram falls 35 percent and carbon dioxide
31 percent against today.

One engine computes every number, and every number on screen carries a tag saying where it came from. In a real plant,
sensors and the batch plan from the factory's software would feed the same engine. That connection is designed, not yet
built. The next step is a few weeks of readings from a real dye house.

UshmaShift. Heat has a clock.

*[Stop the recording.]*

### Shorter version
If the video limit is short, read **Opening and hook** without its last paragraph, then **The clock**, **Tomorrow's
plan**, **Should you buy a heat pump?** and **Evidence and close**. Press `2`, `3`, `7` and `8` in turn; say the opening
on step 2 before **The clock**.
