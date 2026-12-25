# BenchMate

Ask a motor testbench what would happen, and get an answer backed by a test it just ran.

> **What happens if the heartbeat is lost at 80%?**
> In simulation, run 1 asked for 80% with heartbeat lost. It reached WARNING at 5.55 s, 0.55 s after the fault began, with health at 75 [run 1 @ 5.55s]. By the end of the fault the controller allowed 80%.

BenchMate is an assistant for [SENTINEL](https://github.com/jatinacharya421ai/sentinel), a motor testbench built by Aymaan Tihami and Jatin Acharya. All of its tests run on a simulation, not on the real hardware.

## How it works

One chat box sends each question to one of three agents. Each can use only its own tools.

| Agent | For | Tools |
| --- | --- | --- |
| Tester | "What happens if…" | runs a test on SENTINEL's C controller, looks up fault codes |
| Analyst | "Why did the last run stop?" | reads stored runs with SQL, looks up fault codes, searches notes |
| Guide | "How is health calculated?" | searches SENTINEL's notes, looks up fault codes |

- **Evidence:** answers cite the run and time, or the note, they came from. Citations that no tool returned are removed before you see the answer.
- **With or without a model:** given a Gemini key, the model calls the tools and writes the answer. Without one, or if the call fails, fixed rules do the job.
- **Limits on use:** 20 questions a minute per visitor and 500 characters per question.

**Stack:** Python, FastAPI, SQLite, C, Gemini function calling, BM25 search, plain JavaScript.

## Results

Rule-based mode, on 28 held-out questions that were not used for tuning (`python -m benchmate.evaluate`):

| Check | Correct |
| --- | --- |
| Right agent | 26 / 28 |
| Right faults understood | 8 / 10 |
| Right note found, or none for off-topic | 13 / 13 |

It misses wording like "pull the network cable", and reads "IMU noise and a lost heartbeat" as a disconnected IMU too. The set is small and was written alongside the project, so treat it as a check, not a benchmark.

The Gemini path is tested with a stand-in for the API. **It has not yet been scored with the real model.**

## Run it

```sh
pip install -r requirements.txt      # also needs a C compiler
uvicorn benchmate.server:app         # http://localhost:8000
python -m pytest -q
```

To use Gemini, set `GEMINI_API_KEY` in the environment first.

## Credits

The idea of one chat box routing to specialist agents was inspired by [CortexAI](https://github.com/ASR222/cortex-ai) by Abhay Singh. The code here is new and was written with AI assistance.
