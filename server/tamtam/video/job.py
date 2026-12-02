"""Un rendu, dans son propre processus : `python -m tamtam.video.job`, lancé par runner.py.

Lit la demande (JSON) sur l'entrée standard, puis écrit une ligne par étape : « P 40 » (progression), « OK » ou
« E message ». Ce processus est peu prioritaire et désigné en premier si la mémoire manque, pour que Tamtam et la
publication des posts continuent. Il ne reçoit aucun secret.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path


def step_aside() -> None:
    try:
        os.nice(10)
        Path("/proc/self/oom_score_adj").write_text("1000")
    except OSError:
        pass


def say(line: str) -> None:
    print(" ".join(line.split()), flush=True)


def main() -> None:
    step_aside()
    from .clips import ClipError
    from .render import RenderError, render
    from .scenario import Scenario

    job = json.loads(sys.stdin.read())
    try:
        asyncio.run(render(job["project"], Scenario(**job["scenario"]), job["media"], Path(job["folder"]),
                           Path(job["out"]), lambda p: say(f"P {p}"), job.get("music"),
                           job.get("look")))
        say("OK")
    except (RenderError, ClipError) as exc:
        say(f"E {str(exc)[:300]}")
    except Exception as exc:  # noqa: BLE001 - la cause technique va dans le journal, pas à l'écran
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        say("X")


if __name__ == "__main__":
    main()
