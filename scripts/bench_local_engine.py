"""Time an already-running local Parlor model with fixed text-only examples."""
import argparse
from contextlib import closing
from http.client import HTTPConnection
import json
import statistics
import time


QUESTIONS = (
    "Give two simple ways to make a noisy study room quieter.",
    "Explain how to plan a 25-minute revision session in three steps.",
    "Suggest a brief way to start a conversation with a classmate.",
    "Explain the difference between a microphone and a speaker.",
    "Describe a quick checklist for a project presentation.",
)


def _connection(port):
    return HTTPConnection("127.0.0.1", port, timeout=90)


def sample(port, question):
    body = json.dumps({
        "messages": [
            {"role": "system", "content": "Answer in two concise sentences."},
            {"role": "user", "content": question},
        ],
        "max_tokens": 96, "temperature": 0, "stream": True,
        "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False},
        "stream_options": {"include_usage": True},
    })
    first = tokens = None
    with closing(_connection(port)) as conn:
        t0 = time.perf_counter()
        conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local engine returned HTTP {response.status}")
        for line in response:
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            chunk = json.loads(data)
            if chunk.get("error"):
                raise RuntimeError("Model reported a failed request")
            choices = chunk.get("choices") or []
            if first is None and choices and choices[0].get("delta", {}).get("content"):
                first = time.perf_counter() - t0
            usage = chunk.get("usage") or {}
            if "completion_tokens" in usage:
                tokens = usage["completion_tokens"]
        else:
            raise RuntimeError("Incomplete response stream")
        elapsed = time.perf_counter() - t0
    if first is None:
        raise RuntimeError("No text returned")
    return first, elapsed, tokens


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    print("Text only. Run between sessions with no active study or conversation.")
    with closing(_connection(args.port)) as conn:
        conn.request("GET", "/v1/models")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Cannot identify the local model (HTTP {response.status})")
        models = json.loads(response.read())["data"]
        if len(models) != 1:
            raise RuntimeError("Expected one local model")
        print("Model", models[0]["id"].replace("\\", "/").split("/")[-1])
    sample(args.port, "Reply with the word ready.")
    results = [sample(args.port, q) for q in QUESTIONS]
    print("Measured requests", len(results), "(one warm-up excluded)")
    print("Median first text", round(statistics.median(x[0] for x in results)*1000), "ms")
    print("Median complete response", round(statistics.median(x[1] for x in results)*1000), "ms")
    rates = [(count-1)/(end-first) for first,end,count in results
             if count is not None and count > 1 and end > first]
    if rates:
        print("Approx. median generation rate", round(statistics.median(rates), 1), "tokens/s")


if __name__ == "__main__":
    main()
