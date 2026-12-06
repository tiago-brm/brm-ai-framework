from __future__ import annotations

import json
import os
from pathlib import Path

MAX_LOGO_BYTES = 1_048_576
_VARIANTS = frozenset({"light", "dark"})
_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
}


class MarcaInvalida(ValueError):
    pass


def detectar_tipo(conteudo: bytes) -> tuple[str, str]:
    if conteudo.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", _TYPES["png"]
    if len(conteudo) >= 3 and conteudo[:3] == b"\xff\xd8\xff":
        return "jpg", _TYPES["jpg"]
    if len(conteudo) >= 12 and conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP":
        return "webp", _TYPES["webp"]
    raise MarcaInvalida("Envie uma imagem PNG, JPG ou WebP válida.")


class MarcaClienteStore:
    def __init__(self, data_root: Path, client_id: str) -> None:
        self._root = Path(data_root) / client_id / "marca"
        self._metadata = self._root / "marca.json"

    def ler(self) -> dict[str, str | bool | None]:
        try:
            data = json.loads(self._metadata.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        nome = data.get("nome_exibicao")
        return {
            "nome_exibicao": nome if isinstance(nome, str) and nome.strip() else None,
            "logo_light": self._arquivo("light") is not None,
            "logo_dark": self._arquivo("dark") is not None,
        }

    def definir_nome(self, nome: str | None) -> dict[str, str | bool | None]:
        valor = nome.strip() if nome else None
        self._root.mkdir(parents=True, exist_ok=True)
        data = {"nome_exibicao": valor}
        temporario = self._metadata.with_suffix(".tmp")
        temporario.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(temporario, self._metadata)
        return self.ler()

    def salvar_logo(self, variante: str, conteudo: bytes) -> dict[str, str | bool | None]:
        self._validar_variante(variante)
        if len(conteudo) > MAX_LOGO_BYTES:
            raise MarcaInvalida("A imagem deve ter no máximo 1 MB.")
        extensao, _ = detectar_tipo(conteudo)
        self._root.mkdir(parents=True, exist_ok=True)
        for arquivo in self._root.glob(f"logo-{variante}.*"):
            arquivo.unlink()
        destino = self._root / f"logo-{variante}.{extensao}"
        temporario = destino.with_suffix(f".{extensao}.tmp")
        temporario.write_bytes(conteudo)
        os.replace(temporario, destino)
        return self.ler()

    def remover_logo(self, variante: str) -> dict[str, str | bool | None]:
        self._validar_variante(variante)
        for arquivo in self._root.glob(f"logo-{variante}.*"):
            arquivo.unlink()
        return self.ler()

    def logo(self, variante: str) -> tuple[bytes, str] | None:
        self._validar_variante(variante)
        arquivo = self._arquivo(variante)
        if arquivo is None and variante == "dark":
            arquivo = self._arquivo("light")
        if arquivo is None:
            return None
        conteudo = arquivo.read_bytes()
        _, media_type = detectar_tipo(conteudo)
        return conteudo, media_type

    def _arquivo(self, variante: str) -> Path | None:
        for extensao in _TYPES:
            candidato = self._root / f"logo-{variante}.{extensao}"
            if candidato.is_file():
                return candidato
        return None

    @staticmethod
    def _validar_variante(variante: str) -> None:
        if variante not in _VARIANTS:
            raise MarcaInvalida("Variante de logo inválida.")
