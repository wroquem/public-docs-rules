"""Validate a request and resolve its project."""

import json
import sys
from pathlib import Path

import jsonschema

payload = json.load(sys.stdin)
schema = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
jsonschema.validate(
    payload["request"], schema, format_checker=jsonschema.FormatChecker()
)
project = payload["platform"]["projects"][payload["request"]["gp_project"]]
if not isinstance(project, dict) or not project.get("repository"):
    raise ValueError("Proyecto sin repositorio")
print(json.dumps(project))
