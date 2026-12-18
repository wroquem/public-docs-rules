# -*- coding: utf-8 -*-
# Callback del laboratorio: log estructurado (JSON Lines) de cada corrida de Ansible.
# Una línea por tarea y por host (event=task) y una de resumen por corrida (event=run_summary).
# Lo lee el OpenTelemetry Collector (receiver filelog) y lo centraliza en Loki; ver ADR-005.
from __future__ import annotations

DOCUMENTATION = r"""
name: lab_json_log
type: notification
short_description: Log JSON Lines por tarea y host, con el trace_id de la traza de Jaeger
description:
  - Escribe una línea JSON por tarea y host y una línea de resumen por corrida.
  - Nunca vuelca argumentos ni resultados completos; respeta no_log y enmascara secretos.
  - El trace_id se toma de la variable TRACEPARENT (W3C), la misma que usa el callback
    community.general.opentelemetry como padre de la traza.
requirements:
  - Habilitarlo con callbacks_enabled (ansible.cfg) o ANSIBLE_CALLBACKS_ENABLED.
options:
  enabled:
    description: Escribir el log JSON. Con false el callback no hace nada.
    type: bool
    default: true
    env:
      - name: LAB_JSON_LOG
    ini:
      - section: callback_lab_json_log
        key: enabled
  path:
    description: Archivo de salida. Vacío, usa logs/<fecha>-<run_id>.jsonl.
    type: str
    default: ''
    env:
      - name: LAB_JSON_LOG_PATH
    ini:
      - section: callback_lab_json_log
        key: path
  directory:
    description: Carpeta del log cuando no se indica path.
    type: str
    default: ''
    env:
      - name: LAB_JSON_LOG_DIR
    ini:
      - section: callback_lab_json_log
        key: directory
  run_id:
    description: Identificador de la corrida (lo fija tools/run-playbook.sh).
    type: str
    default: ''
    env:
      - name: ANSIBLE_RUN_ID
  environment:
    description: Entorno de la corrida (dev, qa, prod).
    type: str
    default: dev
    env:
      - name: LAB_ENV
  traceparent:
    description: Cabecera W3C traceparent (00-<32 hex>-<16 hex>-<2 hex>) de la que sale el trace_id.
    type: str
    default: ''
    env:
      - name: TRACEPARENT
  max_error:
    description: Largo máximo del mensaje de error.
    type: int
    default: 300
    env:
      - name: LAB_JSON_LOG_MAX_ERROR
"""

import getpass
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone

from ansible.plugins.callback import CallbackBase

_TRACEPARENT = re.compile(r'^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$')
# Mismos patrones que filtrar() del lanzador: NOMBRE=valor sensible, "token": "...", tokens conocidos.
_SENSIBLE = re.compile(
    r'(?i)\b([A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSWD|CLIENT_ID|PROJECT_ID|API_KEY)[A-Z0-9_]*'
    r'\s*[=:]\s*)("?)[^\s"\',;]+')
_JSON_SENSIBLE = re.compile(
    r'(?i)("[A-Za-z0-9_]*(?:token|secret|password|passwd|api_key)[A-Za-z0-9_]*"\s*:\s*")[^"]*')
_TOKENS = re.compile(r'\b(gh[pousr]_[A-Za-z0-9]{20,}|github[_]pat_[A-Za-z0-9_]{20,}|hvs\.[A-Za-z0-9_-]{20,})')
CENSURADO = 'censurado'


def enmascarar(texto: str) -> str:
    """Tapa valores sensibles de un texto."""
    texto = _TOKENS.sub('***', texto)
    texto = _JSON_SENSIBLE.sub(lambda m: f'{m.group(1)}***', texto)
    return _SENSIBLE.sub(lambda m: f'{m.group(1)}{m.group(2)}***', texto)


# regla de LAB_LOGS_DIR (contrato v2.7)
def logs_root():
    if os.environ.get('LAB_LOGS_DIR'):
        return os.environ['LAB_LOGS_DIR']
    if os.path.isdir('/var/log/laboratorio-ansible'):
        return '/var/log/laboratorio-ansible'
    raiz = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..'))
    if os.path.isdir(os.path.join(raiz, 'provisioning')):
        return os.path.join(raiz, 'logs')
    return os.path.join(os.environ.get('TMPDIR') or '/tmp', 'laboratorio-ansible-logs')


def trace_id_de(traceparent: str) -> str:
    """trace_id (32 hex) de una cabecera traceparent válida; vacío si no lo es."""
    m = _TRACEPARENT.match((traceparent or '').strip().lower())
    return m.group(1) if m else ''


