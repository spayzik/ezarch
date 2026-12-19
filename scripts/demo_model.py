"""Download one optional demo GGUF from the Docker Model catalog and verify its OCI digest."""

from hashlib import sha256
from pathlib import Path
import tempfile
import httpx

DIGEST = "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897"
TARGET = Path(".cache/qwen3-1.7b-q4_k_m.gguf")


def main():
    TARGET.parent.mkdir(exist_ok=True)
    if TARGET.exists():
        with TARGET.open("rb") as f:
            from hashlib import file_digest

            if file_digest(f, "sha256").hexdigest() == DIGEST:
                return
        raise RuntimeError("Unexpected local model checksum")
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        auth = client.get(
            "https://auth.docker.io/token",
            params={
                "service": "registry.docker.io",
                "scope": "repository:ai/qwen3:pull",
            },
        )
        auth.raise_for_status()
        with client.stream(
            "GET",
            "https://registry-1.docker.io/v2/ai/qwen3/blobs/sha256:" + DIGEST,
            headers={"Authorization": "Bearer " + auth.json()["token"]},
        ) as response:
            if response.status_code != 200 or response.url.scheme != "https":
                raise RuntimeError(
                    f"Model download failed: {response.url.host} {response.status_code}"
                )
            digest = sha256()
            with tempfile.NamedTemporaryFile(dir=TARGET.parent, delete=False) as out:
                for chunk in response.iter_bytes(1024 * 1024):
                    digest.update(chunk)
                    out.write(chunk)
            temp = Path(out.name)
            if digest.hexdigest() != DIGEST:
                temp.unlink()
                raise RuntimeError("Unexpected download checksum")
            temp.chmod(0o644)
            temp.rename(TARGET)
            print("Verified", TARGET)


if __name__ == "__main__":
    main()
