#!/usr/bin/env python3
"""
spend_leak_radar.py - $0 Local Business Card & Bank Statement Leak Auditor

Reads any standard bank or corporate card CSV export (Chase, Amex, Mercury,
Brex, Ramp, QuickBooks, or spreadsheet export), normalizes merchant names and
sign conventions, offsets refunded charges, and flags:
  - DOUBLE_CHARGE        (un-refunded identical charges within N days)
  - SHADOW_DUPLICATE_CARD (same recurring SaaS billed across 2+ cards)
  - PRICE_CREEP          (silent recurring subscription price increases)
  - LARGE_OUTLIER        (sudden overage/seat spike vs merchant history)
  - FEE_LEAK             (bank, late, wire, FX, overdraft, interest fees)

Outputs findings.csv, recurring_ledger.csv, dispute_and_cancel_drafts.md,
quarantine.csv, and spend_report.json locally. Zero external uploads, $0.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple


VERSION = "1.0.0"

DATE_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%Y/%m/%d",
    "%d-%b-%Y",
    "%b %d, %Y",
    "%m-%d-%Y",
)

COL_ALIASES = {
    "date": ("date", "transaction_date", "trans_date", "post_date", "posted_date", "tx_date", "posting_date"),
    "merchant": ("merchant", "description", "merchant_name", "vendor", "payee", "name", "memo"),
    "amount": ("amount", "transaction_amount", "amt", "total", "usd_amount"),
    "debit": ("debit", "withdrawal", "charge", "outflow"),
    "credit": ("credit", "deposit", "refund", "inflow"),
    "type": ("type", "transaction_type", "tx_type", "dr_cr"),
    "card": ("card", "card_last4", "account", "cardholder", "member", "card_number", "account_name"),
    "category": ("category", "mcc_category", "expense_category"),
    "currency": ("currency", "curr", "ccy"),
    "status": ("status", "state", "tx_status"),
}

NON_POSTED_STATUSES = {"pending", "void", "voided", "declined", "failed", "cancelled", "canceled", "reversed"}

PAYMENT_PATTERNS = re.compile(
    r"\b(AUTOPAY\s+PAYMENT|PAYMENT\s*-?\s*THANK\s+YOU|ONLINE\s+PAYMENT\s+THANK\s+YOU|"
    r"ACH\s+PAYMENT\s+RECEIVED|CARD\s+PAYMENT|CREDIT\s+CARD\s+PAYMENT|"
    r"BALANCE\s+TRANSFER|INTERNAL\s+TRANSFER|OWNER\s+DRAW)\b",
    re.IGNORECASE,
)

REFUND_TYPE_WORDS = {"refund", "return", "credit", "reversal", "chargeback", "rebate", "cashback"}

FEE_PATTERNS = re.compile(
    r"\b(LATE\s+FEE|OVERDRAFT\s+FEE|NSF\s+FEE|WIRE\s+FEE|INCOMING\s+WIRE\s+FEE|"
    r"OUTGOING\s+WIRE\s+FEE|FOREIGN\s+TRANSACTION\s+FEE|FX\s+FEE|INTL\s+TRANSACTION\s+FEE|"
    r"FINANCE\s+CHARGE|INTEREST\s+CHARGE|MONTHLY\s+MAINTENANCE\s+FEE|RETURNED\s+ITEM\s+FEE|"
    r"SERVICE\s+CHARGE|ANNUAL\s+MEMBERSHIP\s+FEE|CARD\s+REPLACEMENT\s+FEE)\b",
    re.IGNORECASE,
)

PROCESSOR_PREFIXES = re.compile(
    r"^(SQ\s*\*\s*|TST\s*\*\s*|PAYPAL\s*\*\s*|STRIPE\s*\*\s*|SP\s+|"
    r"PP\s*\*\s*|FS\s*\*\s*|PADDLE\.NET\*\s*|LS\s+|BT\*\s*)",
    re.IGNORECASE,
)

TRAILING_STATE_CITY = re.compile(
    r"\s+(?:SAN\s+FRANCISCO|NEW\s+YORK|SEATTLE|AUSTIN|PORTLAND|CHICAGO|BOSTON|"
    r"LOS\s+ANGELES|DENVER|ATLANTA|MIAMI|DALLAS|SAN\s+JOSE|MOUNTAIN\s+VIEW|"
    r"MENLO\s+PARK|REDWOOD\s+CITY|PALO\s+ALTO|BROOKLYN|WILMINGTON|DOVER)\s+[A-Z]{2}$"
)

TRAILING_US_STATE = re.compile(r"\s+(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)$")


def q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fmt_money(val: Decimal) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}${q2(abs(val)):,.2f}"


def parse_date(raw: str) -> Optional[dt.date]:
    s = (raw or "").strip()
    if not s:
        return None
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        try:
            return dt.date.fromisoformat(s[:10])
        except ValueError:
            pass
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_decimal(raw: str) -> Optional[Decimal]:
    s = (raw or "").strip()
    if not s:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = s.replace("$", "").replace(",", "").replace(" ", "")
    if s.startswith("+"):
        s = s[1:]
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return -d if neg else d


def normalize_merchant(raw: str) -> str:
    s = (raw or "").strip().upper()
    s = PROCESSOR_PREFIXES.sub("", s)
    s = re.sub(r"HTTPS?://\S+", " ", s)
    s = re.sub(r"\.(COM|IO|AI|CO|NET|ORG)/BILL\b", " ", s)
    s = re.sub(r"\.(COM|IO|AI|CO|NET|ORG)\b", " ", s)
    s = re.sub(r"\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b", " ", s)
    s = re.sub(r"\bINV[-#\s]?\d+\b", " ", s)
    s = re.sub(r"[*#](?=[A-Z0-9-]*\d)[A-Z0-9-]{2,}", " ", s)
    s = re.sub(r"\b\d{4,}\b", " ", s)
    s = re.sub(r"[^A-Z0-9&\s-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = TRAILING_STATE_CITY.sub("", s).strip()
    if len(s.split()) >= 3:
        s = TRAILING_US_STATE.sub("", s).strip()
    s = re.sub(r"\b(STORE|UNIT|LOC)\s+\d+$", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s or (raw or "").strip().upper()


@dataclass
class Transaction:
    line_num: int
    date: dt.date
    raw_merchant: str
    merchant_key: str
    amount: Decimal  # positive = spend/charge, negative = refund/credit
    card: str
    category: str
    tx_type: str
    refund_offset: bool = False


@dataclass
class QuarantineRow:
    line_num: int
    reason: str
    detail: str
    raw: str


@dataclass
class RecurringVendor:
    merchant_key: str
    cadence: str  # WEEKLY, MONTHLY, QUARTERLY
    periods_per_year: int
    charge_count: int
    cards: List[str]
    first_date: dt.date
    last_date: dt.date
    first_amount: Decimal
    latest_amount: Decimal
    total_spend: Decimal
    annualized_spend: Decimal
    median_gap_days: float
    price_change_pct: Decimal


@dataclass
class Finding:
    finding_id: str
    severity: str  # HIGH, MEDIUM, LOW
    kind: str  # DOUBLE_CHARGE, SHADOW_DUPLICATE_CARD, PRICE_CREEP, LARGE_OUTLIER, FEE_LEAK
    merchant_key: str
    card: str
    direct_impact: Decimal
    annualized_impact: Decimal
    first_date: dt.date
    last_date: dt.date
    summary: str
    evidence: str
    line_nums: List[int] = field(default_factory=list)


def resolve_columns(fieldnames: List[str]) -> Dict[str, Optional[str]]:
    lower_map = {f.strip().lower().replace(" ", "_"): f for f in fieldnames if f is not None}
    resolved: Dict[str, Optional[str]] = {}
    for canonical, aliases in COL_ALIASES.items():
        found = None
        for alias in aliases:
            if alias in lower_map:
                found = lower_map[alias]
                break
        resolved[canonical] = found
    return resolved


def load_and_normalize(
    csv_path: str,
    sign_mode: str = "auto",
) -> Tuple[List[Transaction], List[QuarantineRow], Dict[str, int], str]:
    quarantine: List[QuarantineRow] = []
    stats = {
        "total_rows": 0,
        "valid_charges": 0,
        "valid_refunds": 0,
        "skipped_non_posted": 0,
        "skipped_zero": 0,
        "excluded_payments": 0,
        "quarantined": 0,
    }

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV file has no header row.")
        cols = resolve_columns(reader.fieldnames)
        if not cols["date"] or not cols["merchant"]:
            raise ValueError(
                f"CSV missing required date or merchant/description column. Found headers: {reader.fieldnames}"
            )
        if not cols["amount"] and not (cols["debit"] or cols["credit"]):
            raise ValueError(
                f"CSV missing amount (or debit/credit) column. Found headers: {reader.fieldnames}"
            )

        raw_parsed = []
        for idx, row in enumerate(reader, start=2):
            stats["total_rows"] += 1
            raw_str = json.dumps(row, ensure_ascii=False)

            if cols["status"]:
                st = (row.get(cols["status"]) or "").strip().lower()
                if st in NON_POSTED_STATUSES:
                    stats["skipped_non_posted"] += 1
                    continue

            if cols["currency"]:
                ccy = (row.get(cols["currency"]) or "").strip().upper()
                if ccy and ccy != "USD":
                    quarantine.append(QuarantineRow(idx, "NON_USD_CURRENCY", f"currency={ccy}", raw_str))
                    stats["quarantined"] += 1
                    continue

            d_raw = row.get(cols["date"]) or ""
            tx_date = parse_date(d_raw)
            if tx_date is None:
                quarantine.append(QuarantineRow(idx, "BAD_DATE", f"date={d_raw!r}", raw_str))
                stats["quarantined"] += 1
                continue

            m_raw = (row.get(cols["merchant"]) or "").strip()
            if not m_raw:
                quarantine.append(QuarantineRow(idx, "BLANK_MERCHANT", "empty merchant/description", raw_str))
                stats["quarantined"] += 1
                continue

            if PAYMENT_PATTERNS.search(m_raw):
                stats["excluded_payments"] += 1
                continue

            amt: Optional[Decimal] = None
            from_split = False
            if cols["debit"] or cols["credit"]:
                d_str = (row.get(cols["debit"]) or "").strip() if cols["debit"] else ""
                c_str = (row.get(cols["credit"]) or "").strip() if cols["credit"] else ""
                if d_str or c_str:
                    from_split = True
                    d_val = parse_decimal(d_str) if d_str else Decimal("0")
                    c_val = parse_decimal(c_str) if c_str else Decimal("0")
                    if d_val is None or c_val is None:
                        quarantine.append(QuarantineRow(idx, "BAD_AMOUNT", f"debit={d_str!r}, credit={c_str!r}", raw_str))
                        stats["quarantined"] += 1
                        continue
                    if d_val != 0 and c_val != 0:
                        quarantine.append(QuarantineRow(idx, "BAD_AMOUNT", "both debit and credit non-zero", raw_str))
                        stats["quarantined"] += 1
                        continue
                    amt = abs(d_val) if d_val != 0 else -abs(c_val)

            if amt is None and cols["amount"]:
                a_raw = row.get(cols["amount"]) or ""
                amt = parse_decimal(a_raw)
                if amt is None:
                    quarantine.append(QuarantineRow(idx, "BAD_AMOUNT", f"amount={a_raw!r}", raw_str))
                    stats["quarantined"] += 1
                    continue

            if amt is None:
                quarantine.append(QuarantineRow(idx, "BAD_AMOUNT", "no amount found", raw_str))
                stats["quarantined"] += 1
                continue

            if amt == 0:
                stats["skipped_zero"] += 1
                continue

            tx_type = (row.get(cols["type"]) or "").strip().lower() if cols["type"] else ""
            card = (row.get(cols["card"]) or "").strip() if cols["card"] else ""
            if not card:
                card = "CARD-DEFAULT"
            category = (row.get(cols["category"]) or "").strip() if cols["category"] else ""

            raw_parsed.append((idx, tx_date, m_raw, amt, card, category, tx_type, from_split))

    effective_mode = sign_mode
    if sign_mode == "auto":
        single_amts = [r[3] for r in raw_parsed if not r[7] and r[6] not in REFUND_TYPE_WORDS]
        neg_cnt = sum(1 for a in single_amts if a < 0)
        pos_cnt = sum(1 for a in single_amts if a > 0)
        effective_mode = "negative-debits" if neg_cnt > pos_cnt else "positive-debits"

    txns: List[Transaction] = []
    for idx, tx_date, m_raw, amt, card, category, tx_type, from_split in raw_parsed:
        if from_split:
            norm_amt = amt
        else:
            if effective_mode == "negative-debits":
                norm_amt = -amt
            else:
                norm_amt = amt
            if tx_type in REFUND_TYPE_WORDS and norm_amt > 0:
                norm_amt = -norm_amt

        if norm_amt > 0:
            stats["valid_charges"] += 1
        else:
            stats["valid_refunds"] += 1

        txns.append(
            Transaction(
                line_num=idx,
                date=tx_date,
                raw_merchant=m_raw,
                merchant_key=normalize_merchant(m_raw),
                amount=q2(norm_amt),
                card=card,
                category=category,
                tx_type=tx_type,
            )
        )

    txns.sort(key=lambda t: (t.date, t.line_num))
    return txns, quarantine, stats, effective_mode


def offset_refunded_charges(txns: List[Transaction], refund_window_days: int = 14) -> int:
    """Pair refunds with matching prior charges (same merchant_key, card, exact amount)
    so already-reversed double charges are not falsely flagged."""
    charges_by_key: Dict[Tuple[str, str, Decimal], List[Transaction]] = defaultdict(list)
    refunds: List[Transaction] = []
    for t in txns:
        if t.amount > 0:
            charges_by_key[(t.merchant_key, t.card, t.amount)].append(t)
        elif t.amount < 0:
            refunds.append(t)

    offset_count = 0
    for r in refunds:
        key = (r.merchant_key, r.card, abs(r.amount))
        candidates = charges_by_key.get(key, [])
        matched = None
        for c in reversed(candidates):
            if c.refund_offset:
                continue
            delta = (r.date - c.date).days
            if 0 <= delta <= refund_window_days:
                matched = c
                break
        if matched is not None:
            matched.refund_offset = True
            r.refund_offset = True
            offset_count += 1
    return offset_count


def classify_cadence(gaps: List[int]) -> Optional[Tuple[str, int, float]]:
    if len(gaps) < 2:
        return None
    med = float(statistics.median(gaps))
    specs = [
        ("WEEKLY", 52, 6, 8),
        ("MONTHLY", 12, 26, 35),
        ("QUARTERLY", 4, 85, 96),
    ]
    for name, ppy, lo, hi in specs:
        if lo <= med <= hi:
            in_band = sum(1 for g in gaps if lo <= g <= hi)
            if in_band / len(gaps) >= 0.60:
                return name, ppy, med
    return None


def analyze_transactions(
    txns: List[Transaction],
    double_window_days: int = 2,
    creep_pct: Decimal = Decimal("5.0"),
    creep_min_dollars: Decimal = Decimal("2.00"),
    outlier_multiplier: Decimal = Decimal("3.0"),
    outlier_min_dollars: Decimal = Decimal("50.00"),
) -> Tuple[List[Finding], List[RecurringVendor], Dict[str, Decimal]]:
    findings: List[Finding] = []
    recurring: List[RecurringVendor] = []
    f_seq = 0

    def next_id(prefix: str) -> str:
        nonlocal f_seq
        f_seq += 1
        return f"{prefix}-{f_seq:03d}"

    active_charges = [t for t in txns if t.amount > 0 and not t.refund_offset]
    fee_charges = [t for t in active_charges if FEE_PATTERNS.search(t.raw_merchant)]
    non_fee_charges = [t for t in active_charges if not FEE_PATTERNS.search(t.raw_merchant)]

    # 1. DOUBLE_CHARGE
    by_mc_amt: Dict[Tuple[str, str, Decimal], List[Transaction]] = defaultdict(list)
    for t in non_fee_charges:
        if t.amount >= Decimal("1.00"):
            by_mc_amt[(t.merchant_key, t.card, t.amount)].append(t)

    double_charge_lines = set()
    for (mkey, card, amt), group in sorted(by_mc_amt.items()):
        if len(group) < 2:
            continue
        group.sort(key=lambda x: (x.date, x.line_num))
        cluster: List[Transaction] = [group[0]]
        clusters: List[List[Transaction]] = []
        for t in group[1:]:
            if (t.date - cluster[-1].date).days <= double_window_days:
                cluster.append(t)
            else:
                if len(cluster) >= 2:
                    clusters.append(cluster)
                cluster = [t]
        if len(cluster) >= 2:
            clusters.append(cluster)

        for cl in clusters:
            extra = len(cl) - 1
            direct = q2(amt * extra)
            for item in cl:
                double_charge_lines.add(item.line_num)
            dates_str = ", ".join(x.date.isoformat() for x in cl)
            findings.append(
                Finding(
                    finding_id=next_id("DBL"),
                    severity="HIGH",
                    kind="DOUBLE_CHARGE",
                    merchant_key=mkey,
                    card=card,
                    direct_impact=direct,
                    annualized_impact=direct,
                    first_date=cl[0].date,
                    last_date=cl[-1].date,
                    summary=f"{len(cl)} identical charges of {fmt_money(amt)} within {double_window_days}d (no refund found)",
                    evidence=f"Dates: {dates_str}; raw={cl[0].raw_merchant!r}",
                    line_nums=[x.line_num for x in cl],
                )
            )

    # 2. RECURRING_SUBSCRIPTION & PRICE_CREEP
    by_mc: Dict[Tuple[str, str], List[Transaction]] = defaultdict(list)
    for t in non_fee_charges:
        by_mc[(t.merchant_key, t.card)].append(t)

    recurring_by_merchant: Dict[str, List[Tuple[str, List[Transaction], str, int]]] = defaultdict(list)
    for (mkey, card), group in sorted(by_mc.items()):
        group.sort(key=lambda x: (x.date, x.line_num))
        deduped: List[Transaction] = []
        for t in group:
            if deduped and (t.date - deduped[-1].date).days <= 2 and t.amount == deduped[-1].amount:
                continue
            deduped.append(t)
        if len(deduped) < 3:
            continue
        gaps = [(deduped[i].date - deduped[i - 1].date).days for i in range(1, len(deduped))]
        cad = classify_cadence(gaps)
        if cad is None:
            continue
        cadence, ppy, med_gap = cad
        recurring_by_merchant[mkey].append((card, deduped, cadence, ppy))

        first_amt = deduped[0].amount
        latest_amt = deduped[-1].amount
        total_sp = sum((x.amount for x in deduped), Decimal("0.00"))
        ann_sp = q2(latest_amt * ppy)
        pct_chg = q2(((latest_amt - first_amt) / first_amt) * Decimal("100")) if first_amt > 0 else Decimal("0.00")

        recurring.append(
            RecurringVendor(
                merchant_key=mkey,
                cadence=cadence,
                periods_per_year=ppy,
                charge_count=len(deduped),
                cards=[card],
                first_date=deduped[0].date,
                last_date=deduped[-1].date,
                first_amount=first_amt,
                latest_amount=latest_amt,
                total_spend=q2(total_sp),
                annualized_spend=ann_sp,
                median_gap_days=round(med_gap, 1),
                price_change_pct=pct_chg,
            )
        )

        baseline = deduped[0].amount
        prev_amt = deduped[-2].amount
        # Require a sustained flat-tier step-up (last 2 cycles within 1% of each other)
        # so metered usage bills or 1-month spikes are handled by LARGE_OUTLIER instead.
        is_flat_new_tier = prev_amt > 0 and abs(latest_amt - prev_amt) / prev_amt <= Decimal("0.01")
        sustained_amt = min(prev_amt, latest_amt)
        if is_flat_new_tier and sustained_amt > baseline:
            diff = q2(sustained_amt - baseline)
            pct = ((diff / baseline) * Decimal("100")) if baseline > 0 else Decimal("0")
            if pct >= creep_pct and diff >= creep_min_dollars:
                step_date = next((x.date for x in deduped if x.amount >= sustained_amt), deduped[-2].date)
                ann_creep = q2(diff * ppy)
                findings.append(
                    Finding(
                        finding_id=next_id("CRP"),
                        severity="MEDIUM" if ann_creep < Decimal("250") else "HIGH",
                        kind="PRICE_CREEP",
                        merchant_key=mkey,
                        card=card,
                        direct_impact=diff,
                        annualized_impact=ann_creep,
                        first_date=step_date,
                        last_date=deduped[-1].date,
                        summary=f"{cadence.lower()} price rose {fmt_money(baseline)} -> {fmt_money(sustained_amt)} (+{q2(pct)}%, +{fmt_money(ann_creep)}/yr)",
                        evidence=f"First={deduped[0].date.isoformat()} ({fmt_money(baseline)}), sustained step-up since {step_date.isoformat()} ({fmt_money(sustained_amt)})",
                        line_nums=[deduped[0].line_num, deduped[-1].line_num],
                    )
                )

    # 3. SHADOW_DUPLICATE_CARD
    for mkey, card_entries in sorted(recurring_by_merchant.items()):
        if len(card_entries) < 2:
            continue
        overlap = False
        for i in range(len(card_entries)):
            for j in range(i + 1, len(card_entries)):
                c1_txs = card_entries[i][1]
                c2_txs = card_entries[j][1]
                for a in c1_txs:
                    for b in c2_txs:
                        if abs((a.date - b.date).days) <= 31:
                            overlap = True
                            break
                    if overlap:
                        break
        if overlap:
            cards_list = sorted(e[0] for e in card_entries)
            per_card_ann = sorted(
                (q2(e[1][-1].amount * e[3]), e[0], e[1][-1].amount, e[2])
                for e in card_entries
            )
            dup_ann = sum((x[0] for x in per_card_ann[:-1]), Decimal("0.00"))
            dup_direct = sum((x[2] for x in per_card_ann[:-1]), Decimal("0.00"))
            all_txs = [t for e in card_entries for t in e[1]]
            findings.append(
                Finding(
                    finding_id=next_id("SHD"),
                    severity="HIGH",
                    kind="SHADOW_DUPLICATE_CARD",
                    merchant_key=mkey,
                    card=", ".join(cards_list),
                    direct_impact=q2(dup_direct),
                    annualized_impact=q2(dup_ann),
                    first_date=min(t.date for t in all_txs),
                    last_date=max(t.date for t in all_txs),
                    summary=f"Billed on {len(cards_list)} separate cards ({", ".join(cards_list)}); est. dup {fmt_money(dup_ann)}/yr",
                    evidence="; ".join(f"{c}: {fmt_money(a)} ({cad.lower()})" for _, c, a, cad in per_card_ann),
                    line_nums=[t.line_num for t in all_txs[:6]],
                )
            )

    # 4. LARGE_OUTLIER
    by_merchant: Dict[str, List[Transaction]] = defaultdict(list)
    for t in non_fee_charges:
        by_merchant[t.merchant_key].append(t)

    for mkey, group in sorted(by_merchant.items()):
        if len(group) < 3:
            continue
        amts = sorted(x.amount for x in group)
        mid = len(amts) // 2
        median_amt = amts[mid] if len(amts) % 2 == 1 else q2((amts[mid - 1] + amts[mid]) / Decimal("2"))
        if median_amt < Decimal("10.00"):
            continue
        for t in group:
            if t.line_num in double_charge_lines:
                continue
            diff = q2(t.amount - median_amt)
            if t.amount >= q2(median_amt * outlier_multiplier) and diff >= outlier_min_dollars:
                mult = q2(t.amount / median_amt)
                findings.append(
                    Finding(
                        finding_id=next_id("OUT"),
                        severity="MEDIUM",
                        kind="LARGE_OUTLIER",
                        merchant_key=mkey,
                        card=t.card,
                        direct_impact=diff,
                        annualized_impact=diff,
                        first_date=t.date,
                        last_date=t.date,
                        summary=f"Single charge {fmt_money(t.amount)} is {mult}x merchant median {fmt_money(median_amt)} (+{fmt_money(diff)})",
                        evidence=f"Date: {t.date.isoformat()}, line {t.line_num}, raw={t.raw_merchant!r}",
                        line_nums=[t.line_num],
                    )
                )

    # 5. FEE_LEAK
    fees_by_mc: Dict[Tuple[str, str], List[Transaction]] = defaultdict(list)
    for t in fee_charges:
        fees_by_mc[(t.merchant_key, t.card)].append(t)

    for (mkey, card), group in sorted(fees_by_mc.items()):
        total_fee = q2(sum((x.amount for x in group), Decimal("0.00")))
        findings.append(
            Finding(
                finding_id=next_id("FEE"),
                severity="MEDIUM" if total_fee >= Decimal("50.00") else "LOW",
                kind="FEE_LEAK",
                merchant_key=mkey,
                card=card,
                direct_impact=total_fee,
                annualized_impact=total_fee,
                first_date=min(x.date for x in group),
                last_date=max(x.date for x in group),
                summary=f"{len(group)} avoidable fee charge(s) totaling {fmt_money(total_fee)}",
                evidence="; ".join(f"{x.date.isoformat()} {fmt_money(x.amount)} ({x.raw_merchant})" for x in group[:4]),
                line_nums=[x.line_num for x in group],
            )
        )

    sev_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda f: (sev_rank.get(f.severity, 9), -f.annualized_impact, -f.direct_impact, f.merchant_key))
    recurring.sort(key=lambda r: (-r.annualized_spend, r.merchant_key))

    totals = {
        "gross_spend": q2(sum((t.amount for t in txns if t.amount > 0), Decimal("0.00"))),
        "total_refunds": q2(sum((abs(t.amount) for t in txns if t.amount < 0), Decimal("0.00"))),
        "net_spend": q2(sum((t.amount for t in txns), Decimal("0.00"))),
        "annualized_recurring_spend": q2(sum((r.annualized_spend for r in recurring), Decimal("0.00"))),
        "direct_recoverable_impact": q2(sum((f.direct_impact for f in findings), Decimal("0.00"))),
        "annualized_leak_impact": q2(sum((f.annualized_impact for f in findings), Decimal("0.00"))),
    }
    return findings, recurring, totals


def write_outputs(
    out_dir: str,
    input_path: str,
    findings: List[Finding],
    recurring: List[RecurringVendor],
    quarantine: List[QuarantineRow],
    stats: Dict[str, int],
    totals: Dict[str, Decimal],
    refund_offsets: int,
    effective_sign_mode: str,
    elapsed_ms: float,
) -> None:
    os.makedirs(out_dir, exist_ok=True)

    with open(os.path.join(out_dir, "findings.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "finding_id", "severity", "kind", "merchant_key", "card",
            "direct_impact_usd", "annualized_impact_usd", "first_date", "last_date",
            "summary", "evidence", "csv_lines",
        ])
        for item in findings:
            w.writerow([
                item.finding_id, item.severity, item.kind, item.merchant_key, item.card,
                f"{item.direct_impact:.2f}", f"{item.annualized_impact:.2f}",
                item.first_date.isoformat(), item.last_date.isoformat(),
                item.summary, item.evidence, ",".join(str(n) for n in item.line_nums),
            ])

    with open(os.path.join(out_dir, "recurring_ledger.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "merchant_key", "card", "cadence", "charge_count", "first_date", "last_date",
            "first_amount_usd", "latest_amount_usd", "price_change_pct",
            "total_spend_usd", "annualized_spend_usd", "median_gap_days",
        ])
        for r in recurring:
            w.writerow([
                r.merchant_key, ",".join(r.cards), r.cadence, r.charge_count,
                r.first_date.isoformat(), r.last_date.isoformat(),
                f"{r.first_amount:.2f}", f"{r.latest_amount:.2f}", f"{r.price_change_pct:.2f}",
                f"{r.total_spend:.2f}", f"{r.annualized_spend:.2f}", f"{r.median_gap_days:.1f}",
            ])

    with open(os.path.join(out_dir, "quarantine.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["csv_line", "reason", "detail", "raw_row"])
        for q in quarantine:
            w.writerow([q.line_num, q.reason, q.detail, q.raw])

    draft_lines = [
        "# Dispute, Billing Inquiry & Shadow-Card Consolidation Drafts",
        "",
        "> **[DRAFT - REVIEW BEFORE SENDING]** Generated locally by spend_leak_radar.py.",
        "> Nothing has been emailed or submitted. Verify account/invoice details before sending.",
        "",
    ]
    dbls = [x for x in findings if x.kind == "DOUBLE_CHARGE"]
    creeps = [x for x in findings if x.kind == "PRICE_CREEP"]
    shadows = [x for x in findings if x.kind == "SHADOW_DUPLICATE_CARD"]

    if dbls:
        draft_lines.append("## 1. Duplicate Charge Refund / Dispute Requests")
        draft_lines.append("")
        for d in dbls:
            draft_lines.extend([
                f"### [{d.finding_id}] {d.merchant_key} -- Recoverable {fmt_money(d.direct_impact)}",
                f"**Subject:** Duplicate charge refund request -- {d.merchant_key} ({d.first_date.isoformat()})",
                "",
                "Hi Billing Team,",
                "",
                f"While reconciling our business statement for card {d.card}, we spotted a duplicate charge:",
                f"- **Merchant:** {d.merchant_key}",
                f"- **Details:** {d.summary}",
                f"- **Statement Evidence:** {d.evidence}",
                f"- **Requested Refund:** {fmt_money(d.direct_impact)}",
                "",
                "Could you please confirm and issue a credit for the duplicate charge within 5 business days?",
                "",
                "Thank you,",
                "[Your Name / Company]",
                "",
                "---",
                "",
            ])

    if creeps:
        draft_lines.append("## 2. Subscription Price Increase Inquiries")
        draft_lines.append("")
        for c in creeps:
            draft_lines.extend([
                f"### [{c.finding_id}] {c.merchant_key} -- +{fmt_money(c.annualized_impact)}/yr",
                f"**Subject:** Billing rate increase inquiry -- {c.merchant_key}",
                "",
                "Hi Billing Team,",
                "",
                f"We noticed our recurring charge on card {c.card} increased without an approved plan change:",
                f"- **Change:** {c.summary}",
                f"- **Evidence:** {c.evidence}",
                "",
                "Please send the invoice breakdown for this increase and let us know what options exist to move back to our prior rate or an annual discount.",
                "",
                "Thank you,",
                "[Your Name / Company]",
                "",
                "---",
                "",
            ])

    if shadows:
        draft_lines.append("## 3. Shadow / Multi-Card Consolidation Checklist")
        draft_lines.append("")
        for s in shadows:
            draft_lines.append(f"- [ ] **[{s.finding_id}] {s.merchant_key}** -- {s.summary} ({s.evidence})")
        draft_lines.append("")

    if not (dbls or creeps or shadows):
        draft_lines.append("No duplicate charges, price creep, or multi-card SaaS overlaps found.")
        draft_lines.append("")

    with open(os.path.join(out_dir, "dispute_and_cancel_drafts.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(draft_lines))

    by_kind: Dict[str, int] = defaultdict(int)
    for item in findings:
        by_kind[item.kind] += 1

    report = {
        "tool": "spend_leak_radar.py",
        "version": VERSION,
        "input_file": os.path.basename(input_path),
        "effective_sign_mode": effective_sign_mode,
        "elapsed_ms": round(elapsed_ms, 2),
        "stats": stats,
        "refund_offsets_matched": refund_offsets,
        "totals_usd": {k: f"{v:.2f}" for k, v in totals.items()},
        "finding_counts": dict(sorted(by_kind.items())),
        "total_findings": len(findings),
        "recurring_vendors_count": len(recurring),
        "quarantined_rows_count": len(quarantine),
    }
    with open(os.path.join(out_dir, "spend_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)


def print_terminal_summary(
    input_path: str,
    out_dir: str,
    findings: List[Finding],
    recurring: List[RecurringVendor],
    quarantine: List[QuarantineRow],
    stats: Dict[str, int],
    totals: Dict[str, Decimal],
    refund_offsets: int,
    effective_sign_mode: str,
    elapsed_ms: float,
    use_color: bool = True,
) -> None:
    def col(code: str, txt: str) -> str:
        return f"\033[{code}m{txt}\033[0m" if use_color else txt

    print(col("1;36", f"=== SPEND LEAK RADAR v{VERSION} (Local $0 Audit) ==="))
    print(f"Input: {os.path.basename(input_path)} | Sign mode: {effective_sign_mode} | Runtime: {elapsed_ms:.1f} ms")
    print(
        f"Rows: {stats['total_rows']} total | {stats['valid_charges']} charges | "
        f"{stats['valid_refunds']} refunds ({refund_offsets} offset) | "
        f"{stats['excluded_payments']} card-payments | {stats['skipped_non_posted']} pending/void | "
        f"{stats['quarantined']} quarantined"
    )
    print(
        f"Spend: Gross {fmt_money(totals['gross_spend'])} | Refunds {fmt_money(totals['total_refunds'])} | "
        f"Net {fmt_money(totals['net_spend'])} | Recurring run-rate {fmt_money(totals['annualized_recurring_spend'])}/yr"
    )
    print(
        col("1;33", f"Flagged leaks: {len(findings)} findings | Direct impact: {fmt_money(totals['direct_recoverable_impact'])} | Annualized leak: {fmt_money(totals['annualized_leak_impact'])}/yr")
    )
    print("")
    if findings:
        print(col("1", f"{'ID':<8} {'SEV':<6} {'TYPE':<21} {'MERCHANT':<22} {'DIRECT':>10} {'ANNUAL':>11}  DETAIL"))
        print("-" * 124)
        for item in findings[:12]:
            sev_color = "1;31" if item.severity == "HIGH" else ("1;33" if item.severity == "MEDIUM" else "0;37")
            m_short = item.merchant_key[:21]
            s_short = item.summary[:52]
            print(
                f"{item.finding_id:<8} {col(sev_color, f'{item.severity:<6}')} {item.kind:<21} "
                f"{m_short:<22} {fmt_money(item.direct_impact):>10} {fmt_money(item.annualized_impact):>11}  {s_short}"
            )
        if len(findings) > 12:
            print(f"... and {len(findings) - 12} more findings in {os.path.join(out_dir, 'findings.csv')}")
    else:
        print(col("1;32", "No spend leaks flagged."))

    print("")
    print(f"Outputs written to {out_dir}/: findings.csv, recurring_ledger.csv, dispute_and_cancel_drafts.md, quarantine.csv, spend_report.json")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit a business bank or corporate card CSV for double charges, silent price creep, multi-card SaaS duplicates, outliers, and fee leaks."
    )
    parser.add_argument("csv_path", help="Path to bank or credit card CSV export")
    parser.add_argument("--out-dir", default="spend_out", help="Output directory (default: spend_out)")
    parser.add_argument(
        "--sign-mode",
        choices=("auto", "negative-debits", "positive-debits"),
        default="auto",
        help="How single-column amounts represent charges (default: auto)",
    )
    parser.add_argument("--double-window-days", type=int, default=2, help="Window in days for duplicate charge detection (default: 2)")
    parser.add_argument("--refund-window-days", type=int, default=14, help="Window in days to match refunds against prior charges (default: 14)")
    parser.add_argument("--creep-pct", type=Decimal, default=Decimal("5.0"), help="Minimum %% increase to flag PRICE_CREEP (default: 5.0)")
    parser.add_argument("--creep-min-dollars", type=Decimal, default=Decimal("2.00"), help="Minimum $ increase to flag PRICE_CREEP (default: 2.00)")
    parser.add_argument("--outlier-multiplier", type=Decimal, default=Decimal("3.0"), help="Multiple of merchant median for LARGE_OUTLIER (default: 3.0)")
    parser.add_argument("--outlier-min-dollars", type=Decimal, default=Decimal("50.00"), help="Minimum $ jump for LARGE_OUTLIER (default: 50.00)")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color output")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    txns, quarantine, stats, effective_mode = load_and_normalize(args.csv_path, sign_mode=args.sign_mode)
    refund_offsets = offset_refunded_charges(txns, refund_window_days=args.refund_window_days)
    findings, recurring, totals = analyze_transactions(
        txns,
        double_window_days=args.double_window_days,
        creep_pct=args.creep_pct,
        creep_min_dollars=args.creep_min_dollars,
        outlier_multiplier=args.outlier_multiplier,
        outlier_min_dollars=args.outlier_min_dollars,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    write_outputs(
        out_dir=args.out_dir,
        input_path=args.csv_path,
        findings=findings,
        recurring=recurring,
        quarantine=quarantine,
        stats=stats,
        totals=totals,
        refund_offsets=refund_offsets,
        effective_sign_mode=effective_mode,
        elapsed_ms=elapsed_ms,
    )
    print_terminal_summary(
        input_path=args.csv_path,
        out_dir=args.out_dir,
        findings=findings,
        recurring=recurring,
        quarantine=quarantine,
        stats=stats,
        totals=totals,
        refund_offsets=refund_offsets,
        effective_sign_mode=effective_mode,
        elapsed_ms=elapsed_ms,
        use_color=not args.no_color,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
