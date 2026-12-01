#!/usr/bin/env python3
"""通用 Kaggle kernel 推送器（公用组件）。

任意项目只要有代码仓库（GitHub）就能用本工具推 kernel：
  python launch.py --slug byh850515/btweb-parity-check --title "Btweb Parity Check" \
      --entry bt_web.parity_check --repos bt_web,bn_bt [--set K=V ...] [--wait]

原理：把 kaggle_bootstrap.py 注入 KAGGLE_ENTRY / KAGGLE_REPOS / 环境变量后作为
code_file 上传；kernel 运行时自行克隆仓库、装依赖、调入口 main()。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOOTSTRAP = HERE / "kaggle_bootstrap.py"
DEFAULT_OWNER = "bailiang0369"


def _repo_url(r: str) -> str:
    r = r.strip()
    return r if r.startswith("http") else f"https://github.com/{DEFAULT_OWNER}/{r}"


def _poll(slug: str) -> bool:
    print(f"[poll] {slug}")
    while True:
        out = subprocess.run(["kaggle", "kernels", "status", slug],
                             capture_output=True, text=True).stdout
        line = out.strip().splitlines()[-1] if out.strip() else ""
        print("   ", line)
        low = line.lower()
        if "complete" in low or "error" in low:
            return "error" not in low
        time.sleep(30)


def _decode_logs(raw: str) -> str:
    raw = (raw or "").strip()
    for cand in (raw, raw.lstrip(",")):
        try:
            arr = json.loads(cand)
            if isinstance(arr, list):
                return "".join(i.get("data", "") for i in arr)
        except Exception:
            pass
    return raw


def stage(slug: str, title: str, entry: str, repos: list[str],
          env: dict, gpu: bool = False, internet: bool = True) -> str:
    d = tempfile.mkdtemp(prefix="ktools_")
    boot = BOOTSTRAP.read_text(encoding="utf-8")
    lines = ["import os as _os",
             f'_os.environ["KAGGLE_ENTRY"] = {entry!r}',
             f'_os.environ["KAGGLE_REPOS"] = {",".join(repos)!r}']
    for k, v in env.items():
        lines.append(f"_os.environ[{k!r}] = {v!r}")
    with open(os.path.join(d, "kaggle_bootstrap.py"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n" + boot)
    meta = {
        "id": slug,
        "title": title,
        "code_file": "kaggle_bootstrap.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": bool(gpu),
        "enable_internet": bool(internet),
        "dataset_sources": [],
        "competition_sources": [],
        "kernel_sources": [],
    }
    with open(os.path.join(d, "kernel-metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return d


def main():
    ap = argparse.ArgumentParser(description="通用 Kaggle kernel 推送器")
    ap.add_argument("--slug", required=True, help="user/kernel-slug")
    ap.add_argument("--title", required=True)
    ap.add_argument("--entry", required=True, help="入口模块，如 bt_web.parity_check")
    ap.add_argument("--repos", default="bn_bt",
                    help="逗号分隔仓库列表（owner/name 简写或完整 URL），先列出的优先")
    ap.add_argument("--set", action="append", default=[], metavar="K=V",
                    help="注入环境变量（可多次）")
    ap.add_argument("--gpu", action="store_true", help="开 GPU（默认关）")
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--no-logs", action="store_true")
    ap.add_argument("--no-push", action="store_true", help="只生成 kernel 目录")
    a = ap.parse_args()

    env = {}
    for kv in a.set:
        k, _, v = kv.partition("=")
        env[k.strip()] = v.strip()

    d = stage(a.slug, a.title, a.entry,
              [_repo_url(x) for x in a.repos.split(",") if x.strip()],
              env, gpu=a.gpu)
    print(f"[stage] {d}")
    if not a.no_push:
        r = subprocess.run(["kaggle", "kernels", "push", "-p", d],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print((r.stdout or "").strip())
        if r.returncode != 0:
            print((r.stderr or "").strip())
            raise SystemExit(1)
        if not a.no_wait:
            ok = _poll(a.slug)
            if not ok:
                print("[!] kernel 运行出错，详见 logs")
    else:
        print("[no-push] 只生成 kernel 目录，跳过推送/等待")
    if not a.no_logs:
        out = subprocess.run(["kaggle", "kernels", "logs", a.slug],
                             capture_output=True, encoding="utf-8", errors="replace").stdout
        text = _decode_logs(out or "")
        # Windows 控制台常是 GBK：不能编码的字符替换掉，别让日志打印崩掉主流程
        enc = sys.stdout.encoding or "utf-8"
        sys.stdout.write(text.encode(enc, errors="replace").decode(enc, errors="replace") + "\n")


if __name__ == "__main__":
    main()
