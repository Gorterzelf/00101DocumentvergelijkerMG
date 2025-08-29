# tests_smoke.py
# Snelle rookproef zonder PDF's: gebruikt de V1-tekstdiff en checkt profielen.

from src.actiz_analyzer.differ import compare_texts

A = """1. Inleiding

We bieden wijkverpleging in de regio. Kwaliteit staat centraal.

2. Bekostiging

De bekostiging verandert in 2026.
"""

B = """1. Inleiding

We bieden wijkverpleging en GRZ in de regio. Kwaliteit staat centraal.

2. Financiering

De bekostiging verandert in 2026 en sluit aan op IZA.
"""

def run():
    diff = compare_texts(A, B, move_threshold=0.90, change_threshold=0.75)
    c = diff["counts"]
    assert c["changed"] >= 1, "Verwacht minstens 1 'changed' (Bekostiging→Financiering)"
    assert c["added"] >= 1, "Verwacht minstens 1 'added' (GRZ of IZA-zin)"
    assert diff["paragraphs_old"] >= 2 and diff["paragraphs_new"] >= 2
    print("OK — differ.py rooktest:", c)

if __name__ == "__main__":
    run()
