import base64
import os
import stat

import pytest

from mcp_engine.core.cofre_cliente import CofreCliente, CofreIndisponivel
from mcp_engine.core.executor import SecretStore


def chave(byte: int) -> str:
    return base64.b64encode(bytes([byte]) * 32).decode("ascii")


def test_cofre_cifra_e_roundtrip_por_cliente(tmp_path) -> None:
    cofre = CofreCliente(tmp_path, "clinica", chave(1))
    cofre.salvar("agenda_api_key", "segredo-de-teste")

    arquivo = tmp_path / "clinica" / "cofre_cliente.json"
    assert "segredo-de-teste" not in arquivo.read_text()
    assert stat.S_IMODE(arquivo.stat().st_mode) == 0o600
    assert cofre.get("agenda_api_key") == "segredo-de-teste"


def test_chave_errada_recusa_e_store_cai_no_legado(tmp_path, monkeypatch) -> None:
    CofreCliente(tmp_path, "clinica", chave(1)).salvar("agenda_api_key", "do-cofre")
    with pytest.raises(CofreIndisponivel):
        CofreCliente(tmp_path, "clinica", chave(2)).get("agenda_api_key")

    monkeypatch.setenv("BRM_CHAVE_MESTRA", chave(1))
    monkeypatch.setenv("BRM_SECRET_CLINICA_AGENDA_API_KEY", "legado")
    store = SecretStore(tmp_path / "segredos", data_root=tmp_path).for_client("clinica")
    assert store.get("agenda_api_key") == "do-cofre"
    os.environ.pop("BRM_CHAVE_MESTRA", None)
    assert store.get("agenda_api_key") == "legado"
