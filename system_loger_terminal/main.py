"""Command-line entry point."""
import argparse
import curses
from . import __version__
from .ui import run

def main():
    parser = argparse.ArgumentParser(description="Interactive systemd journal viewer")
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args()
    try:
        curses.wrapper(run)
    except KeyboardInterrupt:
        return
    except curses.error as exc:
        parser.exit(1, f"Terminal error: {exc}\n")

if __name__ == "__main__":
    main()
