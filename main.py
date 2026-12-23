"""Start the game and store local progress and diagnostics."""

import json
import logging
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

from game import HEIGHT, WIDTH, Game

from viewport import Presenter, window_size as readable_size

from balance import TICK_HZ, FRAME_LIMIT

FPS = TICK_HZ
ROOT = Path(__file__).resolve().parent


def load_record(path: Path) -> dict[str, int]:
    """Read the record, tolerating an absent or malformed file."""
    blank = {"score": 0, "wave": 0}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("record must be an object")
        record = {field: data.get(field, 0) for field in blank}
        if any(type(value) is not int or value < 0 for value in record.values()):
            raise ValueError("record values must be non-negative integers")
        return record
    except FileNotFoundError:
        return blank
    except (OSError, ValueError) as error:
        logging.warning("Cannot read high score: %s", error)
        return blank


def save_record(path: Path, score: int, wave: int) -> dict[str, int]:
    """Persist independent high scores and highest reached wave atomically."""
    previous = load_record(path)
    result = {"score": max(score, previous["score"]), "wave": max(wave, previous["wave"])}
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".record-",
            suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(result, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    except OSError as error:
        logging.error("Cannot save high score: %s", error)
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logging.warning("Cannot remove temporary high score file")
    return result


def frame_steps(carry, milliseconds):
    """Integer tick fractions avoid drift. Cap stalls at half a second."""
    return divmod(carry + min(milliseconds, round(FRAME_LIMIT*1000))*FPS, 1000)


def main() -> int:
    """Open a local window and run a capped render loop with a fixed update step."""
    config = {
        "level": logging.INFO,
        "format": "%(asctime)s %(levelname)s %(message)s",
    }
    try:
        logging.basicConfig(filename=ROOT / "game.log", encoding="utf-8", **config)
    except OSError:
        logging.basicConfig(**config)
        logging.warning("Cannot create game.log")
    from maps import LOAD_ERRORS
    for problem in LOAD_ERRORS:
        logging.warning("Ошибка загрузки карты — %s", problem)
    pygame.display.init()
    pygame.font.init()
    try:
        pygame.mixer.init()
    except pygame.error as error:
        logging.info("Audio unavailable: %s", error)
    try:
        pygame.display.set_caption("Elemental Citadel TD")
        desktop = pygame.display.get_desktop_sizes()[0]
        window_size = min(WIDTH, desktop[0]-32), min(HEIGHT, desktop[1]-80)
        fullscreen = False
        display = pygame.display.set_mode(window_size, pygame.RESIZABLE)
        screen = pygame.Surface((WIDTH,HEIGHT)).convert()
        path = ROOT / "highscore.json"
        game = Game(screen, ROOT / "assets", load_record(path),
                    lambda score, wave: save_record(path, score, wave),
                    codex_path=ROOT / "codex.json", audio_settings_path=ROOT / "audio_settings.json")
        presenter = Presenter(game,display)
        clock = pygame.time.Clock()
        accumulator = 0
        logging.info("Game started (video driver: %s)", pygame.display.get_driver())
        while game.running:
            steps, accumulator = frame_steps(accumulator, clock.tick(FPS))
            for event in pygame.event.get():
                if event.type in (pygame.WINDOWRESIZED, pygame.WINDOWSIZECHANGED) and not fullscreen:
                    actual = display.get_size()
                    window_size = readable_size(actual,desktop)
                    if window_size != actual:
                        display = pygame.display.set_mode(window_size,pygame.RESIZABLE)
                        presenter.display = display
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
                    if not fullscreen:
                        window_size = display.get_size()
                    fullscreen = not fullscreen
                    display = pygame.display.set_mode(desktop if fullscreen else window_size,
                                                      pygame.FULLSCREEN if fullscreen else pygame.RESIZABLE)
                    presenter.display = display
                else:
                    presenter.event(event)
            for _ in range(steps):
                if not game.running:
                    break
                game.tick()
            presenter.draw()
            pygame.display.flip()
    finally:
        if "game" in locals(): game.achievements.flush()
        pygame.quit()
        logging.info("Game closed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
