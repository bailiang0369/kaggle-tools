"""通用 Kaggle kernel 引导（公用组件，不属于任何业务项目）。

由各项目的 launcher/launch.py 在推送时注入以下环境变量后，作为 code_file 上传：
  - KAGGLE_ENTRY：入口模块（如 "bt_web.parity_check" / "morph.kaggle_entry"）
  - KAGGLE_REPOS：逗号分隔的仓库列表，支持 "owner/name" 简写或完整 URL，
    如 "bn_bt" 或 "https://github.com/bailiang0369/bt_web,bn_bt"
    （默认 "bn_bt"，兼容旧用法）

行为：克隆全部仓库到 /tmp/<name>（复用已克隆则 pull 最新）→ 全部加入 sys.path
（先列出的优先）→ 对含 requirements.txt 的仓库装依赖 → 导入入口并调 main()。
"""
import os
import sys
import subprocess
import importlib
import time
import traceback

_T0 = time.time()
DEFAULT_OWNER = "bailiang0369"
ROOT_BASE = "/tmp"  # 不要用 /kaggle/working：会进 kernel output 越攒越大


def _repo_url(r: str) -> tuple[str, str]:
    """返回 (url, 本地目录名)。"""
    r = r.strip().rstrip("/")
    if r.startswith("http"):
        name = r.rsplit("/", 1)[-1].removesuffix(".git")
        return r, name
    name = r
    return f"https://github.com/{DEFAULT_OWNER}/{r}", name


def _auth(url: str) -> str:
    """私有仓库：把 PAT 拼进 https URL（env GH_TOKEN / GITHUB_TOKEN）。

    没有 token 时原样返回，公开仓库照常匿名 clone。日志里只打脱敏 URL。
    """
    tok = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if tok and url.startswith("https://github.com/"):
        return url.replace("https://", f"https://x-access-token:{tok}@", 1)
    return url


def _mask(url: str) -> str:
    """隐去 URL 里的 token，用于日志。"""
    import re
    return re.sub(r"//[^/@]+@", "//***@", url)


def _notify(ok: bool, err: str | None) -> None:
    """完成通知：ntfy.sh 公开 topic（非凭证）。失败不影响主流程。"""
    try:
        import urllib.parse
        import urllib.request
        topic = os.environ.get("NOTIFY_TOPIC", "bnbt-bc75480529c342114ec8")
        title = "kernel DONE" if ok else "kernel ERROR"
        body = f"{os.environ.get('KAGGLE_ENTRY', '?')}\n{int(time.time() - _T0)}s"
        if err:
            body = body[:800] + "\n" + err[:800]
        req = urllib.request.Request(
            f"https://ntfy.sh/{urllib.parse.quote(topic)}",
            data=body.encode("utf-8"),
            headers={"Title": title, "Priority": "default", "Tags": "chart"},
        )
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass


def main() -> None:
    entry = os.environ.get("KAGGLE_ENTRY", "morph.kaggle_entry")
    repos = os.environ.get("KAGGLE_REPOS", "bn_bt")
    err = None
    root = None
    try:
        paths = []
        for r in [x for x in repos.split(",") if x.strip()]:
            url, name = _repo_url(r)
            d = os.path.join(ROOT_BASE, name)
            if not os.path.exists(d):
                print(f"[boot] clone {_mask(url)} -> {d}", flush=True)
                subprocess.run(["git", "clone", "--depth=1", _auth(url), d], check=True)
                # token 会写进 .git/config 的 remote，清掉避免落到 kernel output
                subprocess.run(["git", "-C", d, "remote", "set-url", "origin", url],
                               check=False)
            else:
                # 复用已有 clone：remote 已被还原成裸 URL，pull 前临时带上 token
                subprocess.run(["git", "-C", d, "remote", "set-url", "origin",
                                _auth(url)], check=False)
                subprocess.run(["git", "-C", d, "pull", "--depth=1"], check=True)
                subprocess.run(["git", "-C", d, "remote", "set-url", "origin", url],
                               check=False)
            paths.append(d)
        if root is None:
            root = paths[0]
        # 先列出的仓库优先（逆序 insert）
        for d in reversed(paths):
            sys.path.insert(0, d)
        for d in paths:
            req = os.path.join(d, "requirements.txt")
            if os.path.exists(req):
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", req],
                               check=True)
        importlib.import_module(entry).main()
    except BaseException as e:
        err = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1200:]}"
        raise
    finally:
        _notify(err is None, err)


if __name__ == "__main__":
    main()
