"""Reject connection settings supplied through Ansible extra variables."""

from collections.abc import Mapping

from ansible import context
from ansible.errors import AnsibleError
from ansible.plugins.lookup import LookupBase
from ansible.utils.vars import load_extra_vars


class LookupModule(LookupBase):
    """Inspect the controller's parsed extra variables before connecting."""

    def run(self, terms, variables=None, **kwargs):
        if "extra_vars" not in context.CLIARGS:
            raise AnsibleError(
                "No se puede determinar el origen de las variables de conexión."
            )
        try:
            extra = load_extra_vars(self._loader)
        except Exception:  # noqa: BLE001  # Falla cerrada sin revelar valores.
            raise AnsibleError(
                "No se puede determinar el origen de las variables de conexión."
            ) from None
        if not isinstance(extra, Mapping):
            raise AnsibleError(
                "No se puede determinar el origen de las variables de conexión."
            )
        forbidden = {
            "deploy_k8s_cluster",
            "deploy_k8s_namespace",
            "deploy_k8s_credentials",
        }
        if forbidden.intersection(extra) or any(
            key.startswith(
                (
                    "__",
                    "k8s_inventory_",
                    "k8s_ops_",
                    "preflight_",
                    "lock_ops_",
                    "file_ops_",
                    "archive_ops_",
                    "deploy_record_",
                )
            )
            or key
            in {
                "groups",
                "hostvars",
                "inventory_hostname",
                "playbook_dir",
                "ansible_connection",
                "ansible_host",
                "ansible_user",
                "ansible_port",
                "ansible_become",
                "ansible_become_user",
                "ansible_strategy",
            }
            for key in extra
            if isinstance(key, str)
        ):
            raise AnsibleError(
                "Las variables de conexión deben definirse solo en group_vars del inventario; "
                "no se permiten en extra-vars ni en el archivo de estrategia."
            )
        return [True]
