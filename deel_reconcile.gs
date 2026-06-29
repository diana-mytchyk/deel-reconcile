// Google Apps Script: сверка тоталов "Deel invoices" vs "payments" с покраской совпавших.
// Вставить в Google Sheets -> Extensions -> Apps Script, заполнить ID ниже, запустить reconcileDeel.

// ===== КОНФИГ =====
var INVOICES_ID   = 'YOUR_INVOICES_SPREADSHEET_ID'; // документ 1 (вкладка Deel invoices)
var INVOICES_TAB  = 'Deel invoices';
var PAYMENTS_ID   = 'YOUR_PAYMENTS_SPREADSHEET_ID'; // Deel template 2026 (вкладка payments)
var PAYMENTS_TAB  = 'payments';

var INV_DOC_HEADER    = 'Document';        // "Document #" в Deel invoices
var INV_AMOUNT_HEADER = 'Payment amount';  // "Payment amount"
var PAY_DOC_HEADER    = 'Invoice Document'; // "...> Invoice Document"
var PAY_AMOUNT_HEADER = 'Payment Amount';   // "...> Payment Amount (Payment Currency)"

var TOLERANCE   = 1.0;          // допуск расхождения
var MATCH_COLOR = '#b6e0a8';    // зелёный для совпавших
// ==================

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Сверка Deel')
    .addItem('Сверить и покрасить', 'reconcileDeel')
    .addItem('Снять покраску', 'clearColors')
    .addToUi();
}

function parseAmount(v) {
  if (v === '' || v === null || v === undefined) return null;
  if (typeof v === 'number') return v;
  var s = String(v).trim().replace(/[^\d.,-]/g, '');
  if (!s) return null;
  if (s.indexOf(',') >= 0 && s.indexOf('.') >= 0) {
    s = s.replace(/,/g, '');                 // запятая = разряды
  } else if (s.indexOf(',') >= 0) {
    var p = s.split(',');
    s = (p.length === 2 && p[1].length <= 2) ? s.replace(',', '.') : s.replace(/,/g, '');
  }
  var n = parseFloat(s);
  return isNaN(n) ? null : n;
}

function findCol(header, needle) {
  needle = needle.toLowerCase();
  for (var i = 0; i < header.length; i++) {
    if (String(header[i]).toLowerCase().indexOf(needle) >= 0) return i;
  }
  return -1;
}

function reconcileDeel() {
  var invSheet = SpreadsheetApp.openById(INVOICES_ID).getSheetByName(INVOICES_TAB);
  var paySheet = SpreadsheetApp.openById(PAYMENTS_ID).getSheetByName(PAYMENTS_TAB);
  if (!invSheet) throw new Error('Нет вкладки ' + INVOICES_TAB);
  if (!paySheet) throw new Error('Нет вкладки ' + PAYMENTS_TAB);

  var inv = invSheet.getDataRange().getValues();
  var pay = paySheet.getDataRange().getValues();

  // --- группируем инвойсы по Document # ---
  var ih = inv[0];
  var iDoc = findCol(ih, INV_DOC_HEADER), iAmt = findCol(ih, INV_AMOUNT_HEADER);
  if (iDoc < 0 || iAmt < 0) throw new Error('Не нашёл колонки в ' + INVOICES_TAB);
  var totals = {};
  for (var r = 1; r < inv.length; r++) {
    var doc = String(inv[r][iDoc]).trim();
    var amt = parseAmount(inv[r][iAmt]);
    if (!doc || amt === null) continue;
    totals[doc] = (totals[doc] || 0) + amt;
  }

  // --- сверяем с payments и красим ---
  var ph = pay[0];
  var pDoc = findCol(ph, PAY_DOC_HEADER), pAmt = findCol(ph, PAY_AMOUNT_HEADER);
  if (pDoc < 0 || pAmt < 0) throw new Error('Не нашёл колонки в ' + PAYMENTS_TAB);

  var matched = 0, mismatch = [];
  for (var r = 1; r < pay.length; r++) {
    var doc = String(pay[r][pDoc]).trim();
    if (!doc) continue;
    var payAmt = parseAmount(pay[r][pAmt]);
    var invSum = totals.hasOwnProperty(doc) ? totals[doc] : null;
    var cell = paySheet.getRange(r + 1, pAmt + 1); // r+1 строка, pAmt+1 колонка (1-based)
    if (invSum !== null && payAmt !== null && Math.abs(invSum - payAmt) <= TOLERANCE) {
      cell.setBackground(MATCH_COLOR);
      matched++;
    } else {
      cell.setBackground(null); // снять прошлую покраску, если перестало сходиться
      mismatch.push(doc);
    }
  }

  SpreadsheetApp.getActive().toast(
    'Совпало: ' + matched + '. Не сошлось: ' + mismatch.join(', '), 'Сверка Deel', 10);
}

function clearColors() {
  var paySheet = SpreadsheetApp.openById(PAYMENTS_ID).getSheetByName(PAYMENTS_TAB);
  var pay = paySheet.getDataRange().getValues();
  var pAmt = findCol(pay[0], PAY_AMOUNT_HEADER);
  if (pay.length > 1) paySheet.getRange(2, pAmt + 1, pay.length - 1, 1).setBackground(null);
}
