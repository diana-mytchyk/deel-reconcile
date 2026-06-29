#!/usr/bin/env python3
"""
Deel reconciliation: сверка тоталов между вкладкой "Deel invoices" и вкладкой "payments".

Что делает:
  1. Читает вкладку Deel invoices (документ 1) — строки инвойсов.
  2. Читает вкладку payments (документ 2, Deel template 2026) — суммы платежей.
  3. Группирует инвойсы по "Invoice Document" (= колонка "Document #") и суммирует "Payment amount".
  4. Сверяет с "Payment Amount (Payment Currency)" из payments по ключу Invoice Document / File name.
  5. Печатает отчёт: где сошлось (с допуском ±TOLERANCE), где нет.
  6. С флагом --color заливает зелёным совпавшие ячейки Payment Amount во вкладке payments.

Установка зависимостей:
    pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib

Авторизация (любой из вариантов):
  - Service account: переменная окружения GOOGLE_APPLICATION_CREDENTIALS=/path/to/sa.json
    (нужно расшарить обе таблицы на email сервис-аккаунта; для --color — с правом на редактирование).
  - OAuth: положить credentials.json рядом со скриптом; при первом запуске откроется браузер,
    токен сохранится в token.json.

Примеры:
    python3 deel_reconcile.py                 # только отчёт
    python3 deel_reconcile.py --color         # отчёт + покраска совпавших в payments
    python3 deel_reconcile.py --tolerance 0   # точное равенство
"""

import argparse
import csv
import datetime
import json
import os
import re
import sys
from collections import defaultdict

# ----------------------------- КОНФИГ -----------------------------
# Документ 1 — вкладка "Deel invoices"
INVOICES_SPREADSHEET_ID = os.environ.get("DEEL_INVOICES_SHEET_ID", "YOUR_INVOICES_SPREADSHEET_ID")
INVOICES_SHEET_NAME = "Deel invoices"

# Документ 2 — "Deel template 2026", вкладка "payments"
PAYMENTS_SPREADSHEET_ID = os.environ.get("DEEL_PAYMENTS_SHEET_ID", "YOUR_PAYMENTS_SPREADSHEET_ID")
PAYMENTS_SHEET_NAME = "payments"

# Заголовки колонок (ищутся по подстроке, регистронезависимо).
# Deel invoices:
INV_DOC_HEADER = "Document"          # "Document #"
INV_AMOUNT_HEADER = "Payment amount"  # "Payment amount"
# payments:
PAY_DOC_HEADER = "Invoice Document"   # "...> Invoice Document"
PAY_AMOUNT_HEADER = "Payment Amount"  # "...> Payment Amount (Payment Currency)"

DEFAULT_TOLERANCE = 1.0  # допустимое расхождение в валюте платежа (USD)

# Цвет заливки для совпавших ячеек (светло-зелёный)
MATCH_COLOR = {"red": 0.71, "green": 0.88, "blue": 0.66}

SCOPES_RO = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
SCOPES_RW = ["https://www.googleapis.com/auth/spreadsheets"]
# ------------------------------------------------------------------


