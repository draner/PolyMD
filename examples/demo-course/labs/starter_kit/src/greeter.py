"""Starter module for POLY-101 Lab 1."""


def format_greeting(name: str) -> str:
    """Return a clean greeting string for a learner name."""
    cleaned = " ".join(name.split())
    return f"Hello, {cleaned or 'learner'}!"


if __name__ == "__main__":
    print(format_greeting("PolyMD Author"))
