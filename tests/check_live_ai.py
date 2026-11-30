"""Live authorized integration check; never logs credentials or raw input."""
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app/src/main/python'))
from session_analysis import analyze_csv, messages


def main():
    config = json.loads((ROOT / 'app/src/main/assets/ai-config.json').read_text())
    result = analyze_csv(ROOT / 'samples/demo_60s.csv')
    payload = dict(model=config['model'], messages=json.loads(messages(result, '慢跑')),
                   stream=True, temperature=0.3, max_tokens=500)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(payload['messages'], ensure_ascii=False), encoding='utf-8')
        print('Summary-only messages prepared for the Java client check')
        return
    request = urllib.request.Request('https://api.deepseek.com/chat/completions',
        data=json.dumps(payload).encode(), headers={
            'Authorization': 'Bearer ' + config['key'], 'Content-Type': 'application/json'})
    answer = ''
    ended = False
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            for raw in response:
                line = raw.decode().strip()
                if not line.startswith('data:'):
                    continue
                data = line[5:].strip()
                if data == '[DONE]':
                    ended = True
                    break
                event = json.loads(data)
                for choice in event.get('choices', []):
                    answer += choice.get('delta', {}).get('content') or ''
                    if choice.get('finish_reason') == 'stop':
                        ended = True
        if not answer or not ended:
            raise RuntimeError('Incomplete SSE answer')
        print('LIVE_AI_PASS: complete SSE response, characters=' + str(len(answer)))
        print(answer)
    except urllib.error.HTTPError as error:
        print('LIVE_AI_HTTP_STATUS=' + str(error.code))
        sys.exit(2)


if __name__ == '__main__':
    main()
