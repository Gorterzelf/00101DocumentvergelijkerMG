# tests_v2.py
from pathlib import Path
from src.actiz_analyzer.compare_v2 import compare_documents_v2

OLD = Path("tests/data/old.pdf").read_bytes()
NEW = Path("tests/data/new.pdf").read_bytes()

if __name__ == "__main__":
    diff = compare_documents_v2(OLD, NEW)
    c = diff["counts"]
    assert sum(c.values()) > 0, "V2 moet paragrafen classificeren"
    print("OK — compare_v2 rooktest:", c)
