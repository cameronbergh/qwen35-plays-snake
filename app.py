from __future__ import annotations

import io
import random
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from flask import Flask, jsonify, render_template, request, send_file
from PIL import Image, ImageDraw, ImageFont


Coordinate = Tuple[int, int]

BOARD_WIDTH = 12
BOARD_HEIGHT = 12
CELL_SIZE = 36
HEADER_HEIGHT = 76
MARGIN = 16

DIRECTIONS: Dict[str, Coordinate] = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}

OPPOSITES = {
    "up": "down",
    "down": "up",
    "left": "right",
    "right": "left",
}


@dataclass
class SnakeGame:
    width: int = BOARD_WIDTH
    height: int = BOARD_HEIGHT
    snake: List[Coordinate] = field(default_factory=list)
    direction: str = "right"
    food: Coordinate = (0, 0)
    score: int = 0
    moves: int = 0
    status: str = "ready"
    game_over: bool = False
    last_event: str = "Click a direction to begin."
    event_log: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        cx = self.width // 2
        cy = self.height // 2
        self.snake = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self.direction = "right"
        self.score = 0
        self.moves = 0
        self.status = "ready"
        self.game_over = False
        self.last_event = "Click a direction to begin."
        self.event_log = []
        self.food = self._random_empty_cell()
        self._record_event(self.last_event)

    def _record_event(self, message: str) -> None:
        self.last_event = message
        self.event_log.append(message)
        self.event_log = self.event_log[-40:]

    def _random_empty_cell(self) -> Coordinate:
        available = [
            (x, y)
            for y in range(self.height)
            for x in range(self.width)
            if (x, y) not in self.snake
        ]
        return random.choice(available) if available else (-1, -1)

    def step(self, requested_direction: str) -> None:
        direction = requested_direction.lower().strip()
        if direction not in DIRECTIONS:
            raise ValueError(f"Unsupported direction: {requested_direction}")

        if self.game_over:
            self._record_event("Game over. Reset to play again.")
            return

        if len(self.snake) > 1 and direction == OPPOSITES[self.direction]:
            direction = self.direction
            self._record_event("Reverse move ignored.")
        else:
            self._record_event(f"Moved {direction}.")

        self.direction = direction
        dx, dy = DIRECTIONS[direction]
        head_x, head_y = self.snake[0]
        new_head = (head_x + dx, head_y + dy)

        self.moves += 1
        self.status = "running"

        hit_wall = not (0 <= new_head[0] < self.width and 0 <= new_head[1] < self.height)
        hit_self = new_head in self.snake[:-1]
        if hit_wall or hit_self:
            self.game_over = True
            self.status = "lost"
            self._record_event("Snake crashed.")
            return

        self.snake.insert(0, new_head)
        if new_head == self.food:
            self.score += 1
            self._record_event("Food eaten.")
            if len(self.snake) == self.width * self.height:
                self.game_over = True
                self.status = "won"
                self._record_event("Board cleared.")
                return
            self.food = self._random_empty_cell()
        else:
            self.snake.pop()

    def to_dict(self) -> Dict[str, object]:
        return {
            "board": {"width": self.width, "height": self.height},
            "snake": [{"x": x, "y": y} for x, y in self.snake],
            "food": {"x": self.food[0], "y": self.food[1]},
            "direction": self.direction,
            "score": self.score,
            "moves": self.moves,
            "status": self.status,
            "game_over": self.game_over,
            "last_event": self.last_event,
            "event_log": self.event_log,
        }