def parse_amount(raw):
    """Парсит число из строки: '1,234.56', '8295,45', '$599', '599' -> float | None."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"[^\d,.\-]", "", s)  # убрать валюту, пробелы и пр.
    if not s:
        return None
    if "," in s and "." in s:
        # запятая — разделитель тысяч, точка — десятичный
        s = s.replace(",", "")
    elif "," in s:
        # запятая как десятичный разделитель (европейский формат)
        if s.count(",") == 1 and len(s.split(",")[-1]) in (1, 2):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def write_report(path, results, tolerance):
    """Сохранить отчёт. .json — со штампом времени и допуском; .csv (или иное) — плоская таблица.
    CSV дописывается (append) с колонкой run_date — удобно копить историю сверок."""
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        payload = {
            "run_date": ts,
            "tolerance": tolerance,
            "matched": sum(1 for r in results if r["status"] == "OK"),
            "total": len(results),
            "rows": results,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    else:
        fields = ["run_date", "invoice_document", "deel_invoices_sum",
                  "deel_invoices_rows", "payments_amount", "diff", "status"]
        exists = os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            if not exists:
                w.writeheader()
            for r in results:
                w.writerow({"run_date": ts, **r})


def get_credentials(need_write):
    """Service account через GOOGLE_APPLICATION_CREDENTIALS, иначе OAuth (credentials.json/token.json)."""
    scopes = SCOPES_RW if need_write else SCOPES_RO
    sa_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if sa_path and os.path.exists(sa_path):
        from google.oauth2 import service_account
        return service_account.Credentials.from_service_account_file(sa_path, scopes=scopes)

    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request

    here = os.path.dirname(os.path.abspath(__file__))
    token_path = os.path.join(here, "token.json")
    creds_path = os.path.join(here, "credentials.json")
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, scopes)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(creds_path):
                sys.exit(
                    "Нет авторизации: задай GOOGLE_APPLICATION_CREDENTIALS (service account) "
                    "или положи credentials.json рядом со скриптом."
                )
            flow = InstalledAppFlow.from_client_secrets_file(creds_path, scopes)
            creds = flow.run_local_server(port=0)
        with open(token_path, "w") as f:
            f.write(creds.to_json())
    return creds


def find_col(header_row, needle):
    """Индекс первой колонки, в заголовке которой есть needle (регистронезависимо)."""
    needle = needle.lower()
    for i, h in enumerate(header_row):
        if needle in str(h).lower():
            return i
    return -1


def read_sheet(service, spreadsheet_id, sheet_name):
    resp = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=spreadsheet_id, range=sheet_name, valueRenderOption="UNFORMATTED_VALUE")
        .execute()
    )
    return resp.get("values", [])


def get_sheet_id(service, spreadsheet_id, sheet_name):
    meta = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    for sh in meta.get("sheets", []):
        if sh["properties"]["title"] == sheet_name:
            return sh["properties"]["sheetId"]
    raise ValueError(f"Вкладка '{sheet_name}' не найдена в {spreadsheet_id}")


def load_invoice_totals(rows):
    """Суммы Payment amount по Document # из вкладки Deel invoices."""
    if not rows:
        return {}
    header = rows[0]
    ci_doc = find_col(header, INV_DOC_HEADER)
    ci_amt = find_col(header, INV_AMOUNT_HEADER)
    if ci_doc < 0 or ci_amt < 0:
        sys.exit(f"Не нашёл колонки в Deel invoices: doc={ci_doc}, amount={ci_amt}. Заголовок: {header}")
    totals = defaultdict(float)
    counts = defaultdict(int)
    for r in rows[1:]:
        if len(r) <= max(ci_doc, ci_amt):
            continue
        doc = str(r[ci_doc]).strip()
        amt = parse_amount(r[ci_amt])
        if not doc or amt is None:
            continue
        totals[doc] += amt
        counts[doc] += 1
    return {k: (round(v, 2), counts[k]) for k, v in totals.items()}


def load_payments(rows):
    """{Invoice Document: (amount, row_index_0based)} из вкладки payments."""
    if not rows:
        return {}, -1
    header = rows[0]
    ci_doc = find_col(header, PAY_DOC_HEADER)
    ci_amt = find_col(header, PAY_AMOUNT_HEADER)
    if ci_doc < 0 or ci_amt < 0:
        sys.exit(f"Не нашёл колонки в payments: doc={ci_doc}, amount={ci_amt}. Заголовок: {header}")
    out = {}
    for idx, r in enumerate(rows[1:], start=1):  # idx — 0-based номер строки в листе
        if len(r) <= max(ci_doc, ci_amt):
            continue
        doc = str(r[ci_doc]).strip()
        amt = parse_amount(r[ci_amt])
        if not doc or amt is None:
            continue
        out[doc] = (round(amt, 2), idx, ci_amt)
    return out, ci_amt


