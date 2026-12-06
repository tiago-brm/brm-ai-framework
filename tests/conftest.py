from __future__ import annotations

import os

import pytest

from mcp_engine.core import email_sender


def _envio_bloqueado(*args, **kwargs):
    raise email_sender.EmailSendError("envio real bloqueado nos testes")


email_sender._send_via_resend = _envio_bloqueado
email_sender._send_via_smtp = _envio_bloqueado


@pytest.fixture(autouse=True)
def _sem_avisos_reais(monkeypatch):
    for chave in list(os.environ):
        if "AVISOS_EMAIL" in chave:
            monkeypatch.delenv(chave)
    monkeypatch.setenv("BRM_ROTINAS", "off")
