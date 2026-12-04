# Recording the demo video

Record from the tag `v1.0-submission`. **Any code change after filming means filming again.**

## Before you start
1. Turn on Windows Do not disturb, close other apps, set the display to 1920×1080.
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

## The six minutes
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
