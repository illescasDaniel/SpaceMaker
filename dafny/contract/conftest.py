"""One server for each test module; each test starts from its own session and folders."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from api import Transfers
from servers import Server


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
	running = Server(tmp_path_factory.mktemp("server"))
	running.start()
	yield running
	running.stop()


@pytest.fixture
def transfers(server: Server, tmp_path: Path) -> Iterator[Transfers]:
	session = Transfers(server, tmp_path)
	yield session
	session.end()
