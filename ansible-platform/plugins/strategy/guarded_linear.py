"""Validate deployment variable origins before scheduling any task."""

from ansible.plugins.loader import lookup_loader
from ansible.plugins.strategy.linear import StrategyModule as LinearStrategy


class StrategyModule(LinearStrategy):
    """Run the standard linear strategy after the controller-side check."""

    def run(self, iterator, play_context):
        lookup = lookup_loader.get("connection_origin", loader=self._loader)
        if lookup is None:
            from ansible.errors import AnsibleError

            raise AnsibleError("No se puede verificar el origen de la conexión.")
        lookup.run(["check"])
        return super().run(iterator, play_context)
