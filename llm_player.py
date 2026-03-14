from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
from typing import Any, Dict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


VALID_MOVES = ("up", "down", "left", "right")

BASE_SYSTEM_PROMPT = """You are controlling a turn-based Snake game.

You will receive:
- the current game screen as an image
- a small amount of state metadata

Your job is to choose exactly one move for the next turn.

Rules:
- Return JSON only, with exactly one field: {"move":"up"}
- The move must be one of: up, down, left, right
- Avoid crashing into walls or the snake body
- Try to move toward the food when it is safe
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Play turn-based Snake through an LM Studio vision model.")
    parser.add_argument(
        "--snake-url",
        default="http://127.0.0.1:8000",
        help="Base URL for the Snake server.",
    )
    parser.add_argument(
        "--lmstudio-url",
        default="http://100.118.64.60:1234/v1",
        help="Base URL for the LM Studio OpenAI-compatible API.",
    )
    parser.add_argument(
        "--model",
        default="qwen3.5-122b-a10b",
        help="LM Studio model ID to use.",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=None,
        help="Maximum number of moves to make. Omit to keep playing until the game ends or you stop it.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.75,
        help="Seconds to wait between moves so the browser is watchable.",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.2,
        help="Sampling temperature for the model.",
    )
    parser.add_argument(
        "--reset-first",
        action="store_true",
        help="Reset the Snake board before starting.",
    )
    parser.add_argument(
        "--stop-on-game-over",
        action="store_true",
        help="Stop instead of automatically resetting and continuing after a game ends.",
    )
    parser.add_argument(
        "--thinking",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable model thinking mode. Use --no-thinking to force no_think mode.",
    )
    return parser.parse_args()


def mode_tag(thinking: bool) -> str:
    return "/think" if thinking else "/no_think"


def system_prompt(thinking: bool) -> str:
    return f"{BASE_SYSTEM_PROMPT}\n\nMode: {mode_tag(thinking)}"


def retry_user_prompts(thinking: bool) -> tuple[str, str, str]:
    tag = mode_tag(thinking)
    return (
        f"Choose the next move for Snake. {tag}",
        f"Reply with JSON only, exactly like {{\"move\":\"up\"}}. {tag}",
        f"Final answer only. Output a single JSON object with move set to up, down, left, or right. {tag}",
    )


def _request_json(url: str, method: str = "GET", payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def _request_bytes(url: str) -> bytes:
    request = Request(url, method="GET")
    with urlopen(request, timeout=60) as response:
        return response.read()


def get_state(snake_url: str) -> Dict[str, Any]:
    return _request_json(f"{snake_url}/api/state")


def reset_game(snake_url: str) -> Dict[str, Any]:
    return _request_json(f"{snake_url}/api/reset", method="POST", payload={})


def post_move(snake_url: str, direction: str) -> Dict[str, Any]:
    return _request_json(f"{snake_url}/api/move", method="POST", payload={"direction": direction})


def get_screen_base64(snake_url: str) -> str:
    image_bytes = _request_bytes(f"{snake_url}/api/screen.jpg")
    return base64.b64encode(image_bytes).decode("utf-8")


def extract_move(text: str) -> str:
    try:
        payload = json.loads(text)
        move = payload.get("move")
        if move in VALID_MOVES:
            return move
    except (json.JSONDecodeError, AttributeError):
        pass

    stripped = text.strip().lower()
    if stripped in VALID_MOVES:
        return stripped

    raise ValueError(f"Could not extract a move from model output: {text!r}")


def recent_moves(event_log: list[str], limit: int = 3) -> list[str]:
    moves: list[str] = []
    for entry in reversed(event_log):
        match = re.search(r"Moved (up|down|left|right)\.", entry)
        if match:
            moves.append(match.group(1).lower())
            if len(moves) >= limit:
                break
    moves.reverse()
    return moves


def _chat_completion(
    lmstudio_url: str,
    model: str,
    image_b64: str,
    state: Dict[str, Any],
    temperature: float,
    thinking: bool,
    instruction: str,
) -> str:
    snake_segments = state.get("snake", [])
    head = snake_segments[0] if snake_segments else None
    compact_state = {
        "board": state["board"],
        "score": state["score"],
        "moves": state["moves"],
        "status": state["status"],
        "direction": state["direction"],
        "last_event": state["last_event"],
        "food": state.get("food"),
        "snake_head": head,
        "snake_body": snake_segments[1:],
        "recent_moves": recent_moves(state.get("event_log", []), limit=3),
        "recent_events": state.get("event_log", [])[-6:],
    }
    payload = {
        "model": model,
        "temperature": temperature,
        "top_p": 0.8,
        "max_tokens": 96 if thinking else 24,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "snake_move",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "move": {
                            "type": "string",
                            "enum": list(VALID_MOVES),
                        }
                    },
                    "required": ["move"],
                    "additionalProperties": False,
                },
            },
        },
        "messages": [
            {"role": "system", "content": system_prompt(thinking)},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            f"{instruction}\n"
                            "Use the image as the primary source of truth.\n"
                            'Return JSON only, for example {"move":"up"}.\n'
                            f"State metadata: {json.dumps(compact_state)}"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                    },
                ],
            },
        ],
    }

    response = _request_json(f"{lmstudio_url}/chat/completions", method="POST", payload=payload)
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"Unexpected LM Studio response: {response}") from exc
    if not isinstance(content, str):
        raise ValueError(f"Unexpected model content: {content!r}")
    return content.strip()


def ask_model(lmstudio_url: str, model: str, image_b64: str, state: Dict[str, Any], temperature: float) -> str:
    return ask_model_with_mode(lmstudio_url, model, image_b64, state, temperature, thinking=True)


def ask_model_with_mode(
    lmstudio_url: str,
    model: str,
    image_b64: str,
    state: Dict[str, Any],
    temperature: float,
    thinking: bool,
) -> str:
    last_output = ""
    for instruction in retry_user_prompts(thinking):
        last_output = _chat_completion(
            lmstudio_url=lmstudio_url,
            model=model,
            image_b64=image_b64,
            state=state,
            temperature=temperature,
            thinking=thinking,
            instruction=instruction,
        )
        try:
            return extract_move(last_output)
        except ValueError:
            continue
    raise ValueError(f"Could not extract a move from model output: {last_output!r}")


def main() -> int:
    args = parse_args()

    try:
        state = reset_game(args.snake_url) if args.reset_first else get_state(args.snake_url)
    except (HTTPError, URLError) as exc:
        print(f"Failed to reach Snake server: {exc}", file=sys.stderr)
        return 1

    print(
        f"Starting LLM Snake player with model={args.model}, "
        f"snake_url={args.snake_url}, lmstudio_url={args.lmstudio_url}, "
        f"thinking={'on' if args.thinking else 'off'}"
    )

    if state["game_over"]:
        if args.stop_on_game_over:
            print("The current game is already over. Use --reset-first to start fresh.", file=sys.stderr)
            return 1
        state = reset_game(args.snake_url)
        print("Initial game was over. Resetting and continuing.")

    step_index = 0
    game_index = 1
    while True:
        if state["game_over"]:
            if args.stop_on_game_over:
                break
            game_index += 1
            print(
                f"game={game_index - 1} ended status={state['status']} "
                f"score={state['score']} moves={state['moves']}; resetting"
            )
            state = reset_game(args.snake_url)
            if args.delay > 0:
                time.sleep(args.delay)
            continue

        step_index += 1
        if args.steps is not None and step_index > args.steps:
            break

        try:
            image_b64 = get_screen_base64(args.snake_url)
            move = ask_model_with_mode(
                args.lmstudio_url,
                args.model,
                image_b64,
                state,
                args.temperature,
                args.thinking,
            )
            if move not in VALID_MOVES:
                raise ValueError(f"Invalid move from model: {move}")
            state = post_move(args.snake_url, move)
        except (HTTPError, URLError) as exc:
            print(f"HTTP error during step {step_index}: {exc}", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"Model output error during step {step_index}: {exc}", file=sys.stderr)
            return 1

        print(
            f"game={game_index:03d} step={step_index:03d} move={move:<5} score={state['score']} "
            f"moves={state['moves']} status={state['status']} event={state['last_event']}"
        )

        time.sleep(args.delay)

    print(
        f"Finished with status={state['status']} score={state['score']} "
        f"moves={state['moves']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
