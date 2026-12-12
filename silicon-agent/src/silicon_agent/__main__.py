"""Callable module entry point; importing silicon_agent never starts a client."""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
