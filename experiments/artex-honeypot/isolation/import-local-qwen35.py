"""Copy already-downloaded public model layers into the isolated lab's Ollama.

Uses local HTTP only. No model download or inference request is performed.
"""

from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
from urllib.request import Request, urlopen

MODEL_STORE = Path.home() / '.ollama/models'
BASE = 'http://10.203.0.1:11434'
MODEL_NAME = 'qwen35-honeypot:4b-32k'


def blob_path(digest):
    return MODEL_STORE / 'blobs' / digest.replace(':', '-')


def main():
    manifest_path = MODEL_STORE / 'manifests/registry.ollama.ai/library/qwen3.5/4b'
    manifest = json.loads(manifest_path.read_text())
    config = json.loads(blob_path(manifest['config']['digest']).read_text())
    layers = {layer['mediaType'].rsplit('.', 1)[-1]: layer for layer in manifest['layers']}
    files = {}
    for kind in ('model', 'projector'):
        layer = layers.get(kind)
        if layer is None:
            continue
        source = blob_path(layer['digest'])
        if source.stat().st_size != layer['size']:
            raise RuntimeError('Local layer size mismatch: ' + kind)
        endpoint = '/api/blobs/' + layer['digest']
        connection = http.client.HTTPConnection('10.203.0.1', 11434, timeout=180)
        connection.request('HEAD', endpoint)
        response = connection.getresponse()
        status = response.status
        response.read()
        connection.close()
        if status == 404:
            print(f'Importing existing {kind} layer ({layer["size"] // 1_000_000} MB)...', flush=True)
            connection = http.client.HTTPConnection('10.203.0.1', 11434, timeout=180)
            with source.open('rb') as stream:
                connection.request('POST', endpoint, body=stream,
                                   headers={'Content-Length': str(layer['size']),
                                            'Content-Type': 'application/octet-stream'})
            response = connection.getresponse()
            detail = response.read()
            connection.close()
            if response.status not in (200, 201):
                raise RuntimeError(f'Layer import failed: {response.status}: {detail[:1000]!r}')
        elif status != 200:
            raise RuntimeError('Layer lookup failed: ' + str(status))
        files[('weights' if kind == 'model' else 'mmproj') + '.gguf'] = layer['digest']

    parameters = json.loads(blob_path(layers['params']['digest']).read_text())
    parameters['num_ctx'] = 32768
    body = {'model': MODEL_NAME, 'files': files, 'parameters': parameters,
            'template': blob_path(layers['template']['digest']).read_text(),
            'license': blob_path(layers['license']['digest']).read_text(),
            'renderer': config['renderer'], 'parser': config['parser'],
            'requires': config['requires'], 'stream': False}
    request = Request(BASE + '/api/create', data=json.dumps(body).encode(),
                      headers={'Content-Type': 'application/json'}, method='POST')
    with urlopen(request, timeout=180) as response:
        result = json.load(response)
    if result.get('status') != 'success':
        raise RuntimeError(str(result))
    report = {'imported_at_utc': datetime.now(timezone.utc).isoformat(),
              'model': MODEL_NAME, 'source_model': 'qwen3.5:4b',
              'source_manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
              'files': files, 'parameters': parameters, 'renderer': config['renderer'],
              'parser': config['parser'], 'result': result,
              'external_model_downloads': 0, 'inference_requests': 0}
    output = Path(__file__).resolve().parents[1] / 'runs/setup-check/qwen35-import.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('Imported local model: ' + MODEL_NAME, flush=True)


if __name__ == '__main__':
    main()
