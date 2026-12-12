import binascii
import hashlib
import http.client
import json
import re
import ssl
from contextlib import contextmanager
from dataclasses import replace
from urllib.parse import urlencode, urlsplit


class CoreError(RuntimeError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class APIError(CoreError):
    def __init__(self, status):
        self.status = status
        super().__init__("Core отклонил токен устройства. Откройте a1d config."
                         if status in {401, 403} else f"Ошибка API Core (HTTP {status}).")


@contextmanager
def exchange(profile, context, path, *, authenticated=False, data=None, accept="application/json",
             timeout=10):
    address = urlsplit(profile.server)
    connection = http.client.HTTPSConnection(address.hostname, address.port, timeout=timeout,
                                             context=context)
    headers = {"Accept": accept}
    try:
        connection.connect()
        if authenticated:
            headers["Authorization"] = f"Bearer {profile.token}"
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection.request("POST" if data is not None else "GET", path, body=body, headers=headers)
        with connection.getresponse() as response:
            yield response
    except ssl.SSLCertVerificationError:
        raise CoreError("TLS не подтвердил сертификат Core. Проверьте адрес, CA и время.", "tls") from None
    except (OSError, http.client.HTTPException):
        raise CoreError("Не удалось связаться с Core. Проверьте HTTPS-адрес, порт и сеть.", "network") from None
    finally:
        connection.close()


def request(profile, context, path, *, authenticated=False, data=None):
    limit = 8 * 1024 * 1024 if authenticated else 65536
    with exchange(profile, context, path, authenticated=authenticated, data=data,
                  timeout=900 if data is not None else 10) as response:
        if response.status != 200:
            return response.status, b""
        body = response.read(limit + 1)
        if len(body) > limit:
            raise CoreError("Ответ Core превышает допустимый размер.")
        return response.status, body


def download_ca(profile):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    status, body = request(profile, context, "/a1dos/ca.crt")
    if status != 200:
        raise CoreError(f"Core не выдал публичную CA (HTTP {status}). Проверьте адрес и порт.", "ca_download")
    try:
        return body.decode("ascii").strip()
    except UnicodeError:
        raise CoreError("Сервер вернул сертификат в неизвестном формате.") from None


def verified_context(profile, certificate):
    try:
        if not re.fullmatch(r"-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----",
                            certificate):
            raise ValueError
        der = ssl.PEM_cert_to_DER_cert(certificate)
    except (ValueError, binascii.Error):
        raise CoreError("Ожидается один корневой сертификат в формате PEM.") from None
    if hashlib.sha256(der).hexdigest() != profile.ca_sha256:
        raise CoreError("Отпечаток CA не совпадает. Сверьте SHA-256 в панели Core.", "fingerprint")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        context.load_verify_locations(cadata=certificate)
    except ssl.SSLError:
        raise CoreError("Полученный сертификат CA не удалось загрузить.") from None
    return context


def json_object(body):
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise CoreError("Core вернул некорректный ответ клиентского API.")
    return data


class Client:
    def __init__(self, profile):
        certificate = profile.ca_pem if profile.ca_pem is not None else download_ca(profile)
        self.context = verified_context(profile, certificate)
        self.profile = replace(profile, ca_pem=certificate)
        self.features = frozenset()
        self.mode = "API 2.0"
        self.initial_state = None
        try:
            capabilities = self.call("capabilities")
        except APIError as error:
            if error.status != 404:
                raise
            self.initial_state = self.state()
            self.mode = "базовый JSON"
        else:
            features = capabilities.get("features")
            if capabilities.get("protocol") != "2.0" or not isinstance(features, list) or not all(
                    isinstance(value, str) for value in features):
                raise CoreError("Core не подтвердил клиентский протокол 2.0.")
            self.features = frozenset(features)

    def call(self, endpoint, data=None, **params):
        path = "/api/v2/" + endpoint
        if params:
            path += "?" + urlencode(params)
        status, body = request(self.profile, self.context, path, authenticated=True, data=data)
        if status != 200:
            raise APIError(status)
        return json_object(body)

    def stream(self, data, receive):
        with exchange(self.profile, self.context, "/api/v2/chat/stream", authenticated=True,
                      data=data, accept="text/event-stream", timeout=60) as response:
            if response.status != 200:
                raise APIError(response.status)
            if response.headers.get_content_type() != "text/event-stream":
                raise CoreError("Core не вернул ожидаемый поток SSE.")
            event, lines, size = "", [], 0
            while raw := response.readline(1024 * 1024 + 1):
                size += len(raw)
                if size > 8 * 1024 * 1024 or len(raw) > 1024 * 1024:
                    raise CoreError("Событие SSE превышает допустимый размер.")
                try:
                    line = raw.decode("utf-8").rstrip("\r\n")
                except UnicodeError:
                    raise CoreError("Core вернул некорректный текст SSE.") from None
                if not line:
                    if lines and event in {"delta", "status", "final", "error"}:
                        payload = json_object("\n".join(lines))
                        if event == "final":
                            return payload
                        if event == "error":
                            code = payload.get("status")
                            raise APIError(code if type(code) is int else 502)
                        receive(event, payload)
                    event, lines, size = "", [], 0
                elif line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    lines.append(line[5:].removeprefix(" "))
        raise CoreError("Поток Core завершился до итогового ответа.")

    def state(self):
        state = self.call("state")
        if (not isinstance(state.get("legacy_history"), bool)
                or type(state.get("cursor")) is not int
                or state.get("active_project") is not None and not isinstance(state["active_project"], str)):
            raise CoreError("Ответ состояния Core не соответствует базовому JSON-контракту.")
        return state

