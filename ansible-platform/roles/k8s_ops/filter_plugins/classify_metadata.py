"""Extrae referencias de manifiestos sin conservar sus contenidos."""
import re

import yaml


def classify_metadata(text, namespace):
    result = []
    try:
        for index, doc in enumerate(yaml.safe_load_all(text)):
            if doc is None:
                continue
            if not isinstance(doc, dict) or not isinstance(doc.get('metadata'), dict):
                raise ValueError('documento o metadata inválido')
            metadata = doc['metadata']
            result.append({'index': index, 'kind': doc.get('kind', ''),
                           'apiVersion': doc.get('apiVersion', ''),
                           'name': metadata.get('name', ''),
                           'namespace': metadata.get('namespace', namespace)})
    except (yaml.YAMLError, ValueError, TypeError):
        return {'valid': False, 'documents': []}
    return {'valid': True, 'documents': result}


def jinja_marker(text):
    markers = [("{{", "apertura de expresión"),
               ("{%", "apertura de bloque"),
               ("{#", "apertura de comentario")]
    found = next((label for marker, label in markers if marker in text), "")
    if found:
        return found
    if re.search(r"\$\{[^}]+\}", text):
        return "variable sin resolver"
    if re.search(r"<[^<>\s]+>", text):
        return "placeholder sin resolver"
    return ""


def jinja_marker_file(path):
    try:
        with open(path, encoding='utf-8') as source:
            return jinja_marker(source.read())
    except UnicodeDecodeError:
        return 'UTF-8 inválido'


class FilterModule:
    def filters(self):
        return {'k8s_classify_metadata': classify_metadata, 'k8s_jinja_marker': jinja_marker, 'k8s_jinja_marker_file': jinja_marker_file}
