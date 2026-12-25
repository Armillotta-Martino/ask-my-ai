# Ask My AI

A self-hosted AI that answers recruiters' questions about my work, in English or Italian, using only answers I wrote myself. It runs on a Raspberry Pi 4 at home, with no external AI service.

Live demo: [armillottamartino.com/ask](https://armillottamartino.com/ask)

## How it works

```mermaid
flowchart LR
    V[Visitor] --> S[Website chat<br/>Next.js on Vercel]
    S -- "token stays on the server" --> T[Cloudflare Tunnel]
    T --> A[FastAPI on the Pi]
    A --> E[Search my answers<br/>multilingual MiniLM]
    E -- "close match" --> R[My answer, instantly]
    E -- "partial match" --> L[Qwen2.5 1.5B<br/>llama.cpp]
    L -- "checked" --> R2[Short generated answer]
    E -- "no match" --> N["I don't know" + my email]
```

1. My answers live in a Markdown file: each topic has a few example questions and one answer, in Italian and English (see [`schede.example.md`](schede.example.md)).
2. Every question is turned into a vector with `paraphrase-multilingual-MiniLM-L12-v2` (via [fastembed](https://github.com/qdrant/fastembed), ONNX on the CPU) and compared with the example questions.
3. The score decides what happens:

| Score | Answer |
|---|---|
| ≥ `SOGLIA_FACILE` (0.88) | my own answer, instantly |
| between `SOGLIA_LLM` (0.35) and 0.88 | the language model writes a short answer from the two closest topics |
| model off, busy or unsure, score ≥ `SOGLIA_DIRETTA` (0.70) | my own answer |
| anything else | "I don't know", with my email |

The thresholds are environment variables: `valuta.py` runs a set of test questions and shows how many would get a wrong answer.

### Keeping a small model honest

A 1.5B model can invent things, so a generated answer is dropped when:

- it contains a number that is not in my answers, the question or the current year, and isn't a simple sum or difference of two of them (so "in 3 years I'll be 30" passes, an invented salary doesn't);
- it contains a banned word from `limiti.txt`, such as a client's name;
- it says, in any wording, that the text doesn't contain the answer;
- it was cut off: only complete sentences are kept.

### My own limits

`limiti.txt` is a plain text file I edit on the Pi, with three sections (see [`limiti.example.txt`](limiti.example.txt)):

| Section | What happens | Reliability |
|---|---|---|
| `[domande private]` | a question containing one of these words gets my "private life" answer at once; the model never sees it | always |
| `[parole vietate nelle risposte]` | a generated answer containing one of these words is thrown away | always |
| `[regole per il modello]` | extra instructions added to the model's prompt | usually |

A word also matches the start of longer words, so `fidanzat` covers *fidanzato* and *fidanzata*. The file is mounted into the container, so a change needs only `docker compose restart app`. `CONTROLLO_NUMERI=no` in `.env` turns the number check off.

The answer always comes back in the visitor's language, detected from common Italian and English words.

### Running on a Raspberry Pi 4

The Pi generates about 6 tokens a second, so a generated answer takes up to half a minute. To keep the chat usable:

- the model gets only the two closest topics, because reading the prompt is most of the wait;
- the most common questions skip the model completely;
- one generation runs at a time, and other visitors get an answer from my text instead of waiting in a queue;
- the model is warmed up at start-up, so the first real question is faster.

### Security and privacy

- The API answers only with the shared token, compared in constant time. The website keeps the token on the server.
- 10 questions a minute per visitor; the IP is used only for this limit and never saved.
- Questions are saved with time, matched topic and score, so I can see which topics are missing.
- No open ports: the API listens on `127.0.0.1` and is reached through Cloudflare Tunnel; the model container has no port at all.
- No API docs, a container healthcheck, and the Docker build stops if a topic in the Markdown file is incomplete, so a typo never replaces the running version.

## Run it

You need Docker. On a Raspberry Pi 4 use the 64-bit OS.

```bash
cp schede.example.md schede.md                   # then write your own answers
cp domande_test.example.txt domande_test.txt     # test questions, worded differently
cp limiti.example.txt limiti.txt                 # your limits: private topics, banned words, rules
cp .env.example .env                             # set API_TOKEN: openssl rand -hex 32
docker compose up -d --build
curl http://127.0.0.1:8020/salute
```

The first build downloads the search model; the first start downloads Qwen2.5 1.5B (about 1 GB).

To try questions from the terminal without Docker: `pip install -r requirements.txt`, then `python prova.py` (search only, the model is optional through `LLM_URL`).

To install or update on a Pi from a PC, `deploy.sh` copies the files over SSH, builds, runs the test questions and starts the containers:

```bash
DEPLOY_HOST=my-pi ./deploy.sh
```

### Connect a website

Point a Cloudflare Tunnel hostname to `http://localhost:8020`, then call `POST /chiedi` from your backend with the header `x-api-token` and the body `{"domanda": "..."}`. [`examples/nextjs-route.ts`](examples/nextjs-route.ts) is the route used on my site.

## Files

| File | What it does |
|---|---|
| `app.py` | API, search, calls to the model, checks |
| `schede.example.md` | answer format, with invented answers |
| `domande_test.example.txt` | test questions and the expected topic |
| `limiti.example.txt` | private topics, banned words and extra rules for the model |
| `valuta.py` | runs the test questions to tune the thresholds |
| `prova.py` | interactive test from the terminal |
| `docker-compose.yml` | API + llama.cpp server, with CPU and memory limits |
| `deploy.sh` | install or update on the Pi over SSH |

## How I built it

I started with search only: no model, just my answers and a threshold. It already handled most questions, and it could never invent anything. Then I added Qwen2.5 1.5B for questions in between, after trying a 3B model that was too slow on the Pi. Later I let it do simple calculations from my facts, and moved my own limits into a text file I can change without touching the code.

Most of the work was measuring. A fixed set of test questions, worded differently from my examples, shows at once whether a threshold change gives wrong answers. The logged questions show which topics are missing. The checks on generated answers came from reading what the model actually wrote.

The code and comments are partly in Italian, my first language: `schede` are the answer cards, `domanda` is the question, `risposta` the answer.

## License

MIT
