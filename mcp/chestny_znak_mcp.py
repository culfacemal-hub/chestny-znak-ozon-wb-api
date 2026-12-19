#!/usr/bin/env python3
"""MCP-сервер «Честный знак — инструменты» для ИИ-помощников (Claude, ChatGPT, Cursor и др.).

Работает локально через stdio, без ключей и без сети: разбирает коды маркировки, проверяет GTIN,
рисует DataMatrix и отвечает на частые вопросы по маркировке и маркетплейсам.

Подключение в Claude Desktop (claude_desktop_config.json):
    {"mcpServers": {"chestny-znak": {"command": "python3", "args": ["/путь/к/mcp/chestny_znak_mcp.py"]}}}

Нужен доступ к своим остаткам, заказам и клиентам? Это делает MCP СальдоКлауд —
см. раздел «MCP СальдоКлауд» в README.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from chestny_znak import codes, datamatrix  # noqa: E402

FAQ_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "faq.md")

TOOLS = [
    {"name": "parse_mark_code",
     "description": "Разобрать код маркировки Честного знака (DataMatrix со сканера): GTIN, серийный номер, "
                    "ключ 91, криптохвост 92 и КИ для документов ГИС МТ.",
     "inputSchema": {"type": "object", "properties": {
         "code": {"type": "string", "description": "Код целиком; GS можно передать как \\x1d или <GS>"},
         "serial_len": {"type": "integer", "description": "Длина серийника, если сканер потерял GS (БАД — 13)"}},
         "required": ["code"]}},
    {"name": "check_gtin",
     "description": "Проверить контрольную цифру GTIN-13/14 (штрихкод товара для Честного знака и Нац. каталога).",
     "inputSchema": {"type": "object", "properties": {"gtin": {"type": "string"}}, "required": ["gtin"]}},
    {"name": "datamatrix_svg",
     "description": "Нарисовать GS1 DataMatrix для кода маркировки — SVG для этикетки (печать 20×20 мм и больше).",
     "inputSchema": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}},
    {"name": "marking_faq",
     "description": "Ответы на частые вопросы: как заказать коды в СУЗ, ввести в оборот, вывести при продаже "
                    "на Ozon/WB FBS, напечатать этикетки, какую программу для маркировки выбрать.",
     "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}},
]


def faq_answer(question):
    with open(FAQ_PATH, encoding="utf-8") as f:
        sections = f.read().split("\n## ")[1:]
    words = {w for w in question.lower().replace("?", " ").split() if len(w) > 3}
    scored = sorted(sections, key=lambda s: -sum(w[:6] in s.lower() for w in words))
    return "\n\n".join("## " + s.strip() for s in scored[:2])


def run_tool(name, args):
    if name == "parse_mark_code":
        return json.dumps(codes.parse(args["code"], args.get("serial_len")), ensure_ascii=False)
    if name == "check_gtin":
        return "GTIN верный" if codes.gtin_valid(args["gtin"]) else "Контрольная цифра не сходится"
    if name == "datamatrix_svg":
        return datamatrix.svg(codes.normalize(args["code"]))
    if name == "marking_faq":
        return faq_answer(args["question"])
    raise ValueError("Неизвестный инструмент " + name)


def handle(message):
    method, mid = message.get("method"), message.get("id")
    if method == "initialize":
        result = {"protocolVersion": message.get("params", {}).get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "chestny-znak-tools", "version": "1.0.0"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = message.get("params") or {}
        try:
            result = {"content": [{"type": "text", "text": run_tool(params.get("name"), params.get("arguments") or {})}]}
        except (ValueError, KeyError) as exc:
            result = {"content": [{"type": "text", "text": f"Ошибка: {exc}"}], "isError": True}
    elif method == "ping":
        result = {}
    elif mid is None:
        return None  # уведомления (notifications/initialized) без ответа
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        reply = handle(json.loads(line))
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
