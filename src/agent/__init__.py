"""Paket agent. Ekspor kelas utama agar bisa dipakai sebagai library:

    from agent import Agent
    agent = Agent()
    print(agent.run("Halo!"))
"""
from __future__ import annotations

from typing import Any

__all__ = ["Agent"]


def __getattr__(name: str) -> Any:
    """Impor `Agent` hanya saat benar-benar diminta.

    Sebelumnya `from .core import Agent` di sini membuat SETIAP impor
    submodul ringan (mis. `agent.config`, `agent.models`) ikut menarik
    seluruh inti agent beserta registry tool-nya. Akibatnya `bagas-ai
    version` dan layar pertama chat menunggu ~2 detik untuk pustaka yang
    belum tentu dipakai. Dengan PEP 562, `from agent import Agent` tetap
    bekerja, sementara `import agent.config` hanya memuat config.
    """
    if name == "Agent":
        from .core import Agent as _Agent

        globals()["Agent"] = _Agent
        return _Agent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
