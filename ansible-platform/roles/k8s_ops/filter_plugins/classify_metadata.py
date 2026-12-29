"""Extrae referencias de manifiestos sin conservar sus contenidos."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

import yaml


def classify_metadata(text: str, namespace: str) -> dict[str, Any]:
    result: list[dict[str, Any]] = []
    try:
        for index, doc in enumerate(yaml.safe_load_all(text)):
            if doc is None:
                continue
            if not isinstance(doc, dict) or not isinstance(doc.get("metadata"), dict):
                raise TypeError("documento o metadata inválido")
            metadata = doc["metadata"]
            result.append(
                {
                    "index": index,
                    "kind": doc.get("kind", ""),
                    "apiVersion": doc.get("apiVersion", ""),
                    "name": metadata.get("name", ""),
                    "namespace": metadata.get("namespace", namespace),
                }
            )
    except (yaml.YAMLError, ValueError, TypeError):
        return {"valid": False, "documents": []}
    return {"valid": True, "documents": result}


def jinja_marker(text: str, reject_jinja: bool = True) -> str:
    markers = [
        ("{{", "apertura de expresión"),
        ("{%", "apertura de bloque"),
        ("{#", "apertura de comentario"),
    ]
    found = next(
        (label for marker, label in markers if reject_jinja and marker in text), ""
    )
    if found:
        return found
    if re.search(r"\$\{[^}]+\}", text):
        return "variable sin resolver"
    if re.search(r"<[^<>\s]+>", text):
        return "placeholder sin resolver"
    return ""


def _decode(content_b64: str) -> str | None:
    """Texto UTF-8 de un contenido slurp (base64); None si no es UTF-8 válido."""
    try:
        return base64.b64decode(content_b64, validate=True).decode("utf-8")
    except (UnicodeDecodeError, binascii.Error):
        return None


def jinja_marker_b64(content_b64: str, reject_jinja: bool = True) -> str:
    text = _decode(content_b64)
    return "UTF-8 inválido" if text is None else jinja_marker(text, reject_jinja)


def classify_metadata_b64(content_b64: str, namespace: str) -> dict[str, Any]:
    text = _decode(content_b64)
    if text is None:
        return {"valid": False, "documents": []}
    return classify_metadata(text, namespace)


class FilterModule:
    def filters(self) -> dict[str, Any]:
        return {
            "k8s_classify_metadata": classify_metadata,
            "k8s_classify_metadata_b64": classify_metadata_b64,
            "k8s_jinja_marker": jinja_marker,
            "k8s_jinja_marker_b64": jinja_marker_b64,
        }
