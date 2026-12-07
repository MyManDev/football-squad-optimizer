"""One-release import hooks supplied by the package root.

Inner modules expose their former names without importing the adapter that now owns
them. Application code gets its readers directly from the composition root.
"""

from collections.abc import Callable
from typing import Any

document_exports: Callable[[dict[str, Any]], tuple[Callable[[str], Any], Callable[[], list[str]]]]