class GameRenderer:
    def __init__(self) -> None:
        self.font = ImageFont.load_default()

    def render_jpeg(self, game: SnakeGame) -> io.BytesIO:
        board_px_w = game.width * CELL_SIZE
        board_px_h = game.height * CELL_SIZE
        image_w = board_px_w + MARGIN * 2
        image_h = board_px_h + HEADER_HEIGHT + MARGIN * 2

        image = Image.new("RGB", (image_w, image_h), "#f4efe6")
        draw = ImageDraw.Draw(image)

        self._draw_header(draw, game, image_w)
        self._draw_board(draw, game, board_px_w, board_px_h)

        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=92)
        buffer.seek(0)
        return buffer

    def _draw_header(self, draw: ImageDraw.ImageDraw, game: SnakeGame, image_w: int) -> None:
        draw.rounded_rectangle(
            (MARGIN, MARGIN, image_w - MARGIN, HEADER_HEIGHT),
            radius=16,
            fill="#1f2937",
        )
        draw.text((MARGIN + 14, MARGIN + 12), "Qwen3.5 Plays Snake", fill="#f9fafb", font=self.font)
        draw.text(
            (MARGIN + 14, MARGIN + 34),
            f"Score: {game.score}   Moves: {game.moves}   Status: {game.status}",
            fill="#d1d5db",
            font=self.font,
        )
        draw.text((MARGIN + 14, MARGIN + 54), game.last_event, fill="#fde68a", font=self.font)

    def _draw_board(
        self,
        draw: ImageDraw.ImageDraw,
        game: SnakeGame,
        board_px_w: int,
        board_px_h: int,
    ) -> None:
        top = HEADER_HEIGHT + MARGIN
        left = MARGIN
        draw.rounded_rectangle(
            (left, top, left + board_px_w, top + board_px_h),
            radius=18,
            fill="#111827",
            outline="#374151",
            width=3,
        )

        for y in range(game.height):
            for x in range(game.width):
                x0 = left + x * CELL_SIZE
                y0 = top + y * CELL_SIZE
                x1 = x0 + CELL_SIZE
                y1 = y0 + CELL_SIZE
                base_fill = "#18212f" if (x + y) % 2 == 0 else "#142033"
                draw.rectangle((x0, y0, x1, y1), fill=base_fill, outline="#223044")

        if game.food != (-1, -1):
            self._draw_cell(draw, game.food, left, top, "#ef4444", inset=7)

        for index, segment in enumerate(game.snake):
            fill = "#a3e635" if index == 0 else "#65a30d"
            self._draw_cell(draw, segment, left, top, fill, inset=4)

    def _draw_cell(
        self,
        draw: ImageDraw.ImageDraw,
        cell: Coordinate,
        left: int,
        top: int,
        fill: str,
        inset: int,
    ) -> None:
        x, y = cell
        x0 = left + x * CELL_SIZE + inset
        y0 = top + y * CELL_SIZE + inset
        x1 = left + (x + 1) * CELL_SIZE - inset
        y1 = top + (y + 1) * CELL_SIZE - inset
        draw.rounded_rectangle((x0, y0, x1, y1), radius=8, fill=fill)


app = Flask(__name__)
game = SnakeGame()
renderer = GameRenderer()
game_lock = threading.Lock()


def _move_from_request() -> str:
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        direction = payload.get("direction")
    else:
        direction = request.form.get("direction") or request.args.get("direction")

    if not isinstance(direction, str):
        raise ValueError("Request must include a direction.")
    return direction


@app.get("/")
def index():
    with game_lock:
        state = game.to_dict()
    return render_template("index.html", state=state)


@app.get("/api/state")
def get_state():
    with game_lock:
        return jsonify(game.to_dict())


@app.post("/api/reset")
def reset_game():
    with game_lock:
        game.reset()
        return jsonify(game.to_dict())


@app.get("/api/screen.jpg")
def current_screen():
    with game_lock:
        image_data = renderer.render_jpeg(game)
    return send_file(image_data, mimetype="image/jpeg")


@app.post("/api/move")
def move():
    try:
        direction = _move_from_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    with game_lock:
        try:
            game.step(direction)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(game.to_dict())


@app.post("/api/frame.jpg")
def move_and_get_frame():
    direction = None
    if request.content_length not in (None, 0):
        try:
            direction = _move_from_request()
        except ValueError:
            direction = None

    with game_lock:
        if direction:
            try:
                game.step(direction)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        image_data = renderer.render_jpeg(game)

    return send_file(image_data, mimetype="image/jpeg")


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=8000)
