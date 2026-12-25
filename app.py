"""AI per colloqui: cerca la scheda giusta, genera solo se serve."""
import json, os, re, secrets, threading, time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import numpy as np
from fastapi import FastAPI, Header, HTTPException
from fastembed import TextEmbedding
from pydantic import BaseModel, Field

QUI = Path(__file__).parent
MODELLO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
# Da SOGLIA_FACILE in su: subito la scheda. Sotto: scrive il modello.
SOGLIA_FACILE = float(os.getenv("SOGLIA_FACILE", "0.88"))
# Sotto SOGLIA_LLM la domanda non c'entra con le schede: "non lo so" senza disturbare il modello.
SOGLIA_LLM = float(os.getenv("SOGLIA_LLM", "0.35"))
# Se il modello non risponde, da SOGLIA_DIRETTA in su si usa comunque la scheda.
SOGLIA_DIRETTA = float(os.getenv("SOGLIA_DIRETTA", "0.70"))
LLM_URL = os.getenv("LLM_URL", "")  # vuoto = niente generazione
TOKEN = os.getenv("API_TOKEN", "")
MAX_AL_MINUTO = 10
CONTROLLO_NUMERI = os.getenv("CONTROLLO_NUMERI", "si").lower() != "no"
DATI = os.getenv("DATA_DIR", "")  # se impostata, salva le domande (mai gli IP)
NON_SO = {
    "en": "I don't have information on that: please ask Martino, martino@armillottamartino.com.",
    "it": "Su questo non ho informazioni: scrivi a Martino, martino@armillottamartino.com.",
}
# Parole comuni che esistono in una sola delle due lingue: bastano per riconoscerla.
PAROLE = {
    "it": set("""il lo la gli le un una di del della dei delle che chi cosa cos com come quando dove perché
        perche qual quale quali quanto quanti sei hai ha sono stato stata tuo tua tuoi tue ti mi con per
        nel nella è e sai puoi parli parlami conosci lavoro lavori lavorato fai fatto più anni progetto
        progetti ciao raccontami dimmi scrivi vuoi usi da al alla""".split()),
    "en": set("""the an of what who how when where why which are is was were do does did have has you your
        me about with for on to and can could would tell know work worked working job jobs any s re
        hello hi yourself my it this that experience years project projects use""".split()),
}


def leggi_limiti(percorso=QUI / "limiti.txt"):
    """Sezioni di limiti.txt -> {"domande private": [...], ...}. Senza file, nessun limite in piu'."""
    sezioni, corrente = {}, None
    try:
        righe = Path(percorso).read_text(encoding="utf-8").splitlines()
    except OSError:
        return sezioni
    for riga in (r.strip() for r in righe):
        if not riga or riga.startswith("#"):
            continue
        if riga.startswith("[") and riga.endswith("]"):
            corrente = sezioni.setdefault(riga[1:-1].strip().lower(), [])
        elif corrente is not None:
            corrente.append(riga)
    return sezioni


def contiene(testo, parole):
    """True se il testo contiene una delle parole, anche come inizio di parola."""
    return any(re.search(r"(?<!\w)" + re.escape(p.lower()), testo.lower()) for p in parole)


LIMITI = leggi_limiti()
PRIVATE = LIMITI.get("domande private", [])
VIETATE = LIMITI.get("parole vietate nelle risposte", [])


def leggi_schede(testo):
    """Ogni voce = una scheda in una lingua, con domande e risposta."""
    voci = []
    for blocco in re.split(r"^## ", testo, flags=re.M)[1:]:
        titolo, _, corpo = blocco.partition("\n")
        parti = re.split(r"^\[(it|en)\]\s*$", corpo, flags=re.M)
        for lingua, contenuto in zip(parti[1::2], parti[2::2]):
            righe = [r.strip() for r in contenuto.splitlines() if r.strip()]
            domande = [r[2:] for r in righe if r.startswith("- ")]
            audio = next((r[6:].strip() for r in righe if r.startswith("audio:")), None)
            risposta = "\n".join(r for r in righe if not r.startswith(("- ", "audio:")))
            if not domande or not risposta or "QUI:" in risposta or "[WRITE HERE]" in risposta:
                raise ValueError(f"Scheda incompleta: {titolo} [{lingua}]")
            voci.append(dict(titolo=titolo.strip(), lingua=lingua,
                             domande=domande, risposta=risposta, audio=audio))
    if not voci:
        raise ValueError("Nessuna scheda trovata")
    return voci


