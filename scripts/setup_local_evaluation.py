"""Prepare an isolated local-evaluation environment while reusing installed CUDA torch."""
import argparse
import importlib.metadata
from pathlib import Path
import subprocess
import sys
import venv

parser = argparse.ArgumentParser()
parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
args = parser.parse_args()
root = args.root.resolve()
environment = root / "storage/local_evaluation_env"
if not environment.resolve().is_relative_to(root):
    raise SystemExit("Evaluation environment escaped project root")
if not (environment / "Scripts/python.exe").exists():
    venv.EnvBuilder(with_pip=True).create(environment)
# Reuse the project's large CUDA installation. Packages installed into the new
# environment take precedence; pip does not uninstall packages outside it.
inherited = Path(sys.prefix) / "Lib/site-packages"
site = environment / "Lib/site-packages"
# Python 3.11 reads plain .pth paths using the Windows locale. An ASCII Python
# literal keeps a Korean project path intact on both UTF-8 and CP949 systems.
(site / "project_runtime.pth").write_text("import sys; sys.path.append(" + ascii(str(inherited)) + ")\n", encoding="ascii")
python = environment / "Scripts/python.exe"
subprocess.run([str(python), "-X", "utf8", "-m", "pip", "install", "langchain-huggingface==1.2.2",
                "langchain-core==" + importlib.metadata.version("langchain-core"),
                "langsmith==" + importlib.metadata.version("langsmith"),
                "httpx2==" + importlib.metadata.version("httpx2"),
                "websockets==" + importlib.metadata.version("websockets"),
                "sentence-transformers>=5,<6", "transformers>=4.41,<5"], check=True)
print(f"Local evaluation Python: {python}")
