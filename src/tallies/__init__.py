"""tallies: verifiable answers over messy spreadsheets.

Public names are imported lazily so that `import tallies.reliability` stays free of the rest.
"""

__version__ = "0.1.0"
__all__ = ["Agent", "Answer", "Session", "ask"]


def __getattr__(name: str):
    if name in ("Agent", "Session", "ask"):
        from tallies import pipeline

        return getattr(pipeline, name)
    if name == "Answer":
        from tallies.types import Answer

        return Answer
    raise AttributeError(f"module 'tallies' has no attribute {name!r}")
