"""Recover the verified ZIP and its Atlas directory without using the network."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
EXPECTED = "f824d0c078c41a97335c18377ec25a20882122a49864f20c42b3fa59caeaf436"


def release_bytes():
    page = (ROOT / "Download.html").read_text(encoding="utf-8")
    prefix = 'href="data:application/zip;base64,'
    if page.count(prefix) != 1:
        raise ValueError("Expected a single ZIP link in Download.html")
    encoded = page.split(prefix)[1].split('"', 1)[0]
    payload = b64decode("".join(encoded.split()), validate=True)
    if sha256(payload).hexdigest() != EXPECTED:
        raise ValueError("The ZIP differs from the published release")
    return payload


def unpack():
    payload = release_bytes()
    output = ROOT / "JIMNET-Atlas-Verified.zip"
    folder = ROOT / "Atlas"
    if output.is_symlink() or (output.exists() and output.read_bytes() != payload):
        raise ValueError("A different archive already exists. Use a fresh directory.")
    if not output.exists():
        with output.open("xb") as stream:
            stream.write(payload)
    print("Verified ZIP SHA-256", EXPECTED)
    if folder.is_symlink() or folder.exists():
        print("Existing Atlas folder left unchanged. Use a fresh directory to extract again.")
        return
    with ZipFile(BytesIO(payload)) as archive:
        names = archive.namelist()
        if (len(set(names)) != 44 or len(names) != 44 or archive.testzip() is not None
                or any(not n.startswith("Atlas/") or ".." in n.split("/") or "\\" in n for n in names)):
            raise ValueError("Unexpected archive layout")
        folder.mkdir()
        archive.extractall(ROOT)
    print("Extracted 44 files to Atlas. Open Atlas/Atlas.html or run the verifier there.")


if __name__ == "__main__":
    unpack()