def lingua_di(testo):
    """"it", "en" oppure None se non si capisce."""
    parole = re.findall(r"[^\W\d_]+", testo.lower())
    it, en = (sum(p in PAROLE[x] for p in parole) for x in ("it", "en"))
    if it == en == 0 and any(c.isalpha() and ord(c) > 0x24F for c in testo):
        return "en"  # altro alfabeto (thai, cinese, russo...): risponde in inglese
    return "it" if it > en else "en" if en > it else None


class Motore:
    def __init__(self, embedder=None, percorso=QUI / "schede.md"):
        self.embedder = embedder or TextEmbedding(MODELLO, threads=2)
        self.voci = leggi_schede(Path(percorso).read_text(encoding="utf-8"))
        coppie = [(i, d) for i, v in enumerate(self.voci) for d in v["domande"]]
        self.indici = [i for i, _ in coppie]
        self.matrice = self.vettori([d for _, d in coppie])

    def vettori(self, testi):
        m = np.array(list(self.embedder.embed(testi)))
        return m / np.linalg.norm(m, axis=1, keepdims=True)

    def cerca(self, domanda, k=3):
        punti = self.matrice @ self.vettori([domanda])[0]
        migliori = {}
        for i, p in zip(self.indici, punti):
            migliori[i] = max(float(p), migliori.get(i, -1.0))
        ordine = sorted(migliori.items(), key=lambda x: -x[1])[:k]
        return [(self.voci[i], p) for i, p in ordine]

    def rispondi(self, domanda):
        trovate = self.cerca(domanda)
        voce, punti = trovate[0]
        # Stessa scheda, ma nella lingua di chi chiede (se quella versione esiste).
        lingua = lingua_di(domanda) or voce["lingua"]
        voce = next((v for v in self.voci
                     if v["titolo"] == voce["titolo"] and v["lingua"] == lingua), voce)
        base = dict(scheda=voce["titolo"], punteggio=round(punti, 3))
        if contiene(domanda, PRIVATE):
            privata = next((v for v in self.voci
                            if v["titolo"] == "Vita privata" and v["lingua"] == lingua), None)
            testo = privata["risposta"] if privata else NON_SO[lingua]
            return dict(risposta=testo, audio=None, fonte="limite", scheda="Vita privata", punteggio=base["punteggio"])
        scheda = dict(risposta=voce["risposta"], audio=voce["audio"], fonte="scheda", **base)
        if punti >= SOGLIA_FACILE:
            return scheda
        if punti >= SOGLIA_LLM and LLM_URL:
            testo = genera(domanda, self.schede_per_llm(trovate, lingua), lingua)
            if testo:
                return dict(risposta=testo, fonte="modello", **base)
        if punti >= SOGLIA_DIRETTA:
            return scheda
        return dict(risposta=NON_SO[lingua], fonte="nessuna", **base)

    def schede_per_llm(self, trovate, lingua, quante=2):
        """Le schede piu' vicine, senza doppioni e nella lingua giusta. Poche: il Pi legge piano."""
        titoli = list(dict.fromkeys(v["titolo"] for v, _ in trovate))[:quante]
        testi = []
        for titolo in titoli:
            versioni = [v for v in self.voci if v["titolo"] == titolo]
            scelta = next((v for v in versioni if v["lingua"] == lingua), versioni[0])
            testi.append(f"{titolo}: {scelta['risposta']}")
        return "\n\n".join(testi)


# Uguali per ogni domanda: il server le tiene in memoria e non le rilegge ogni volta.
ISTRUZIONI = ("You are Martino's AI assistant. Answer a recruiter in the first person, as Martino. "
              "Use ONLY the facts in the TEXT. If the TEXT does not contain the answer, write only: "
              "I DON'T KNOW. You may do simple calculations with the facts in the TEXT and today's date. "
              "Do not add dates, companies, technologies or results. Maximum 3 sentences."
              + "".join(" " + r for r in LIMITI.get("regole per il modello", [])))
LINGUE = {"it": "Rispondi in italiano.", "en": "Answer in English."}
_llm_occupato = threading.Lock()


