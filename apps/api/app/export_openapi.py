"""Write the OpenAPI document to stdout: `python -m app.export_openapi > openapi.json`."""

import json
import sys

from app.main import create_app

json.dump(create_app().openapi(), sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
sys.stdout.write("\n")
