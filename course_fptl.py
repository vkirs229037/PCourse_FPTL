"""Запуск FPTL-программы в Windows (и, для совместимости, в Linux).

Аргументы:
    course_fptl.py <алгоритм> <файл> <потоки> <s> <t> [P]

<алгоритм>  - dijkstra | bellman_ford
<P>         - число блоков; по умолчанию равно числу потоков

FPTL-интерпретатор ищется в FPTL_EXE, затем в C:\\fptl\\fptl.exe,
затем рядом со скриптом. В Linux по умолчанию используется
/opt/fptl/fptl.exe через wine.

Дополнительные аргументы интерпретатора (например, настройки GC)
можно передать через переменную окружения FPTL_ARGS:
    set FPTL_ARGS=--young-gen 64 --old-gen 2048 --old-gen-ratio 0.75
"""
from __future__ import annotations

import argparse
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ALGORITHMS = {
    "dijkstra": "Dijkstra.fptl",
    "bellman_ford": "BellmanFord.fptl",
}

DEFAULT_WINDOWS_EXE = Path(r"C:\fptl\fptl.exe")
DEFAULT_LINUX_EXE = Path("/opt/fptl/fptl.exe")


def find_interpreter() -> list[str]:
    """Возвращает команду запуска fptl.exe (в Linux - через wine)."""
    env_exe = os.environ.get("FPTL_EXE")
    if env_exe:
        exe = Path(env_exe)
        if not exe.is_file():
            raise SystemExit(f"FPTL_EXE указывает на несуществующий файл: {exe}")
        return ([str(exe)] if os.name == "nt" else ["wine", str(exe)])

    if os.name == "nt":
        candidates = [DEFAULT_WINDOWS_EXE, Path(__file__).with_name("fptl.exe")]
        for candidate in candidates:
            if candidate.is_file():
                return [str(candidate)]
        found = shutil.which("fptl.exe")
        if found:
            return [found]
        raise SystemExit(
            "fptl.exe не найден. Укажи путь в FPTL_EXE, например:\n"
            r"  set FPTL_EXE=C:\fptl\fptl.exe")

    if not DEFAULT_LINUX_EXE.is_file():
        raise SystemExit(f"не найден {DEFAULT_LINUX_EXE}; укажи FPTL_EXE")
    return ["wine", str(DEFAULT_LINUX_EXE)]


def graph_size(path: Path) -> int:
    """Число вершин N.

    Сначала проверяем обычный формат: N чисел в первой строке и ровно N
    строк. Это быстро даже для N = 5000. Если файл записан иначе
    (например, всё в одну строку), считаем все числа.
    """
    with path.open("r", encoding="ascii", errors="ignore") as f:
        first = f.readline()
        k = len(first.split())
        if k >= 2:
            lines = 1 + sum(1 for _ in f)
            if lines == k:
                return k

    data = path.read_bytes()
    count = sum(1 for _ in re.finditer(rb"\S+", data))
    n = math.isqrt(count)
    if n < 2 or n * n != count:
        raise SystemExit(f"{path} не является матрицей смежности N x N")
    return n


def check_no_commas(path: Path) -> None:
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            if b"," in chunk:
                raise SystemExit(f"{path} содержит запятые; нужен формат с пробелами")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Запуск FPTL-программы Дейкстры или Беллмана-Форда.")
    parser.add_argument("algo", choices=sorted(ALGORITHMS))
    parser.add_argument("graph", help="файл с матрицей смежности")
    parser.add_argument("threads", type=int, help="число потоков (-n)")
    parser.add_argument("s", type=int, help="начальная вершина")
    parser.add_argument("t", type=int, help="конечная вершина")
    parser.add_argument("blocks", type=int, nargs="?",
                        help="число блоков P; по умолчанию равно числу потоков")
    args = parser.parse_args()

    graph = Path(args.graph)
    if not graph.is_file():
        raise SystemExit(f"файл не найден: {graph}")
    check_no_commas(graph)
    n = graph_size(graph)

    if args.threads < 1:
        raise SystemExit("число потоков должно быть >= 1")
    blocks = args.threads if args.blocks is None else args.blocks
    if blocks < 1:
        raise SystemExit("число блоков P должно быть >= 1")

    program = Path(__file__).resolve().with_name(ALGORITHMS[args.algo])
    if not program.is_file():
        raise SystemExit(f"не найден файл программы: {program}")

    command = find_interpreter()
    command += [
        "-s", str(program),
        "-n", str(args.threads),
        "--input-tuple", str(graph.resolve()),
        "--input-tuple", str(n),
        "--input-tuple", str(blocks),
        "--input-tuple", str(args.s),
        "--input-tuple", str(args.t),
        "-t",
    ]
    command += shlex.split(os.environ.get("FPTL_ARGS", ""),
                           posix=(os.name != "nt"))

    env = os.environ.copy()
    if os.name != "nt":
        # В Wine нужен записываемый кэш шрифтов, иначе каждый запуск
        # заново сканирует шрифты. Заодно не даём wineserver умирать сразу.
        cache = Path.home() / ".wine" / "fontconfig-cache"
        cache.mkdir(parents=True, exist_ok=True)
        env.setdefault("XDG_CACHE_HOME", str(cache))
        subprocess.run(["wineserver", "-p", "300"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if os.name == "nt":
        result = subprocess.run(command, capture_output=True, text=True,
                                errors="replace", env=env)
        sys.stdout.write(result.stdout)
        if result.returncode != 0:
            sys.stderr.write(result.stderr)
        return result.returncode

    # Wine с persistent wineserver держит pipe и не даёт capture_output
    # получить EOF. Поэтому вывод пишем во временные файлы.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8",
                                errors="replace") as out, \
            tempfile.TemporaryFile(mode="w+", encoding="utf-8",
                                   errors="replace") as err:
        rc = subprocess.run(command, stdout=out, stderr=err, text=True,
                            errors="replace", env=env).returncode
        out.seek(0)
        err.seek(0)
        sys.stdout.write(out.read())
        if rc != 0:
            sys.stderr.write(err.read())
        return rc

if __name__ == "__main__":
    raise SystemExit(main())
