"""Minimal authenticated deployment probe. Example:

ATLAS_API_TOKEN=... python -m scripts.check_background
"""
import json
import os
import urllib.request


def main():
    url = os.getenv('ATLAS_URL', 'http://127.0.0.1:8000').rstrip('/')
    token = os.getenv('ATLAS_API_TOKEN', '')
    headers = {'Authorization': 'Bearer ' + token} if token else {}
    request = urllib.request.Request(url + '/api/system/background', headers=headers)
    with urllib.request.urlopen(request, timeout=5) as response:
        payload = json.load(response)
    print(json.dumps(payload, indent=2))
    if payload.get('mode') == 'external':
        services = payload.get('services') or {}
        if not services.get('worker', {}).get('online') or not services.get('scheduler', {}).get('online'):
            raise SystemExit('Worker or scheduler heartbeat missing/stale')


if __name__ == '__main__':
    main()
