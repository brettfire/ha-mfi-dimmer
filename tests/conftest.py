import pytest
import pytest_socket

import custom_components.mfi_dimmer.coordinator as coord

from .fakeswitch import FakeSwitch


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations, socket_enabled, monkeypatch):
    monkeypatch.setattr(coord, "RETRY_AFTER_SECONDS", 1)
    yield


@pytest.fixture
async def sw(socket_enabled):
    pytest_socket.enable_socket()
    s = await FakeSwitch().start()
    yield s
    await s.stop()
