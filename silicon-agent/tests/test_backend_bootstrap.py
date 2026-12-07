"""Verify the sole backend assembly edit without changing backend sources."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'silicon-civilization-backend'))

from fastapi.testclient import TestClient
from backend.app import main
from backend.app.demo import ManualTime


def test_absent_module_preserves_original_backend_and_acceptance_page():
    with patch.object(main, 'find_spec', return_value=None) as find:
        app = main.create_app(ManualTime())
    find.assert_called_once_with('silicon_agent')
    with TestClient(app) as client:
        assert client.get('/api/health').json() == {'status': 'ok'}
        assert 'id="verify"' in client.get('/').text
        assert client.get('/api/agent-integration/status').status_code == 404
        state = client.get('/api/runs/current').json()
        assert state['status'] == 'READY'
        with client.websocket_connect('/ws/runs/current') as ws:
            assert ws.receive_json() == {'type': 'snapshot', 'snapshot': state}


def test_broken_installed_module_does_not_silently_fall_back():
    with patch.object(main, 'find_spec', return_value=object()), patch(
        'silicon_agent.integration.backend_runtime.install',
        side_effect=RuntimeError('broken installed integration'),
    ):
        with pytest.raises(RuntimeError, match='broken installed integration'):
            main.create_app(ManualTime())


def test_missing_installed_runtime_dependency_does_not_silently_fall_back():
    with patch.object(main, 'find_spec', return_value=object()), patch(
        'silicon_agent.integration.backend_runtime.install',
        side_effect=ModuleNotFoundError('missing installed runtime dependency'),
    ):
        with pytest.raises(ModuleNotFoundError, match='missing installed runtime dependency'):
            main.create_app(ManualTime())
