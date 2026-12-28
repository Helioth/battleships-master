"""The two sounds of the game, computed from the formula of the Turbo Pascal version.

There, the speaker of the PC followed a falling cosine during the flight of the shell, then
stayed on its lowest note when a ship was hit.
"""

import math
import os
import shutil
import struct
import subprocess
import wave
from pathlib import Path

RATE = 22050


def _samples(hit):
    notes = [(1000 * math.cos(k * math.pi / 260), 0.001) for k in range(99)]
    if hit:
        notes += [(1000 * math.cos(127 * math.pi / 260) * 2.5, 0.004)] * 31
    phase, result = 0.0, []
    for frequency, duration in notes:
        for _ in range(int(RATE * duration)):
            phase += frequency / RATE
            result.append(4500 if phase % 1 < 0.5 else -4500)
    fade = min(200, len(result))
    for number in range(fade):
        result[-1 - number] = result[-1 - number] * number // fade
    return result


class Sound:
    def __init__(self):
        self.player = next(filter(None, map(shutil.which, ("pw-play", "paplay", "aplay"))), None)
        self.files, self.running = {}, []

    def _file(self, hit):
        if hit not in self.files:
            base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
            path = Path(base) / "battleships-master" / ("hit.wav" if hit else "miss.wav")
            path.parent.mkdir(parents=True, exist_ok=True)
            samples = _samples(hit)
            with wave.open(str(path), "wb") as output:
                output.setparams((1, 2, RATE, 0, "NONE", ""))
                output.writeframes(struct.pack(f"<{len(samples)}h", *samples))
            self.files[hit] = path
        return self.files[hit]

    def play(self, hit):
        """Never an error: a game without sound is still a game."""
        self.running = [process for process in self.running if process.poll() is None]
        if self.player and len(self.running) < 4:
            try:
                self.running.append(
                    subprocess.Popen(
                        [self.player, str(self._file(hit))],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                )
            except OSError:
                self.player = None
