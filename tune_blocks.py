#!/usr/bin/env python3
"""Автоподбор числа блоков/потоков для FPTL-реализаций.

Перебирает число блоков B (оно же -n интерпретатора и P в кортеже),
измеряет Evaluation time и печатает ускорение относительно B=1.
По лучшему B выдаёт готовое значение порога minper для course_fptl:

    minper = N // B

Примеры:
    ./tune_blocks.py both ../Course_Results/Data/500.txt 0 499
    ./tune_blocks.py dijkstra data/1.txt 0 14 --threads 1,2,4 --reps 5
    FPTL_MINPER_DIJKSTRA=166 ./course_fptl dijkstra Data/500.txt 8 0 499

Путь к файлу графа передаётся так же, как в course_fptl: относительно
текущего каталога (кириллица в абсолютном пути wine не открывает).
"""

import argparse
import math
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER = os.path.join(HERE, "course_fptl")
ALGOS = ("dijkstra", "bellman_ford")
MINPER_VAR = {
    "dijkstra": "FPTL_MINPER_DIJKSTRA",
    "bellman_ford": "FPTL_MINPER_BF",
}


def count_vertices(path):
    with open(path, errors="replace") as f:
        text = f.read()
    tokens = [t for t in re.split(r"[,\s]+", text) if t]
    k = math.isqrt(len(tokens))
    if k < 1 or k * k != len(tokens):
        raise SystemExit(f"{path}: {len(tokens)} чисел — не полный квадрат")
    return k


def run_once(algo, path, s, t, blocks, timeout):
    env = os.environ.copy()
    env["FPTL_BLOCKS"] = str(blocks)
    r = subprocess.run(
        [LAUNCHER, algo, path, str(blocks), str(s), str(t)],
        capture_output=True, text=True, errors="replace", env=env,
        timeout=timeout,
    )
    if r.returncode != 0:
        raise SystemExit(
            f"Ошибка {algo}, blocks={blocks}:\n{r.stdout}\n{r.stderr}"
        )
    m = re.search(r"Evaluation time:\s*([\d.]+)s", r.stdout)
    if not m:
        raise SystemExit(f"Не нашёл Evaluation time в выводе:\n{r.stdout}")
    lines = [
        line.strip()
        for line in r.stdout.splitlines()
        if line.strip() and "time" not in line.lower()
    ]
    return float(m.group(1)), (lines[0] if lines else "?")


def sweep(algo, path, n, s, t, threads, reps, timeout, warmup):
    blocks_list = sorted({min(b, n) for b in threads if b >= 1})
    if warmup:
        run_once(algo, path, s, t, blocks_list[0], timeout)

    rows = []
    for b in blocks_list:
        times, results = [], set()
        for _ in range(reps):
            ev, res = run_once(algo, path, s, t, b, timeout)
            times.append(ev)
            results.add(res)
        if len(results) > 1:
            print(f"  ! {algo}: при blocks={b} разные ответы: {results}")
        rows.append({
            "blocks": b,
            "median": statistics.median(times),
            "min": min(times),
            "result": sorted(results)[0] if results else "?",
        })

    base = next(r["median"] for r in rows if r["blocks"] == 1)
    print(f"\n{algo}: N={n} s={s} t={t}, reps={reps}")
    print(f"  {'блоков':>7} {'Evaluation, с':>14} {'мин, с':>10} {'ускорение':>10}  ответ")
    for r in rows:
        print(
            f"  {r['blocks']:>7} {r['median']:>14.3f} {r['min']:>10.3f} "
            f"{base / r['median']:>9.2f}x  {r['result']}"
        )

    best = min(rows, key=lambda r: r["median"])
    speedup = base / best["median"]
    print(
        f"  лучшее: blocks={best['blocks']}, "
        f"Evaluation={best['median']:.3f} с, ускорение={speedup:.2f}x"
    )

    if best["blocks"] == 1:
        print(f"  параллелизм не окупается: {MINPER_VAR[algo]}={n} (1 блок)")
    else:
        minper = max(1, n // best["blocks"])
        print(
            f"  рекомендуется: {MINPER_VAR[algo]}={minper} "
            f"(N={n}, blocks≈{n // minper})"
        )
        if best["blocks"] == max(r["blocks"] for r in rows):
            print("  (лучший результат на границе перебора — попробуйте больше потоков)")
    return rows


def main():
    ap = argparse.ArgumentParser(
        description="Автоподбор числа блоков/потоков для FPTL",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("algo", choices=ALGOS + ("both",))
    ap.add_argument("file", help="файл с матрицей смежности")
    ap.add_argument("s", type=int)
    ap.add_argument("t", type=int)
    ap.add_argument("--threads", default="1,2,4,8",
                    help="список чисел блоков через запятую")
    ap.add_argument("--reps", type=int, default=3,
                    help="повторов на каждое число блоков (берётся медиана)")
    ap.add_argument("--timeout", type=float, default=600,
                    help="таймаут одного запуска, с")
    ap.add_argument("--no-warmup", action="store_true",
                    help="не делать прогревочный запуск")
    args = ap.parse_args()

    n = count_vertices(args.file)
    threads = [int(x) for x in args.threads.split(",") if x.strip()]
    if not threads:
        raise SystemExit("пустой список --threads")

    algos = ALGOS if args.algo == "both" else (args.algo,)
    for algo in algos:
        sweep(algo, args.file, n, args.s, args.t, threads,
              args.reps, args.timeout, not args.no_warmup)


if __name__ == "__main__":
    main()
