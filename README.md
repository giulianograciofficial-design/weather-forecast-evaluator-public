# Weather Forecast Evaluator

Save tomorrow’s high and low, check them against station observations after the day ends, and use past errors to calibrate later forecasts. All temperatures and errors are in °F.

## Run one station

Use Python 3.11 or newer in a virtual environment. From this folder, run

```sh
python -m pip install -r requirements.txt
python -m weatherbot.evaluate KDEN
python -m pytest -q
```

Run the evaluator once a day per station, one process at a time. Use `--help` to list station codes. Forecasts and observations require internet access. The 31 offline tests passed on Python 3.14.10.

The first run prints tomorrow’s forecast and saves it under `data/`. Repeating the command keeps the first forecast for that date. Later runs check ungraded days from the previous six local dates and print absolute errors for newly graded highs and lows. If you start on Monday, Tuesday’s forecast first becomes eligible for grading on Wednesday.

## How it works

- **Forecasts.** The registry contains 21 stations. Open-Meteo receives a request for 9 model series per station. The actual number contributing can vary. The evaluator ignores unnamed daily series and skips missing values.
- **Calibration.** For each station, model and extreme, subtract the median signed error (forecast minus observation). The 45-calendar-day window ends at the latest graded date at least three days old. Each model needs 20 paired days. A rolling correction requires at least five qualifying models and no fitted offset above 30°F in magnitude. Without a usable fit, the blend uses station constants where available, then pooled defaults. Saved fits older than 60 days expire.
- **Blending.** With at least five usable members, drop the lowest and highest adjusted values and average the rest. Three or four members use the median. Fewer than three cannot produce a forecast.
- **Verification.** The evaluator reads National Weather Service observations for the station’s local calendar day. It prefers the METAR remark temperature in tenths of a degree Celsius, falling back to the reported Celsius value. It filters implausible temperatures and skips days with gaps longer than two hours, including at the day boundaries. Sampled extremes can differ from official daily records.

## Code map

`weatherbot/forecast.py` fetches and blends model data. `stations.py` defines locations and time zones. `station_bias.py` supplies fallback corrections. `obs.py` parses observations. `evaluate.py` ties them together and stores the local history.

This standalone edition adds a small daily runner and fits corrections from its own saved forecasts. It ships without historical observations. Test coverage includes bias selection, stale or malformed calibration files, METAR parsing, date boundaries, and repeat runs.
