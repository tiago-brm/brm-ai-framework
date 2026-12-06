"""Cofre cifrado de credenciais configuradas por cliente."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Mapping

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NOME = re.compile(r"[A-Za-z0-9_\-]+")
_VERSAO = 1


class CofreIndisponivel(Exception):
    pass


def _chave_mestra(valor: str | None) -> bytes | None:
    if not valor:
        return None
    try:
        chave = base64.b64decode(valor, validate=True)
    except (ValueError, binascii.Error):
        return None
    return chave if len(chave) == 32 else None


class CofreCliente:
    def __init__(self, data_root: Path, client_id: str, chave_mestra: str | None = None) -> None:
        if not _NOME.fullmatch(client_id):
            raise ValueError(f"client_id inválido para cofre: {client_id!r}")
        self._path = Path(data_root) / client_id / "cofre_cliente.json"
        self._key = _chave_mestra(
            chave_mestra if chave_mestra is not None else os.getenv("BRM_CHAVE_MESTRA")
        )

    @property
    def disponivel(self) -> bool:
        return self._key is not None

    def _ler(self) -> dict[str, str]:
        if not self.disponivel:
            return {}
        if not self._path.is_file():
            return {}
        try:
            envelope = json.loads(self._path.read_text(encoding="utf-8"))
            if envelope.get("versao") != _VERSAO:
                raise ValueError("versão")
            nonce = base64.b64decode(envelope["nonce"], validate=True)
            cifra = base64.b64decode(envelope["cifra"], validate=True)
            plano = AESGCM(self._key).decrypt(nonce, cifra, None)
            dados = json.loads(plano)
            if not isinstance(dados, dict) or not all(
                _NOME.fullmatch(k) and isinstance(v, str) for k, v in dados.items()
            ):
                raise ValueError("conteúdo")
            return dados
        except (OSError, KeyError, TypeError, ValueError, binascii.Error, InvalidTag) as exc:
            raise CofreIndisponivel("cofre do cliente não pode ser aberto") from exc

    def get(self, nome: str) -> str | None:
        if not _NOME.fullmatch(nome):
            return None
        return self._ler().get(nome)

    def configurado(self, nome: str) -> bool:
        return self.get(nome) is not None

    def salvar(self, nome: str, valor: str) -> None:
        if not self.disponivel:
            raise CofreIndisponivel("BRM_CHAVE_MESTRA não está configurada")
        if not _NOME.fullmatch(nome) or not valor:
            raise ValueError("nome ou valor inválido")
        dados = self._ler()
        dados[nome] = valor
        self._gravar(dados)

    def remover(self, nome: str) -> bool:
        if not self.disponivel:
            raise CofreIndisponivel("BRM_CHAVE_MESTRA não está configurada")
        if not _NOME.fullmatch(nome):
            return False
        dados = self._ler()
        if nome not in dados:
            return False
        del dados[nome]
        self._gravar(dados)
        return True

    def _gravar(self, dados: Mapping[str, str]) -> None:
        assert self._key is not None
        plano = json.dumps(dict(dados), sort_keys=True, separators=(",", ":")).encode("utf-8")
        nonce = os.urandom(12)
        envelope = json.dumps(
            {
                "versao": _VERSAO,
                "nonce": base64.b64encode(nonce).decode("ascii"),
                "cifra": base64.b64encode(AESGCM(self._key).encrypt(nonce, plano, None)).decode(
                    "ascii"
                ),
            },
            separators=(",", ":"),
        )
        self._path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporario = tempfile.mkstemp(prefix=".cofre-", dir=self._path.parent)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as arquivo:
                arquivo.write(envelope)
                arquivo.flush()
                os.fsync(arquivo.fileno())
            os.replace(temporario, self._path)
            os.chmod(self._path, 0o600)
        finally:
            if os.path.exists(temporario):
                os.unlink(temporario)
