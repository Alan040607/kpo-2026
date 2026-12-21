"""Check an already running Compose stack; reuse saved IDs after restart."""
import argparse
import json
from pathlib import Path

import httpx

parser = argparse.ArgumentParser()
parser.add_argument("--verify-saved", action="store_true")
parser.add_argument("--url", default="http://localhost:8000")
args = parser.parse_args()
state = Path(".docker-check.json")
with httpx.Client(base_url=args.url, timeout=40) as client:
    if args.verify_saved:
        saved = json.loads(state.read_text())
        assert client.get('/submissions/' + saved['id']).json()['status'] == 'passed'
        assert client.get('/reports/' + saved['report_id']).json()['success'] is True
        assert client.get('/artifacts/' + saved['artifact_id']).content == b'x=1'
        print("PASS: saved submission, report and artifact are accessible")
    else:
        for content, expected in [(b'x=1', 'passed'), (b'return 1', 'failed')]:
            response = client.post('/submissions', data={'student': 'Container test', 'assignment_id': 'DOCKER-CHECK'},
                                   files={'file': ('main.py', content)})
            assert response.status_code == 201, response.text
            result = response.json()
            assert result['submission']['status'] == expected
            if expected == 'passed':
                state.write_text(json.dumps(result['submission']))
        assert client.get('/ui/assignments/DOCKER-CHECK').status_code == 200
        assert client.get('/assignments/DOCKER-CHECK/reports').json()['summary']['total'] >= 2
        print('PASS: running stack submission, negative report, summary and HTML')
