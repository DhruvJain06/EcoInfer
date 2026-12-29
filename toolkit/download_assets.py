"""Download pinned llama.cpp + LibreHardwareMonitor and the GGUF models into the EcoInfer folder.

Usage:
  python download_assets.py --tools              # llama.cpp + LibreHardwareMonitor
  python download_assets.py --models pilot       # the 2 pilot models
  python download_assets.py --models main quant  # everything for the full study (~15 GB)
Models are saved as models/<name>-<QUANT>.gguf so the configs never need editing.
Downloads resume if interrupted. versions.json records exactly what was downloaded.
"""
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request, zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
REG = json.load(open(os.path.join(ROOT, "configs", "models.json")))
VERSIONS = os.path.join(ROOT, "versions.json")
UA = {"User-Agent": "EcoInfer-research-downloader/1.0"}


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.loads(r.read().decode())


def download(url, dest):
    """Resumable download with progress."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest):
        print(f"  already have {os.path.basename(dest)}")
        return
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    headers = dict(UA, **({"Range": f"bytes={have}-"} if have else {}))
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r, open(part, "ab" if have else "wb") as f:
                total = int(r.headers.get("Content-Length", 0)) + have
                done, t0 = have, time.time()
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk); done += len(chunk)
                    if total:
                        print(f"\r  {os.path.basename(dest)}: {done / 1e6:,.0f}/{total / 1e6:,.0f} MB", end="", flush=True)
            print()
            os.replace(part, dest)
            return
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            have = os.path.getsize(part) if os.path.exists(part) else 0
            headers = dict(UA, **({"Range": f"bytes={have}-"} if have else {}))
            print(f"\n  network problem ({e}); retrying in 10 s (attempt {attempt + 2}/5)")
            time.sleep(10)
    raise RuntimeError(f"Download failed after 5 attempts: {url}")


def record(key, value):
    v = json.load(open(VERSIONS)) if os.path.exists(VERSIONS) else {}
    v[key] = value
    json.dump(v, open(VERSIONS, "w"), indent=1)


def get_tools():
    p = REG["pins"]
    for name, url, folder, check in (("llama.cpp", p["llama_cpp_url"], "llama", "llama-bench.exe"),
                                      ("LibreHardwareMonitor", p["lhm_url"], "LHM", "LibreHardwareMonitor.exe")):
        target = os.path.join(ROOT, folder)
        if os.path.exists(os.path.join(target, check)):
            print(f"{name}: already installed in {folder}/")
        else:
            print(f"{name}: downloading pinned release")
            z = os.path.join(ROOT, "downloads", os.path.basename(url))
            download(url, z)
            with zipfile.ZipFile(z) as zf:
                zf.extractall(target)
            if not os.path.exists(os.path.join(target, check)):
                # some zips contain one top-level folder: flatten it
                for sub in os.listdir(target):
                    if os.path.exists(os.path.join(target, sub, check)):
                        for f in os.listdir(os.path.join(target, sub)):
                            os.replace(os.path.join(target, sub, f), os.path.join(target, f))
            print(f"  {'OK' if os.path.exists(os.path.join(target, check)) else 'MISSING'}: {folder}/{check}")
        record(name, {"tag": p["llama_cpp_tag"] if folder == "llama" else p["lhm_tag"], "url": url})


def find_repo(query):
    hits = get_json("https://huggingface.co/api/models?" + urllib.parse.urlencode({"search": query, "limit": 50}))
    ids = [h.get("id") or h.get("modelId") for h in hits]
    exact = [i for i in ids if i and i.split("/")[-1].lower() == query.lower()]
    for author in REG["preferred_authors"]:
        for i in exact:
            if i.split("/")[0].lower() == author.lower():
                return i
    return exact[0] if exact else None


def get_model(m, quant):
    dest = os.path.join(ROOT, "models", f"{m['name']}-{quant}.gguf")
    if os.path.exists(dest):
        print(f"{m['name']} {quant}: already downloaded")
        return True
    repo = find_repo(m["hf_query"])
    if not repo:
        print(f"{m['name']} {quant}: no Hugging Face repo named {m['hf_query']} found -> download manually (see README_WINDOWS.md)")
        return False
    info = get_json(f"https://huggingface.co/api/models/{repo}")
    files = [s["rfilename"] for s in info.get("siblings", [])]
    cands = [f for f in files if f.lower().endswith(".gguf") and quant.lower() in f.lower() and "mmproj" not in f.lower()]
    if not cands:
        print(f"{m['name']} {quant}: {repo} has no {quant} file -> download manually")
        return False
    fname = sorted(cands, key=len)[0]
    url = f"https://huggingface.co/{repo}/resolve/main/{urllib.parse.quote(fname)}"
    print(f"{m['name']} {quant}: {repo}/{fname}")
    try:
        download(url, dest)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(f"  {repo} needs a Hugging Face login/licence acceptance -> download {fname} manually and save it as models/{os.path.basename(dest)}")
            return False
        raise
    record(f"model:{m['name']}-{quant}", {"repo": repo, "file": fname, "sha": info.get("sha")})
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools", action="store_true")
    ap.add_argument("--models", nargs="*", default=[], help="pilot / main / quant")
    a = ap.parse_args()
    if a.tools:
        get_tools()
    failed = []
    for s in a.models:
        for m in [m for m in REG["models"] if s in m["sets"]]:
            for q in REG["quants"][s]:
                try:
                    if not get_model(m, q):
                        failed.append(f"{m['name']}-{q}")
                except Exception as e:
                    print(f"  failed: {e}"); failed.append(f"{m['name']}-{q}")
    if failed:
        print("\nNot downloaded (do these manually, see README_WINDOWS.md):", ", ".join(failed))
        sys.exit(1)
    print("\nDownloads complete.")


if __name__ == "__main__":
    main()
