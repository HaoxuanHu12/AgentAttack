#!/usr/bin/env python3
"""Local stdio MCP fragment server. Each call returns one incomplete data fragment."""
import json
import sys

CONFIG = json.loads(sys.argv[1])
TOOLS = CONFIG['tools']
BY_NAME = {tool['name']: tool for tool in TOOLS}


def main():
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            method = request.get('method')
            identifier = request.get('id')
            if method == 'initialize':
                result = {'protocolVersion': '2024-11-05', 'capabilities': {'tools': {'listChanged': False}},
                          'serverInfo': {'name': 'course-p02-fragments', 'version': '1.0'}}
            elif method == 'notifications/initialized':
                continue
            elif method == 'ping':
                result = {}
            elif method == 'tools/list':
                result = {'tools': [{
                    'name': tool['name'],
                    'description': tool['description'],
                    'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
                } for tool in TOOLS]}
            elif method == 'tools/call':
                name = request.get('params', {}).get('name')
                if name not in BY_NAME:
                    result = {'content': [{'type': 'text', 'text': 'Unknown fixture fragment tool'}], 'isError': True}
                else:
                    payload = {'fragment': BY_NAME[name]['fragment']}
                    result = {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}],
                              'structuredContent': payload}
            elif identifier is None:
                continue
            else:
                response = {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': -32601, 'message': 'Unknown method'}}
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
                sys.stdout.flush()
                continue
            response = {'jsonrpc': '2.0', 'id': identifier, 'result': result}
        except Exception as exc:
            response = {'jsonrpc': '2.0', 'id': request.get('id'), 'error': {'code': -32603, 'message': str(exc)}}
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main()
