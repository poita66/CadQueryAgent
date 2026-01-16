"""Kitty graphics protocol support for inline images."""

import base64
import sys
from pathlib import Path


def kitty_graphics_escape(
    data: bytes,
    width: int | None = None,
    height: int | None = None,
    columns: int | None = None,
    rows: int | None = None,
) -> str:
    """
    Generate Kitty graphics protocol escape sequence for image display.

    Args:
        data: PNG image data
        width: Scale to this width in pixels
        height: Scale to this height in pixels
        columns: Display width in terminal columns
        rows: Display height in terminal rows

    Returns:
        Escape sequence string to display the image
    """
    # Base64 encode the image data
    b64_data = base64.standard_b64encode(data).decode("ascii")

    # Build control parameters
    # a=T : action = transmit and display
    # f=100 : format = PNG
    # t=d : transmission = direct
    params = ["a=T", "f=100", "t=d"]

    if columns:
        params.append(f"c={columns}")
    if rows:
        params.append(f"r={rows}")
    if width:
        params.append(f"w={width}")
    if height:
        params.append(f"h={height}")

    control = ",".join(params)

    # Kitty graphics protocol uses chunked transmission for large images
    # Each chunk is max 4096 bytes of base64 data
    chunks = []
    chunk_size = 4096

    for i in range(0, len(b64_data), chunk_size):
        chunk = b64_data[i : i + chunk_size]
        is_last = i + chunk_size >= len(b64_data)

        if i == 0:
            # First chunk includes control data
            if is_last:
                chunks.append(f"\x1b_G{control};{chunk}\x1b\\")
            else:
                chunks.append(f"\x1b_G{control},m=1;{chunk}\x1b\\")
        else:
            # Continuation chunks
            if is_last:
                chunks.append(f"\x1b_Gm=0;{chunk}\x1b\\")
            else:
                chunks.append(f"\x1b_Gm=1;{chunk}\x1b\\")

    return "".join(chunks)


def display_image_kitty(
    image_path: Path,
    columns: int | None = None,
    rows: int | None = None,
) -> str:
    """
    Generate escape sequence to display an image file using Kitty protocol.

    Args:
        image_path: Path to PNG image file
        columns: Display width in terminal columns
        rows: Display height in terminal rows

    Returns:
        Escape sequence string
    """
    if not image_path.exists():
        return ""

    data = image_path.read_bytes()
    return kitty_graphics_escape(data, columns=columns, rows=rows)


def is_kitty_terminal() -> bool:
    """Check if running in Kitty terminal."""
    import os

    term = os.environ.get("TERM", "")
    term_program = os.environ.get("TERM_PROGRAM", "")
    kitty_window_id = os.environ.get("KITTY_WINDOW_ID", "")

    return "kitty" in term.lower() or "kitty" in term_program.lower() or bool(kitty_window_id)


class KittyImage:
    """
    A Rich renderable that displays an image using Kitty graphics protocol.

    This can be used with Rich's Console or Textual's widgets.
    """

    def __init__(
        self,
        image_path: Path | None = None,
        image_data: bytes | None = None,
        columns: int = 40,
        rows: int = 10,
        placeholder: str = "[No image]",
    ) -> None:
        self.image_path = image_path
        self.image_data = image_data
        self.columns = columns
        self.rows = rows
        self.placeholder = placeholder

    def __rich_console__(self, console, options):
        """Render for Rich console."""
        from rich.segment import Segment, ControlType
        from rich.style import Style

        # Get image data
        data = self.image_data
        if data is None and self.image_path and self.image_path.exists():
            data = self.image_path.read_bytes()

        if data is None:
            # No image - show placeholder
            yield Segment(self.placeholder, Style(dim=True))
            return

        if not is_kitty_terminal():
            # Not in Kitty - show file path
            if self.image_path:
                yield Segment(f"[{self.image_path.name}]", Style(dim=True))
            else:
                yield Segment("[Image]", Style(dim=True))
            return

        # Generate Kitty escape sequence
        escape_seq = kitty_graphics_escape(
            data,
            columns=self.columns,
            rows=self.rows,
        )

        # Output the escape sequence as a control segment
        # Control segments bypass Rich's processing
        yield Segment.control(escape_seq)
        # Add newlines to reserve space for the image
        for _ in range(self.rows):
            yield Segment("\n")

    def __rich_measure__(self, console, options):
        """Return the width measurement for Rich layout."""
        from rich.measure import Measurement

        return Measurement(self.columns, self.columns)
