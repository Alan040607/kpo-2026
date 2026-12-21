import httpx
from fastapi import HTTPException


def request(service, method, url, **kwargs):
    try:
        with httpx.Client(timeout=httpx.Timeout(30, connect=3)) as client:
            response = client.request(method, url, **kwargs)
        if response.status_code >= 400:
            code = response.status_code if response.status_code in {404, 413, 415, 503, 504} else 502
            raise HTTPException(code, f"{service}: не удалось выполнить запрос (HTTP {response.status_code})")
        return response
    except httpx.TimeoutException:
        raise HTTPException(504, f"{service}: время ожидания истекло; результат операции может быть неизвестен")
    except httpx.RequestError:
        raise HTTPException(503, f"{service}: сервис недоступен")


def json_request(service, method, url, **kwargs):
    response = request(service, method, url, **kwargs)
    try:
        value = response.json()
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except ValueError:
        raise HTTPException(502, f"{service}: некорректный JSON")
