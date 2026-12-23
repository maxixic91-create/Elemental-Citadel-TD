"""Volume controls and a bounded Pygame mixer for original game sounds."""

import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

import pygame as pg
import theme

DEFAULT_VOLUME = {"effects": 66, "music": 32}
SOUND_KEYS = (
    "dragon", "summon", "merge", "wave", "impact", "death", "coin", "throne_hit", "victory", "defeat",
    *(f"fire_{element}" for element in range(7)),
)
LEGACY = {
    "summon": "summon", "merge": "summon", "wave": "wave",
    "victory": "finish", "defeat": "finish",
}
PRIORITY_SOUNDS = {"dragon", "victory", "defeat", "finish"}
MIN_SPACING = {"fire": .046, "impact": .063, "death": .10, "coin": .105, "throne_hit": .14}
SOUND_GAIN = {"fire": .58, "impact": .61, "death": .74, "coin": .68}
CHANNEL_COUNT = 16
TRACK = "woodland"


def load_volume(path: Path | None) -> dict[str, int]:
    """Read independent mix controls, using defaults for invalid values."""
    result = DEFAULT_VOLUME.copy()
    if path is None:
        return result
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError("volume settings must be an object")
        for control in result:
            value = record.get(control)
            if type(value) is int and 0 <= value <= 100:
                result[control] = value
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        logging.warning("Cannot read audio settings: %s", error)
    return result


class AudioBus:
    """Keep the looping ambience and the limited pool of sound cues separate."""

    def __init__(self, assets: Path, settings_path: Path | None = None) -> None:
        self.settings_path = settings_path
        self.volume = load_volume(settings_path)
        self.ui_scale = theme.UI_DEFAULT_SCALE
        self.skip_sale_confirmation = False
        if settings_path is not None:
            try:
                saved = json.loads(settings_path.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    self.skip_sale_confirmation = saved.get("skip_sale_confirmation") is True
                if isinstance(saved, dict) and saved.get("ui_scale") in theme.UI_SCALES:
                    self.ui_scale = int(saved["ui_scale"])
            except (OSError, ValueError):
                pass
        self.sounds: dict[str, pg.mixer.Sound] = {}
        self.last_played: dict[str, float] = {}
        self.music: pg.mixer.Channel | None = None
        self.priority: pg.mixer.Channel | None = None
        self.dirty = False
        if not pg.mixer.get_init():
            return
        try:
            pg.mixer.set_num_channels(CHANNEL_COUNT)
            pg.mixer.set_reserved(2)
            self.music = pg.mixer.Channel(0)
            self.priority = pg.mixer.Channel(1)
            for cue in SOUND_KEYS:
                sound = self.load_sound(assets, cue)
                if sound is not None:
                    self.sounds[cue] = sound
            if "victory" in self.sounds:
                self.sounds["finish"] = self.sounds["victory"]
            self.apply_effects()
            track = self.load_sound(assets, TRACK)
            if track is not None:
                self.music.play(track, loops=-1, fade_ms=520)
                self.music.set_volume(self.volume["music"] / 100)
        except pg.error as error:
            logging.info("Audio mixer unavailable: %s", error)
            self.music = self.priority = None
            self.sounds.clear()

    @staticmethod
    def load_sound(assets: Path, name: str) -> pg.mixer.Sound | None:
        """Read a WAV, optionally falling back to a preexisting cue."""
        file = assets / "audio" / f"{name}.wav"
        if not file.is_file() and name in LEGACY:
            file = assets / f"{LEGACY[name]}.wav"
        if not file.is_file():
            return None
        try:
            return pg.mixer.Sound(file)
        except (OSError, pg.error) as error:
            logging.warning("Cannot load %s: %s", file.name, error)
            return None

    def apply_effects(self) -> None:
        """Apply category gain to the sound assets without changing the music channel."""
        effects = self.volume["effects"] / 100
        for name, sound in self.sounds.items():
            group = "fire" if name.startswith("fire_") else name
            sound.set_volume(effects * SOUND_GAIN.get(group, 1.))

    def set_volume(self, control: str, value: int) -> None:
        """Clamp one channel to the slider range and apply it immediately."""
        volume = max(0, min(100, value))
        if self.volume[control] == volume:
            return
        self.volume[control] = volume
        self.dirty = True
        if control == "music" and self.music is not None:
            self.music.set_volume(volume / 100)
        elif control == "effects":
            self.apply_effects()

    def play(self, name: str, *, preview: bool = False) -> None:
        """Play a cue with short per-category spacing in busy battles."""
        cue = self.sounds.get(name)
        if cue is None or self.volume["effects"] == 0:
            return
        group = "fire" if name.startswith("fire_") else name
        now = monotonic()
        if not preview and now - self.last_played.get(group, -float("inf")) < MIN_SPACING.get(group, 0.):
            return
        self.last_played[group] = now
        try:
            if self.priority is not None and (name in PRIORITY_SOUNDS or preview):
                self.priority.play(cue)
            else:
                cue.play()
        except pg.error as error:
            logging.debug("Could not play %s: %s", name, error)

    def transition(self, paused=False):
        """Discard old cues and suspend only the looping soundtrack."""
        self.last_played.clear()
        if not pg.mixer.get_init():
            return
        for cue in self.sounds.values():
            cue.stop()
        if self.music is not None:
            if paused:
                self.music.pause()
            else:
                self.music.unpause()

    def save(self) -> None:
        """Store slider positions atomically when the player finishes adjusting them."""
        if not self.dirty or self.settings_path is None:
            return
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.settings_path.parent,
                prefix=".audio-", suffix=".tmp", delete=False,
            ) as stream:
                temporary = Path(stream.name)
                json.dump(dict(self.volume, ui_scale=self.ui_scale,
                               skip_sale_confirmation=self.skip_sale_confirmation), stream, indent=2)
                stream.write("\n")
            os.replace(temporary, self.settings_path)
            self.dirty = False
        except OSError as error:
            logging.warning("Cannot save audio settings: %s", error)
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    logging.debug("Cannot remove temporary audio settings file")
