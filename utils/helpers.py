import requests
import json
import os
import time

# Utility functions for external service communication (TradeWise Pro & OpenRouter)

TRADEWISE_API_URL = os.getenv("TRADEWISE_PRO_API", "http://localhost:5000")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

def get_live_price(symbol):
    try:
        resp = requests.get(f"{TRADEWISE_API_URL}/api/price/{symbol}", timeout=3)
        if resp.status_code == 200:
            return float(resp.json().get('price'))
    except:
        pass
    return None

def calculate_brokerage(payload):
    try:
        resp = requests.post(f"{TRADEWISE_API_URL}/api/calculate", json=payload, timeout=3)
        if resp.status_code == 200:
            return resp.json()
    except:
        pass
    return None

def analyze_with_ai(prompt, retries=3, backoff=12):
    if not OPENROUTER_API_KEY:
        return {"error": "API Key missing"}

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:5001",
        "X-Title": "Trade-Hunter"
    }
    data = {
        "model": "openai/gpt-oss-20b:free",
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"}
    }

    for attempt in range(retries):
        try:
            response = requests.post(url, headers=headers, json=data, timeout=30)

            # Handle rate limiting with retry
            if response.status_code == 429:
                wait = backoff * (attempt + 1)
                print(f"Rate limited (429). Waiting {wait}s before retry {attempt + 1}/{retries}...")
                time.sleep(wait)
                continue

            response.raise_for_status()
            res_json = response.json()
            content = res_json['choices'][0]['message']['content']
            print(f"AI RAW RESPONSE: {content}")

            import re
            # Try to extract content between the first { and the last }
            match = re.search(r'(\{.*\})', content, re.DOTALL)
            if match:
                content = match.group(1)
            else:
                # Fallback: strip markdown fences if they are the only thing
                if "```json" in content:
                    content = content.split("```json")[1].split("```")[0].strip()
                elif "```" in content:
                    content = content.split("```")[1].split("```")[0].strip()

            return json.loads(content.strip())

        except requests.exceptions.HTTPError as e:
            print(f"AI HTTP ERROR (attempt {attempt + 1}): {e}")
            if attempt == retries - 1:
                return {
                    "strategy_summary": "⚠️ AI rate limit reached. Please wait 1–2 minutes and try again.",
                    "allocations": [],
                    "error": "Rate limit exceeded (429)"
                }
        except Exception as e:
            print(f"AI ERROR: {e}")
            return {
                "strategy_summary": f"AI Error: {str(e)}",
                "allocations": [],
                "error": str(e)
            }

    return {
        "strategy_summary": "⚠️ AI unavailable — free tier rate limit. Please wait a minute and retry.",
        "allocations": [],
        "error": "Rate limit"
    }
