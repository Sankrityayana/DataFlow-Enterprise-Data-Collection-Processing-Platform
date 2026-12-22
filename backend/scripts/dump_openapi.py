"""Writes docs/api-specification.md from the live OpenAPI schema."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app  # noqa: E402

TARGET = Path(__file__).resolve().parents[2] / "docs" / "api-specification.md"


def render(schema: dict) -> str:
    lines = [
        "# API specification",
        "",
        "Generated from the running application. Regenerate with",
        "`python backend/scripts/dump_openapi.py` rather than editing by hand.",
        "",
        f"Version {schema.get('info', {}).get('version', '')}.",
        "",
        "Every response uses one envelope:",
        "",
        "```json",
        '{"success": true, "data": {}, "message": ""}',
        '{"success": false, "error": {"code": "", "message": "", "field": null}}',
        "```",
        "",
        "Writes are cookie-authenticated and require an `X-CSRF-Token` header matching the",
        "`csrf_token` cookie.",
        "",
    ]
    for path in sorted(schema.get("paths", {})):
        operations = schema["paths"][path]
        lines.append(f"## `{path}`")
        lines.append("")
        for method, operation in sorted(operations.items()):
            summary = operation.get("summary") or operation.get("operationId") or ""
            lines.append(f"- **{method.upper()}** — {summary}")
            params = operation.get("parameters", [])
            for param in params:
                lines.append(f"  - query `{param['name']}`")
            body = operation.get("requestBody", {}).get("content", {})
            for content_type in body:
                lines.append(f"  - body `{content_type}`")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    schema = create_app().openapi()
    TARGET.write_text(render(schema), encoding="utf-8")
    print(f"wrote {TARGET} ({len(schema.get('paths', {}))} paths)")


if __name__ == "__main__":
    main()
