# SPDX-License-Identifier: MIT
"""Cô lập HOME cho toàn bộ test, kể cả khi chạy riêng một module."""
import atexit
import os
import tempfile

_home = tempfile.TemporaryDirectory(prefix='ba-ai-os-tests-')
_keys = ['HOME', 'USERPROFILE', 'BA_AI_OS_HOME', 'GIT_CONFIG_NOSYSTEM', 'GIT_CONFIG_GLOBAL']
_previous = {key: os.environ.get(key) for key in _keys}
os.environ.update(HOME=_home.name, USERPROFILE=_home.name, BA_AI_OS_HOME=_home.name,
                  GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)


def _restore():
    for key, value in _previous.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    _home.cleanup()


atexit.register(_restore)
