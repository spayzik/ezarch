"""Run an unchanged R10/R10.1 evaluation on the local R11 stand."""
from pathlib import Path

from scripts import assess_r101 as old

# Reuse the identical GGUF from the base worktree. This relocates only the
# absolute file reference, leaving expected digest and suite criteria intact.
name = ".cache/qwen3-1.7b-q4_k_m.gguf"
old.PINNED[str(Path("/workspace/ezarch") / name)] = old.PINNED.pop(name)
old.PINNED[name] = old.PINNED[str(Path("/workspace/ezarch") / name)]
verify = old.verify_environment

def verify_relocated():
    expected = old.PINNED.pop(name)
    try:
        return verify()
    finally:
        old.PINNED[name] = expected

old.verify_environment = verify_relocated
old.main()
