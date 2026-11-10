import json
from typing import Any


def format_event(name: str, data: dict[str, Any]) -> str:
    """Serialize one Server-Sent Event (`event:` + single-line JSON `data:`)."""
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
