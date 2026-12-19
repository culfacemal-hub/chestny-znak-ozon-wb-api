"""Вход в API «Честного знака»: токен True API (ГИС МТ) и токен СУЗ.

Схема одна и та же — «подпиши случайные данные»:
    1. GET  /auth/key                     → {"uuid", "data"}
    2. подписать data своей КЭП (CAdES-BES, ПРИСОЕДИНЁННАЯ подпись, base64)
    3. POST /auth/simpleSignIn            → токен True API (живёт ~10 часов)
       POST /auth/simpleSignIn/<connectionId> → токен СУЗ (clientToken)

connectionId — «Идентификатор соединения» из ЛК СУЗ (Устройства → ваше устройство).
Закрытый ключ никуда не уходит: подпись делается на компьютере с Рутокеном/JaCarta.

Частые ошибки:
* 403 на simpleSignIn — подпись открепленная, а нужна присоединённая;
* «сертификат не найден» — у КриптоПро нет сертификата в хранилище «Личное» текущего пользователя;
* токен «вдруг» перестал работать — прошло 10 часов, получите новый (обновляйте раз в 8 часов).
"""
import base64

from . import http

TRUE_API = "https://markirovka.crpt.ru/api/v3/true-api"   # боевой контур


def _challenge(api):
    key = http.call("GET", f"{api}/auth/key")
    if not isinstance(key, dict) or "uuid" not in key or "data" not in key:
        raise RuntimeError(f"auth/key вернул неожиданный ответ: {key!r:.200}")
    return key


def true_api_token(sign, inn, api=TRUE_API):
    """Токен True API. sign(data: bytes) -> str — присоединённая CAdES-BES подпись в base64."""
    key = _challenge(api)
    answer = http.call("POST", f"{api}/auth/simpleSignIn",
                       {"uuid": key["uuid"], "data": sign(key["data"].encode()), "inn": inn, "unitedToken": True})
    token = answer.get("token") or answer.get("uuidToken")
    if not token:
        raise RuntimeError(f"simpleSignIn не вернул токен: {answer!r:.200}")
    return token


def suz_token(sign, connection_id, api=TRUE_API):
    """Токен СУЗ (заголовок clientToken) по идентификатору соединения устройства."""
    key = _challenge(api)
    answer = http.call("POST", f"{api}/auth/simpleSignIn/{connection_id}",
                       {"uuid": key["uuid"], "data": sign(key["data"].encode())})
    token = answer.get("client_token") or answer.get("token")
    if not token:
        raise RuntimeError(f"СУЗ не выдал токен: {answer!r:.200}")
    return token


# --- Подписание через КриптоПро ЭЦП Browser plug-in / CAdESCOM (Windows) --------------------------

def cryptopro_signer(thumbprint, detached=False):
    """Возвращает функцию sign(data) на CAdESCOM (нужны КриптоПро CSP, CAdESCOM и pywin32).

    detached=False — для входа (simpleSignIn), detached=True — для заказа кодов и документов
    (заголовок X-Signature в СУЗ, поле signature в /lk/documents/create)."""
    def sign(data):
        import win32com.client  # pip install pywin32
        store = win32com.client.Dispatch("CAdESCOM.Store")
        store.Open(2, "My", 0)  # текущий пользователь, «Личное», только чтение
        try:
            found = store.Certificates.Find(0, thumbprint.replace(" ", ""))  # поиск по SHA-1 отпечатку
            if found.Count == 0:
                raise RuntimeError(f"Сертификат {thumbprint} не найден в хранилище «Личное»")
            certificate = found.Item(1)
        finally:
            store.Close()
        signer = win32com.client.Dispatch("CAdESCOM.CPSigner")
        signer.Certificate = certificate
        signed = win32com.client.Dispatch("CAdESCOM.CadesSignedData")
        signed.ContentEncoding = 1  # CADESCOM_BASE64_TO_BINARY
        signed.Content = base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()
        return signed.SignCades(signer, 1, detached).replace("\r", "").replace("\n", "")  # 1 = CAdES-BES
    return sign