def main():
    ap = argparse.ArgumentParser(description="Сверка Deel invoices vs payments")
    ap.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE,
                    help=f"Допуск расхождения (по умолчанию {DEFAULT_TOLERANCE})")
    ap.add_argument("--color", action="store_true",
                    help="Залить совпавшие ячейки Payment Amount зелёным во вкладке payments")
    ap.add_argument("--check", action="store_true",
                    help="Тихий режим для расписаний/CI: код выхода 0 = всё сошлось, 1 = есть расхождения")
    ap.add_argument("--out", metavar="FILE",
                    help="Сохранить отчёт в файл (.csv или .json) для истории сверок")
    args = ap.parse_args()

    from googleapiclient.discovery import build
    creds = get_credentials(need_write=args.color)
    service = build("sheets", "v4", credentials=creds)

    inv_rows = read_sheet(service, INVOICES_SPREADSHEET_ID, INVOICES_SHEET_NAME)
    pay_rows = read_sheet(service, PAYMENTS_SPREADSHEET_ID, PAYMENTS_SHEET_NAME)

    inv = load_invoice_totals(inv_rows)
    pay, pay_amt_col = load_payments(pay_rows)

    all_docs = sorted(set(inv) | set(d for d in pay))
    quiet = args.check and not args.color
    if not quiet:
        print(f"\nДопуск: ±{args.tolerance}\n")
        print(f"{'Invoice Document':16}{'Deel invoices':>16}{'payments':>14}{'Δ':>12}  Статус")
        print("-" * 72)

    matched_rows = []   # (row_index_0based, col_index_0based)
    discrepancies = []  # документы, которые не сошлись
    results = []        # строки отчёта для --out
    for doc in all_docs:
        inv_sum = inv.get(doc, (None,))[0]
        inv_cnt = inv.get(doc, (None, 0))[1]
        pay_rec = pay.get(doc)
        pay_amt = pay_rec[0] if pay_rec else None
        if inv_sum is None:
            status = "нет в Deel invoices"
            d = None
            discrepancies.append(doc)
        elif pay_amt is None:
            status = "нет в payments"
            d = None
            discrepancies.append(doc)
        else:
            d = round(inv_sum - pay_amt, 2)
            if abs(d) <= args.tolerance:
                status = "OK"
                matched_rows.append((pay_rec[1], pay_rec[2]))
            else:
                status = "РАСХОЖДЕНИЕ"
                discrepancies.append(doc)
        results.append({
            "invoice_document": doc,
            "deel_invoices_sum": inv_sum,
            "deel_invoices_rows": inv_cnt,
            "payments_amount": pay_amt,
            "diff": d,
            "status": status,
        })
        if not quiet:
            si = f"{inv_sum:,.2f}" if inv_sum is not None else "—"
            sp = f"{pay_amt:,.2f}" if pay_amt is not None else "—"
            sd = f"{d:,.2f}" if d is not None else "—"
            print(f"{doc:16}{si:>16}{sp:>14}{sd:>12}  {status}")

    if not quiet:
        print(f"\nСовпало: {len(matched_rows)} из {len(all_docs)}")
        if discrepancies:
            print(f"Не сошлось ({len(discrepancies)}): {', '.join(discrepancies)}")

    if args.out:
        write_report(args.out, results, args.tolerance)
        if not quiet:
            print(f"Отчёт сохранён: {args.out}")

    if args.color:
        if not matched_rows:
            print("Нечего красить.")
            return
        sheet_id = get_sheet_id(service, PAYMENTS_SPREADSHEET_ID, PAYMENTS_SHEET_NAME)
        requests = []
        for row0, col0 in matched_rows:
            requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": row0,
                        "endRowIndex": row0 + 1,
                        "startColumnIndex": col0,
                        "endColumnIndex": col0 + 1,
                    },
                    "cell": {"userEnteredFormat": {"backgroundColor": MATCH_COLOR}},
                    "fields": "userEnteredFormat.backgroundColor",
                }
            })
        service.spreadsheets().batchUpdate(
            spreadsheetId=PAYMENTS_SPREADSHEET_ID,
            body={"requests": requests},
        ).execute()
        print(f"Покрашено ячеек: {len(requests)} во вкладке '{PAYMENTS_SHEET_NAME}'.")

    if args.check:
        if discrepancies:
            print(f"CHECK: расхождений {len(discrepancies)}: {', '.join(discrepancies)}", file=sys.stderr)
            sys.exit(1)
        print("CHECK: всё сошлось", file=sys.stderr)
        sys.exit(0)


if __name__ == "__main__":
    main()
