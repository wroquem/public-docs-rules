"""Actualiza un Vault en el nodo de control bajo bloqueo exclusivo."""
import fcntl
import os
import stat
import tempfile

import yaml
from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible.parsing.vault import VaultLib, is_encrypted


class _VaultDumper(yaml.SafeDumper):
    pass


_VaultDumper.add_multi_representer(str, yaml.SafeDumper.represent_str)


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        path = os.path.realpath(self._task.args['file'])
        directory = os.path.dirname(path)
        temporary = None
        lock = None
        message = 'Ansible Vault: escritura fallida.'
        try:
            # El directorio permanece estable al reemplazar el archivo y no deja archivos de bloqueo.
            try:
                lock = os.open(directory, os.O_RDONLY)
            except OSError:
                raise ValueError('Ansible Vault: archivo ausente o ilegible.') from None
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                with open(path, 'rb') as source:
                    original = os.fstat(source.fileno())
                    encrypted = source.read()
            except OSError:
                raise ValueError('Ansible Vault: archivo ausente o ilegible.') from None
            if not is_encrypted(encrypted):
                raise ValueError('Ansible Vault: archivo no cifrado.')
            vault = VaultLib(self._loader._vault.secrets)
            try:
                plaintext, vault_id, secret = vault.decrypt_and_get_vault_id(encrypted)
            except AnsibleError:
                raise ValueError('Ansible Vault: contraseña inválida o descifrado fallido.') from None
            try:
                data = yaml.safe_load(plaintext)
                if not isinstance(data, dict) or not isinstance(data.get('secrets'), dict):
                    raise ValueError
                changed = False
                for name, location in self._task.args['requests'].items():
                    route, key = location.split('#', 1)
                    entry = data['secrets'].setdefault(route, {})
                    if not isinstance(entry, dict):
                        raise ValueError
                    value = self._task.args['values'][name]
                    if key not in entry or entry[key] != value:
                        entry[key] = value
                        changed = True
            except (yaml.YAMLError, ValueError, KeyError, TypeError):
                raise ValueError('Ansible Vault: formato inválido.') from None
            if changed and not self._play_context.check_mode:
                ciphertext = vault.encrypt(yaml.dump(data, Dumper=_VaultDumper, allow_unicode=True).encode(), secret=secret, vault_id=vault_id)
                fd, temporary = tempfile.mkstemp(prefix='.secrets-ops-', dir=directory)
                with os.fdopen(fd, 'wb') as target:
                    try:
                        os.fchown(target.fileno(), original.st_uid, original.st_gid)
                    except OSError:
                        pass
                    os.fchmod(target.fileno(), stat.S_IMODE(original.st_mode))
                    target.write(ciphertext)
                    target.flush()
                    os.fsync(target.fileno())
                os.replace(temporary, path)
                temporary = None
            result.update(changed=changed)
        except ValueError as exc:
            result.update(failed=True, msg=str(exc))
        except (OSError, AnsibleError, yaml.YAMLError):
            result.update(failed=True, msg=message)
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
            if lock is not None:
                os.close(lock)
        return result
