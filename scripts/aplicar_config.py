from __future__ import annotations

import argparse
import difflib
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen


def _arquivos_versionados(repo: Path, client_id: str) -> list[Path]:
    resultado = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "ls-files",
            "-z",
            "--",
            f"clients/{client_id}/config",
            f"clients/{client_id}/vault/_modelos",
        ],
        check=True,
        capture_output=True,
    )
    return [Path(item) for item in resultado.stdout.decode().split("\0") if item]


def _mostrar_diferencas(repo: Path, destino: Path, arquivos: list[Path]) -> None:
    for relativo in arquivos:
        origem = repo / relativo
        atual = destino / relativo.relative_to("clients")
        if origem.read_bytes() == (atual.read_bytes() if atual.is_file() else b""):
            continue
        try:
            antes = atual.read_text().splitlines(keepends=True) if atual.is_file() else []
            depois = origem.read_text().splitlines(keepends=True)
        except UnicodeDecodeError:
            print(f"arquivo binário: {relativo}")
            continue
        print("".join(difflib.unified_diff(antes, depois, str(atual), str(origem))))


def _backup(destino: Path, client_id: str) -> None:
    raiz = destino / client_id
    backup = raiz / ".config-backups" / time.strftime("%Y%m%d-%H%M%S")
    for relativo in (Path("config"), Path("vault") / "_modelos"):
        origem = raiz / relativo
        if origem.exists():
            shutil.copytree(origem, backup / relativo, dirs_exist_ok=True)


def _copiar(repo: Path, destino: Path, arquivos: list[Path]) -> None:
    for relativo in arquivos:
        origem = repo / relativo
        alvo = destino / relativo.relative_to("clients")
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origem, alvo)


def _health(url: str) -> None:
    with urlopen(url, timeout=10) as resposta:
        if resposta.status != 200:
            raise RuntimeError(f"health retornou {resposta.status}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("client_id")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--clients-root", type=Path, required=True)
    parser.add_argument("--health-url", default="http://127.0.0.1:8000/health")
    parser.add_argument("--sem-reiniciar", action="store_true")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.client_id):
        parser.error("client_id inválido")

    arquivos = _arquivos_versionados(args.repo, args.client_id)
    if not arquivos:
        parser.error("nenhum arquivo versionado de configuração encontrado")
    _mostrar_diferencas(args.repo, args.clients_root, arquivos)
    _backup(args.clients_root, args.client_id)
    _copiar(args.repo, args.clients_root, arquivos)
    if not args.sem_reiniciar:
        subprocess.run(["docker", "compose", "restart", "engine"], check=True)
        _health(args.health_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
