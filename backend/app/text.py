"""Text users type or paste, before the visible-character checks (names, titles, comments, reasons)."""

# Text pasted from Word or a PDF carries no-break and other Unicode spaces, line and paragraph separators and soft
# hyphens. str.isprintable() refuses them, so they read as plain spaces and line breaks; soft hyphens are dropped.
_PASTED = {c: " " for c in (0xA0, 0x1680, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000)} | {
    0x2028: "\n", 0x2029: "\n", 0xAD: None,
}


def plain(text: str) -> str:
    return text.translate(_PASTED)
