"""Ozon Seller API: FBS-заказы, коды «Честного знака», этикетки, остатки.

Ключи: «Настройки → Seller API» в кабинете Ozon: Client-Id и Api-Key (роль с доступом к отправлениям).
Все методы — POST https://api-seller.ozon.ru/…, тело JSON.

Изменения 2026, на которых спотыкаются:
* списки отправлений v3 отключены — берите /v4/posting/fbs/unfulfilled/list с курсором;
* /v2/posting/fbs/package-label отключён (02.11.2026) — этикетка теперь задание:
  /v3/posting/fbs/package-label/create → /v2/posting/fbs/package-label/get → ссылка на PDF;
* сразу после сборки Ozon отвечает NO_POSTINGS_FOR_BATCH_DOWNLOAD — отправление ещё не перешло
  в «Ожидает отгрузки», подождите 5–20 секунд и повторите.

Товар с обязательной маркировкой (БАД, косметика, одежда…) нельзя собрать без кодов:
сначала /v6/fbs/posting/product/exemplar/create-or-get, затем /v6/fbs/posting/product/exemplar/set
с mark_type = mandatory_mark, и только потом /v4/posting/fbs/ship.
"""
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from chestny_znak import http

OZON_API = "https://api-seller.ozon.ru"


class Ozon:
    def __init__(self, client_id, api_key, api=OZON_API):
        self.headers, self.api = {"Client-Id": str(client_id), "Api-Key": api_key}, api

    def call(self, path, body):
        return http.call("POST", self.api + path, body, self.headers)

    def new_postings(self, days=14):
        """Отправления «Ожидает сборки» за ±days дней по сроку отгрузки."""
        now = datetime.now(timezone.utc)
        out, cursor = [], ""
        for _ in range(50):
            answer = self.call("/v4/posting/fbs/unfulfilled/list", {
                "sort_dir": "ASC", "limit": 100, "cursor": cursor, "with": {"barcodes": True},
                "filter": {"cutoff_from": (now - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z"),
                           "cutoff_to": (now + timedelta(days=days)).strftime("%Y-%m-%dT23:59:59Z"),
                           "statuses": ["awaiting_packaging"]}})
            out += answer.get("postings") or (answer.get("result") or {}).get("postings") or []
            cursor = answer.get("cursor") or ""
            if not answer.get("has_next") or not cursor:
                return out
        return out

    def set_marks(self, posting_number, codes_by_product):
        """codes_by_product: {product_id: ["полный код ЧЗ", …]} — по коду на каждый экземпляр."""
        known = self.call("/v6/fbs/posting/product/exemplar/create-or-get", {"posting_number": posting_number})
        products = []
        for product in known.get("products") or []:
            codes = codes_by_product.get(product.get("product_id")) or []
            if codes:
                products.append({"product_id": product["product_id"], "exemplars": [
                    {"exemplar_id": ex.get("exemplar_id"), "marks": [{"mark": code, "mark_type": "mandatory_mark"}]}
                    for ex, code in zip(product.get("exemplars") or [], codes)]})
        if products:
            self.call("/v6/fbs/posting/product/exemplar/set", {"posting_number": posting_number, "products": products})

    def ship(self, posting_number, items):
        """Собрать отправление одной упаковкой. items: [{"product_id": 123, "quantity": 1}]."""
        return self.call("/v4/posting/fbs/ship", {"posting_number": posting_number,
                                                 "packages": [{"products": items}]})

    def labels_pdf(self, posting_numbers, waits=(5, 10, 15, 20)):
        """PDF этикеток (до 20 отправлений за раз)."""
        for pause in waits + (None,):
            try:
                tasks = self.call("/v3/posting/fbs/package-label/create",
                                  {"posting_numbers": posting_numbers}).get("tasks") or []
                break
            except http.ApiError as exc:
                if pause is None or "NO_POSTINGS_FOR_BATCH_DOWNLOAD" not in exc.text:
                    raise
                time.sleep(pause)
        task = next((t for t in tasks if t.get("task_type") == "big_label"), tasks[0] if tasks else None)
        if not task:
            raise RuntimeError("Ozon не принял задание на этикетки")
        for _ in range(20):
            answer = self.call("/v2/posting/fbs/package-label/get", {"task_id": task["task_id"]})
            code = (answer.get("status") or {}).get("code")
            if code == "completed" and answer.get("file_url"):
                with urllib.request.urlopen(answer["file_url"], timeout=60) as response:
                    return response.read()
            if code == "error":
                raise RuntimeError(f"Ozon не сформировал этикетки: {answer!r:.300}")
            time.sleep(2)
        raise TimeoutError("Ozon ещё готовит этикетки — повторите через минуту")

    def set_stocks(self, stocks):
        """Остатки FBS: [{"offer_id": "арт-1", "stock": 10, "warehouse_id": 123}] (до 100 строк за запрос).
        Сверьте версию метода с документацией Ozon — его обновляют чаще других."""
        return self.call("/v2/products/stocks", {"stocks": stocks})
