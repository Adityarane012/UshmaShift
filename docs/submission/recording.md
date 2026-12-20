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
About three minutes. Press the key, wait one second, then talk. Point the mouse at each number as you say it.
*Italic lines in brackets are what your hands do; do not read them.* Every number said is on the screen at that moment.

### 1. The money
*[Press `2`. Point at **Fuel cost per year**, then **Coal burnt per day**.]*

One point eight nine crore rupees. That is what this dye house spends on coal every year. Six tonnes a day, mostly to
heat water. Then the hot water goes down the drain.

*[Point at **Do these first**.]*

We found 27.9 lakh a year in boiler fixes. Another 16.1 lakh in the drain. And that is before buying a heat pump.

This is UshmaShift. The plant is simulated, in Tarapur, Maharashtra, and every number is tagged to show it.

### 2. The twist
*[Point at the price bars, top right.]*

Here is what nobody sees. The same heat costs 651 rupees at solar hours and 941 in the evening. Coal sits at 737. At
noon, electricity beats coal. By evening, coal wins. Heat has a clock.

### 3. What can move to electricity
*[Press `1`. Point at **Share the heat pump may serve**, top right.]*

We turn tomorrow's dyeing recipes into heat, every quarter hour. A heat pump may serve 81 percent of the bath heat.

### 4. The plan
*[Press `3`. Point at the blue bars, then the green ones.]*

So we plan the whole day. Blue: the heat pump working at solar rates. Green: the tank carrying that heat into the
evening. It saves 1,335 rupees a day.

*[Point at the bottom table: **No heat pump**, then **Run on demand**.]*

And the trap: buy the same heat pump and run it whenever you like, and you pay 50,336. That is more than the 48,001 you
pay with no heat pump at all. The machine is not enough. The timing is the product.

### 5. Real life
*[Press `4`, then `Enter`. Wait for the orange banner.]*

Three batches run three hours late. Re-planned in about a second. 48 slots changed, the same 8,000 kilos of fabric, and
it still saves 1,346 rupees.

### 6. The drain
*[Press `5`. Point at **Can be recovered**, then **Share claimed**.]*

The drains hold 32 gigajoules a day. We claim only 21 percent of it, because real dye houses are messy.

### 7. The boiler
*[Press `6`. Point along the rising line, then **Cleaning pays**.]*

The boiler is getting dirty, and it is already burning 767 rupees of extra coal a day. We say when cleaning pays: day 32.

### 8. Should you buy one?
*[Press `7`. Hands off the mouse while the coal price moves.]*

The big question. Watch the coal price move, and watch the answer move with it.

*[Wait until it rests on 9.]*

At this plant: yes, up to 448 kilowatts. Pay no more than 14.7 lakh, as long as the plant already holds its power
contract. Not a sales pitch. A price limit you can take to a vendor.

### 9. Proof
*[Press `8`. Point at **out of 600 days**, then **Rupees saved**, then the fault table.]*

We ran it for 600 simulated days. Days it cost more than having no heat pump: zero. A typical day saves 1,355 rupees.
We planted faults in the boiler data: excess air, 39 out of 39 caught. Late batches, 13 out of 30, so that one needs work.

### 10. Close
*[Press `2`. Point at 15.54, then 10.03.]*

From 15.5 megajoules a kilo to 10. Less coal, the same fabric, no batch moved by us.

UshmaShift. Heat has a clock.

*[Hold still for two seconds, then stop recording.]*
