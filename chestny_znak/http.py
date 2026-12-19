"""Маленький HTTP-помощник на стандартной библиотеке: JSON туда и обратно, понятные ошибки."""
import json
import urllib.error
import urllib.request


class ApiError(RuntimeError):
    def __init__(self, status, text):
        super().__init__(f"HTTP {status}: {text[:500]}")
        self.status, self.text = status, text


def call(method, url, body=None, headers=None, timeout=60, raw_body=None):
    data = raw_body if raw_body is not None else (None if body is None else json.dumps(body, ensure_ascii=False).encode())
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, exc.read().decode("utf-8", "replace")) from None
    try:
        return json.loads(text) if text else {}
    except ValueError:
        return text.strip().strip('"')  # некоторые методы ЧЗ отвечают голой строкой (номер документа)