def numeri_inventati(testo, schede, domanda):
    """True se la risposta contiene un numero che non viene dalle schede, dalla domanda o dall'anno,
    ne' da una somma o differenza fra due di questi (27 + 3 = 30, 2026 - 2018 = 8)."""
    base = {int(n) for n in re.findall(r"\d+", schede + " " + domanda)} | {int(time.strftime("%Y"))}
    noti = base | {a + b for a in base for b in base} | {abs(a - b) for a in base for b in base}
    return any(int(n) not in noti for n in re.findall(r"\d+", testo))


def genera(domanda, schede, lingua):
    """Risposta scritta dal modello, oppure None (occupato, spento, non sa o non affidabile)."""
    if not _llm_occupato.acquire(blocking=False):
        return None  # una generazione alla volta: gli altri ricevono subito "non lo so"
    try:
        r = httpx.post(f"{LLM_URL}/v1/chat/completions", timeout=httpx.Timeout(50, connect=3), json={
            "messages": [{"role": "system", "content": ISTRUZIONI},
                         {"role": "user", "content": f"TODAY: {time.strftime('%Y-%m-%d')}\nTEXT:\n{schede}\n\nQUESTION: {domanda}\n{LINGUE[lingua]}"}],
            "temperature": 0.1, "max_tokens": 120})
        r.raise_for_status()
        scelta = r.json()["choices"][0]
        testo = scelta["message"]["content"].strip()
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        print("modello non disponibile:", repr(e))
        return None
    finally:
        _llm_occupato.release()
    if scelta.get("finish_reason") == "length":  # tagliata: tieni solo le frasi complete
        testo = testo[:max(testo.rfind(c) for c in ".!?") + 1]
    if not testo or re.search(r"non lo so|non contiene|testo fornito|not contain|n.t contain|provided text|don['\u2019]t know", testo, re.I):
        return None
    # Un numero che non c'e' nelle schede e non si ricava con un calcolo semplice e' quasi sicuramente inventato.
    if contiene(testo, VIETATE):
        print("scartata, parola vietata:", testo)
        return None
    if CONTROLLO_NUMERI and numeri_inventati(testo, schede, domanda):
        print("scartata, numeri inventati:", testo)
        return None
    return testo


def scalda():
    """Dopo l'avvio fa leggere le istruzioni al modello, cosi' la prima domanda vera e' piu' veloce."""
    for _ in range(60):
        try:
            r = httpx.post(f"{LLM_URL}/v1/chat/completions", timeout=120, json={
                "messages": [{"role": "system", "content": ISTRUZIONI}, {"role": "user", "content": "Hi"}],
                "max_tokens": 1})
            if r.status_code == 200:
                print("modello pronto")
                return
        except httpx.HTTPError:
            pass
        time.sleep(10)


class Domanda(BaseModel):
    domanda: str = Field(min_length=2, max_length=300)


_motore, _coda = None, threading.Lock()
_visite = {}


@asynccontextmanager
async def avvio(_):
    global _motore
    if not TOKEN:
        raise RuntimeError("Manca API_TOKEN nel file .env")
    _motore = _motore or Motore()
    if LLM_URL:
        threading.Thread(target=scalda, daemon=True).start()
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=avvio)


def troppe(ip):
    """True se questo visitatore ha superato il limite nell'ultimo minuto."""
    ora = time.monotonic()
    for k in [k for k, v in _visite.items() if ora - v[-1] > 60]:
        del _visite[k]
    recenti = [t for t in _visite.get(ip, []) if ora - t <= 60]
    if len(recenti) >= MAX_AL_MINUTO:
        return True
    _visite[ip] = recenti + [ora]
    return False


def annota(domanda, r):
    if DATI:
        riga = dict(quando=time.strftime("%Y-%m-%d %H:%M"), domanda=domanda,
                    **{k: r[k] for k in ("fonte", "scheda", "punteggio")})
        try:
            with open(Path(DATI) / "domande.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(riga, ensure_ascii=False) + "\n")
        except OSError as e:
            print("domanda non salvata:", e)


@app.get("/salute")
def salute():
    return {"ok": True}


@app.post("/chiedi")
def chiedi(d: Domanda, x_api_token: str = Header(""), x_client_ip: str = Header("ignoto")):
    if not secrets.compare_digest(x_api_token.encode(), TOKEN.encode()):
        raise HTTPException(401)
    with _coda:
        if troppe(x_client_ip):
            raise HTTPException(429, "Troppe domande")
    r = _motore.rispondi(d.domanda)  # fuori dalla coda: il modello lento non blocca gli altri
    with _coda:
        annota(d.domanda, r)
    return r