def ahora_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = 'notification'
    CALLBACK_NAME = 'lab_json_log'
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, display=None):
        super().__init__(display=display)
        self._activo = False
        self._archivo = None
        self._ruta = ''
        self._playbook = ''
        self._inicio_corrida = time.monotonic()
        self._inicios: dict = {}
        self._base: dict = {}
        self._max_error = 300

    # ------------------------------------------------------------ configuración y salida
    def set_options(self, task_keys=None, var_options=None, direct=None):
        super().set_options(task_keys=task_keys, var_options=var_options, direct=direct)
        self._activo = bool(self.get_option('enabled'))
        self._max_error = max(20, int(self.get_option('max_error')))
        run_id = self.get_option('run_id') or str(uuid.uuid4())
        self._base = {
            'trace_id': trace_id_de(self.get_option('traceparent')),
            'run_id': run_id,
            'environment': self.get_option('environment'),
            'user': getpass.getuser() if _tiene_usuario() else os.environ.get('USER', ''),
        }
        ruta = self.get_option('path')
        if not ruta:
            fecha = datetime.now().strftime('%Y%m%dT%H%M%S')
            ruta = os.path.join(self.get_option('directory') or os.path.join(logs_root(), 'ansible'), f'{fecha}-{run_id}.jsonl')
        self._ruta = ruta

    def _escribir(self, datos: dict) -> None:
        if not self._activo:
            return
        try:
            if self._archivo is None:
                carpeta = os.path.dirname(self._ruta)
                if carpeta:
                    os.makedirs(carpeta, mode=0o755, exist_ok=True)
                self._archivo = open(self._ruta, 'a', encoding='utf-8')  # noqa: SIM115
                os.chmod(self._ruta, 0o644)  # el collector (uid 10001) lo lee
            self._archivo.write(json.dumps(datos, ensure_ascii=False) + '\n')
            self._archivo.flush()
        except OSError as e:
            self._activo = False  # un log que no se puede escribir no debe romper la corrida
            self._display.warning(f'lab_json_log desactivado: {e}')

    # ------------------------------------------------------------ eventos
    def v2_playbook_on_start(self, playbook):
        self._inicio_corrida = time.monotonic()
        nombre = os.path.basename(getattr(playbook, '_file_name', '') or '')
        nombre = os.path.splitext(nombre)[0]
        # ansible -m ...: Ansible usa un playbook interno __adhoc_playbook__.
        self._playbook = 'adhoc' if nombre == '__adhoc_playbook__' else nombre

    def v2_playbook_on_task_start(self, task, is_conditional):
        self._inicios[(task._uuid, None)] = time.monotonic()

    def v2_runner_on_start(self, host, task):
        self._inicios[(task._uuid, host.name)] = time.monotonic()

    def _error(self, result) -> str:
        datos = result._result
        if result._task.no_log or datos.get('_ansible_no_log') or 'censored' in datos:
            return CENSURADO
        texto = datos.get('msg') or datos.get('stderr') or datos.get('exception') or ''
        if not isinstance(texto, str):
            texto = str(texto)
        lineas = [x for x in texto.strip().splitlines() if x.strip()]
        corto = enmascarar(lineas[0] if lineas else 'sin mensaje')
        return corto[: self._max_error]

    def _tarea(self, result, status: str, con_error: bool = False) -> None:
        task, host = result._task, result._host.name
        inicio = self._inicios.pop((task._uuid, host), None) or self._inicios.get((task._uuid, None))
        duracion = int((time.monotonic() - inicio) * 1000) if inicio else 0
        rol = task._role.get_name() if getattr(task, '_role', None) else ''
        linea = {
            'timestamp': ahora_iso(), 'event': 'task', **self._base,
            'playbook': self._playbook, 'role': rol, 'task': task.get_name(), 'host': host,
            'status': status, 'duration_ms': duracion,
            'error': self._error(result) if con_error else '',
        }
        self._escribir(linea)

    def v2_runner_on_ok(self, result):
        self._tarea(result, 'changed' if result._result.get('changed') else 'ok')

    def v2_runner_on_failed(self, result, ignore_errors=False):
        self._tarea(result, 'failed', con_error=True)

    def v2_runner_on_skipped(self, result):
        self._tarea(result, 'skipped')

    def v2_runner_on_unreachable(self, result):
        self._tarea(result, 'unreachable', con_error=True)

    def v2_playbook_on_stats(self, stats):
        hosts = {}
        for h in sorted(stats.processed.keys()):
            s = stats.summarize(h)
            hosts[h] = {k: s.get(k, 0) for k in ('ok', 'changed', 'failures', 'unreachable', 'skipped', 'rescued', 'ignored')}
        malos = any(v['failures'] or v['unreachable'] for v in hosts.values())
        self._escribir({
            'timestamp': ahora_iso(), 'event': 'run_summary', **self._base,
            'playbook': self._playbook, 'status': 'failed' if malos else 'ok',
            'duration_ms': int((time.monotonic() - self._inicio_corrida) * 1000), 'hosts': hosts,
        })
        if self._archivo is not None:
            self._archivo.close()
            self._archivo = None


def _tiene_usuario() -> bool:
    try:
        getpass.getuser()
        return True
    except (KeyError, OSError, ImportError):
        return False
