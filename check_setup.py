"""Check the language-model setup. Run from the project folder:  python check_setup.py

It shows which .env file is read, which keys are loaded, and sends one short test
question to the provider so you can see whether the key is accepted.
"""

import json
import sys
import urllib.error
import urllib.request

import config


def ask(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def test_gemini():
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent"
    body = {"contents": [{"role": "user", "parts": [{"text": "Reply with the word OK."}]}]}
    data = ask(url, {"Content-Type": "application/json", "x-goog-api-key": config.GEMINI_API_KEY}, body)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def list_gemini_models():
    """Names of the models this key can use for generateContent."""
    data = json.loads(urllib.request.urlopen(
        urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models",
                               headers={"x-goog-api-key": config.GEMINI_API_KEY}),
        timeout=30,
    ).read().decode())
    return [m["name"].removeprefix("models/") for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])]


def test_mistral():
    body = {"model": config.MISTRAL_MODEL, "messages": [{"role": "user", "content": "Reply with the word OK."}],
            "max_tokens": 10}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {config.MISTRAL_API_KEY}"}
    data = ask("https://api.mistral.ai/v1/chat/completions", headers, body)
    return data["choices"][0]["message"]["content"].strip()


def main():
    print(f".env file read from: {config.BASE_DIR / '.env'}")
    print(f"  file exists: {(config.BASE_DIR / '.env').exists()}")
    print(f"  GEMINI_API_KEY loaded:  {bool(config.GEMINI_API_KEY)}")
    print(f"  MISTRAL_API_KEY loaded: {bool(config.MISTRAL_API_KEY)}")
    print(f"  LLM_PROVIDER: {config.LLM_PROVIDER}")

    if config.GEMINI_API_KEY and config.LLM_PROVIDER in ("auto", "gemini"):
        name, test = f"Gemini ({config.GEMINI_MODEL})", test_gemini
    elif config.MISTRAL_API_KEY and config.LLM_PROVIDER in ("auto", "mistral"):
        name, test = f"Mistral ({config.MISTRAL_MODEL})", test_mistral
    else:
        print("\nNo usable key found. Add GEMINI_API_KEY=... to the .env file in the project folder.")
        return 1

    print(f"\nSending a test question to {name}...")
    try:
        print(f"  Reply: {test()}")
        print("  RESULT: the key works. Start the app with: streamlit run app.py")
        return 0
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and config.GEMINI_API_KEY:
            print(f"  RESULT: HTTP 404. The model name '{config.GEMINI_MODEL}' was not found. "
                  "The key may be fine; the model is wrong.")
            try:
                names = list_gemini_models()
                print("  Models your key can use (put one after GEMINI_MODEL= in .env):")
                for n in names[:15]:
                    print(f"    {n}")
            except Exception:
                print("  Could not list models. Check the key in Google AI Studio.")
        elif exc.code in (401, 403):
            print(f"  RESULT: HTTP {exc.code}. The key was rejected or is not enabled for the Gemini API. "
                  "Create a new key in Google AI Studio and put it in .env.")
        else:
            print(f"  RESULT: HTTP {exc.code}. Check the key and model name in .env.")
    except OSError:  # URLError and socket timeouts are both OSError
        print("  RESULT: could not reach the provider. Check your internet connection.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
