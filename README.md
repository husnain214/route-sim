# RouteSim

A delivery dispatch prototype for Gulberg, Lahore. A rider sends a message in English, Urdu or Roman Urdu, and RouteSim re-plans the remaining deliveries. It asks the dispatcher when it can’t decide.

**AI reads the message, the solver plans the route, and a person handles exceptions.**

## Features
- Real road network from OpenStreetMap (1.5 km radius)
- 3 riders and 12 synthetic orders with weights and time windows
- Message parsing with Google Gemini
- Re-planning with Google OR-Tools
- Road closure, road reopening, bike breakdown and rush order events
- Human-in-the-loop decisions with LangGraph
- Streamlit console with rider routes, order counts and a SQLite log

## Setup
Run these in PowerShell from the project folder:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install ortools networkx osmnx scikit-learn matplotlib google-genai pydantic langgraph streamlit python-dotenv
```

Create a file named `.env`:

```
GEMINI_API_KEY=your-key-here
```

`parser.py` must load it with `load_dotenv()`. Never share or commit `.env`.

## Run
```powershell
python map_lahore.py      # download the map (first time only, needs internet)
streamlit run app.py      # open the dispatch console
python evaluate.py        # run the comparison
```

## Main files
| File | Purpose |
|---|---|
| `app.py` | Dispatch console |
| `ops.py` | Shift state, events and dispatcher decisions |
| `simulator.py` | Morning plan, rider movement and re-planning |
| `parser.py` | Turns messages into structured data |
| `connect.py` | Matches road names to the map |
| `map_lahore.py` | Downloads the road network |
| `alerts.json` | 27 labelled synthetic messages |
| `evaluate.py` | Compares three re-planning methods |

## Example messages
- `Main Boulevard Gulberg band hai`
- `Main Boulevard Gulberg khul gayi hai`
- `Rider 3 ka bike puncture hogaya`
- `S5 ko urgent medicine chahiye`

## Results
Average per scenario over 20 synthetic road-closure scenarios:

| Method | Late deliveries | Unreachable stops | Driving after closure (min) |
|---|---|---|---|
| Keep original order | 0.00 | 0.05 | 11.8 |
| Nearest stop first | 0.45 | 0.05 | 11.2 |
| RouteSim re-ordering | 0.00 | 0.05 | 11.2 |

The gain over keeping the original order is small. This test does not cover breakdowns, rush orders or message parsing.

The parser got 18 of 18 synthetic test messages fully correct in an early version. The prompt and message types changed afterwards, so rerun `python parser.py test` before quoting this score.

## Limitations
- Orders and riders are synthetic, and there is no live traffic.
- A closure blocks the whole named road, not one spot.
- A handover is simplified: the rescue rider jumps to the breakdown location on the map.
- The paused workflow is lost when the app restarts.
- No LLM-only baseline has been tested.
- It has not been tested with a real delivery business.

## Future work
Live traffic, partial road closures, before-and-after route comparison, a fuller database and field testing.
