#!/usr/bin/env python3
"""Refresh the `schemaDefs` collection variable from the running API's OpenAPI spec.

Run after changing response models:  python3 postman/update_schemas.py [http://localhost:8000]
Standard library only.
"""

import json
import pathlib
import sys
import urllib.request

API = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
COLLECTION = pathlib.Path(__file__).with_name("shop.postman_collection.json")


def strip(node):
    # Postman's JSON-schema validator doesn't know OpenAPI formats such as "password",
    # and refs must point into "definitions"
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key in ("format", "contentMediaType"):
                continue
            if key == "$ref":
                value = value.replace("#/components/schemas/", "#/definitions/")
            out[key] = strip(value)
        return out
    if isinstance(node, list):
        return [strip(v) for v in node]
    return node


with urllib.request.urlopen(f"{API}/openapi.json") as resp:
    spec = json.load(resp)

collection = json.loads(COLLECTION.read_text())
schemas = strip(spec["components"]["schemas"])
for variable in collection["variable"]:
    if variable["key"] == "schemaDefs":
        variable["value"] = json.dumps(schemas, separators=(",", ":"))
        break
else:
    sys.exit("schemaDefs variable not found in the collection")

COLLECTION.write_text(json.dumps(collection, ensure_ascii=False, indent=2) + "\n")
print(f"schemaDefs updated: {len(schemas)} schemas from {spec['info']['title']} {spec['info']['version']}")
