"""Uso: python prova.py  -> scrivi domande e guarda scheda e punteggio."""
from app import Motore

m = Motore()
while (q := input("\nDomanda (invio per uscire): ").strip()):
    for voce, p in m.cerca(q):
        print(f"  {p:.2f}  {voce['titolo']} [{voce['lingua']}]")
    r = m.rispondi(q)
    print(f"-> ({r['fonte']}) {r['risposta']}")
