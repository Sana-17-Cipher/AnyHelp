from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor

MODEL = "HuggingFaceTB/SmolLM2-135M-Instruct"
REV = "12fd25f77366fa6b3b4b768ec3050bf629380bac"
ROOT = Path(__file__).resolve().parent / "local"
BASE = ROOT / "base"


def fetch(name):
    target = BASE / name
    if target.exists():
        return
    temp = target.with_suffix(".part")
    subprocess.run(["curl.exe", "-fsSL", "--retry", "3", "--max-time", "420",
                    f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}", "-o", str(temp)], check=True)
    temp.replace(target)


if __name__ == "__main__":
    BASE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as workers:
        list(workers.map(fetch, ["model.safetensors", "config.json", "tokenizer.json",
                                 "tokenizer_config.json", "special_tokens_map.json", "generation_config.json"]))
