"""Prova le domande di domande_test.txt e aiuta a scegliere SOGLIA_DIRETTA."""
from app import QUI, SOGLIA_DIRETTA, Motore


def main():
    m = Motore()
    giuste = sbagliate = mute = 0
    for riga in (QUI / "domande_test.txt").read_text(encoding="utf-8").splitlines():
        if not riga.strip() or riga.startswith("#"):
            continue
        domanda, atteso = (x.strip() for x in riga.split("|"))
        voce, p = m.cerca(domanda)[0]
        risponde = p >= SOGLIA_DIRETTA
        if risponde and voce["titolo"] != atteso:
            esito, sbagliate = "SBAGLIATA", sbagliate + 1
        elif risponde or atteso == "-":
            esito, giuste = "ok", giuste + 1
        else:
            esito, mute = "non sa", mute + 1
        print(f"{esito:10} {p:.2f}  {domanda}  ->  {voce['titolo']}")
    print(f"\nSoglia {SOGLIA_DIRETTA}: {giuste} ok, {sbagliate} sbagliate, {mute} 'non lo so' evitabili")


if __name__ == "__main__":
    main()
