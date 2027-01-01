"""What holds for every text that a seat writes for the record."""


def fault_of(text: str, what: str, longest: int) -> str | None:
    """Why the text cannot be stored, or None. It is never trimmed."""
    if not text.strip():
        return f"{what} needs a text"
    if "\0" in text:
        return f"{what} has no zero byte"
    if len(text) > longest:
        return (
            f"{what} has {longest:,} characters at most, and this one has {len(text):,}: "
            "write a shorter one"
        )
    return None
