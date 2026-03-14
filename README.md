# Qwen3.5 Plays Snake

A Python Snake project built for multimodal model experiments, with a turn-based game loop and an LM Studio client for `qwen3.5-122b-a10b`.

The game is strictly turn-based: time only advances when a move is submitted. You can play it in the browser with clickable arrow buttons, or drive it through an HTTP API that exposes the current game screen as a JPEG. A companion LM Studio client is included so a vision-capable LLM can watch the board and play continuously.

## Demo GIF

Drop a gameplay recording at `assets/qwen35-plays-snake-demo.gif` and replace this placeholder line with the Markdown below:

```md
![Qwen3.5 Plays Snake demo](assets/qwen35-plays-snake-demo.gif)
```

## Features

- Turn-based Snake with no automatic ticking
- Browser UI with clickable direction controls
- Live browser updates while an external client plays
- Scrollable event log under the game board
- `GET /api/screen.jpg` endpoint for the current rendered board
- `POST /api/move` endpoint for one-turn move submission
- `GET /api/state` and `POST /api/reset` endpoints
- LM Studio client for vision-enabled LLM play
- Automatic reset-and-continue mode for long unattended runs

## Project Layout

- `app.py`: Flask app, Snake game logic, image rendering, and HTTP API
- `templates/index.html`: browser UI
- `llm_player.py`: LM Studio vision client that plays through the API
- `requirements.txt`: pinned Python dependencies

## Requirements

- Python 3.9 or newer
- An LM Studio server with an OpenAI-compatible API enabled if you want LLM autoplay
- A vision-capable model loaded in LM Studio

## Installation

```bash
git clone <your-repo-url>
cd qwen35-plays-snake
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Running the Web App

Start the Snake server:

```bash
python3 app.py
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000).

## Browser Controls

- Click the arrow buttons to make a move
- Use the keyboard arrow keys if you want
- The event log autoscrolls as moves and events happen
- If an external API client or LLM makes moves, the page updates automatically

## API

### Get the current state

```bash
curl http://127.0.0.1:8000/api/state
```

### Get the current board as a JPEG

```bash
curl http://127.0.0.1:8000/api/screen.jpg --output frame.jpg
```

### Submit one move

```bash
curl -X POST http://127.0.0.1:8000/api/move \
  -H 'Content-Type: application/json' \
  -d '{"direction":"up"}'
```

### Reset the game

```bash
curl -X POST http://127.0.0.1:8000/api/reset
```

### Submit a move and get back the updated JPEG

```bash
curl -X POST http://127.0.0.1:8000/api/frame.jpg \
  -H 'Content-Type: application/json' \
  -d '{"direction":"right"}' \
  --output next-frame.jpg
```

## Running the LM Studio Player

`llm_player.py` uses the Snake API and an LM Studio OpenAI-compatible endpoint to let Qwen 3.5 or another vision model play automatically.

Default behavior:

- reads the current board JPEG
- sends the image plus structured game state to the model
- posts the chosen move back to the Snake server
- uses thinking mode by default
- keeps playing forever
- automatically resets after each game ends

Basic usage:

```bash
source .venv/bin/activate
python3 llm_player.py --delay 0.4
```

Start from a fresh board:

```bash
python3 llm_player.py --reset-first --delay 0.4
```

Run only a fixed number of turns:

```bash
python3 llm_player.py --steps 100 --delay 0.4
```

Stop instead of resetting after game over:

```bash
python3 llm_player.py --stop-on-game-over
```

Turn thinking off for faster, cheaper comparisons:

```bash
python3 llm_player.py --no-thinking
```

## LM Studio Defaults

The included client currently defaults to:

- Snake server: `http://127.0.0.1:8000`
- LM Studio server: `http://100.118.64.60:1234/v1`
- Model: `qwen3.5-122b-a10b`

You can override them:

```bash
python3 llm_player.py \
  --snake-url http://127.0.0.1:8000 \
  --lmstudio-url http://100.118.64.60:1234/v1 \
  --model qwen3.5-122b-a10b
```

## How the LLM Prompting Works

Each move request includes:

- the rendered JPEG board
- board dimensions
- food location
- snake head position
- snake body coordinates
- score, move count, status, and current direction
- the last 3 moves
- recent event log entries

The client requests structured JSON output from the model to make move parsing more reliable.
It defaults to thinking-enabled mode for Qwen-style reasoning models, but you can switch to `--no-thinking`.

## Notes

- This app currently uses one shared game instance
- Multiple viewers can watch the same board in the browser
- Multiple clients can drive the same game state if they call the API
- The Flask server is intended for local/dev use

## License

Add a license here before publishing if you want others to reuse it.
