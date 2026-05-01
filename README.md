# Tank-Battle
Compete against AI or human in a classic tank battle.

## Setup

This project is set up to use a local virtual environment in `.venv`.

Create the environment with Python 3.13 and install dependencies:

```bash
/opt/homebrew/bin/python3.13 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

## Run

Start the game with the project environment:

```bash
./.venv/bin/python tank_battle.py
```

If you want to use the environment interactively in your shell:

```bash
source .venv/bin/activate
python tank_battle.py
```

## Notes

- `pygame` installs cleanly in the project venv with Python 3.13 on macOS.
- Homebrew's system-managed Python 3.14 may block global `pip install` and can force a source build of `pygame`.
