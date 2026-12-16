"""
Indian Numbering System (Lakhs & Crores) Formatting Utility.
Formats numbers according to the Indian grouping convention:
- Last 3 digits grouped (hundreds)
- Followed by groups of 2 digits (thousands, lakhs, crores)
Example:
  2000000.00   -> 20,00,000.00  (Twenty Lakhs)
  2040150.00   -> 20,40,150.00
  -2040150.00  -> -20,40,150.00 (or -₹20,40,150.00 with symbol=True)
  10000000.00  -> 1,00,00,000.00 (One Crore)
"""

from decimal import Decimal, ROUND_HALF_UP

_TWO_PLACES = Decimal("0.01")


def _q2(val) -> Decimal:
    return Decimal(str(val or 0.0)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def calculate_gst_line(rate, qty, gst_rate=0.0, gst_type="CGST+SGST", gst_enabled=True, discount=0.0, tax_mode="inclusive"):
    """Calculate GST line breakdown for 'inclusive' (tax in rate) or 'exclusive' (add tax) mode."""
    r_dec = Decimal(str(rate or 0.0))
    q_dec = Decimal(str(qty or 0.0))
    d_dec = Decimal(str(discount or 0.0))
    g_dec = Decimal(str(gst_rate or 0.0)) if gst_enabled else Decimal("0")

    base_gross = _q2(max(Decimal("0.00"), (r_dec * q_dec) - d_dec))

    if gst_enabled and g_dec > 0:
        divisor = Decimal("1") + (g_dec / Decimal("100"))
        if tax_mode == "exclusive":
            taxable = base_gross
            tax = (taxable * (g_dec / Decimal("100"))).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            line_total = (taxable + tax).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            rate_excl = _q2(r_dec)
            rate_incl = (r_dec * divisor).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
        else:
            taxable = (base_gross / divisor).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            tax = (base_gross - taxable).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            line_total = base_gross
            rate_excl = (r_dec / divisor).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            rate_incl = _q2(r_dec)

        if gst_type == "IGST":
            igst = tax
            cgst = Decimal("0.00")
            sgst = Decimal("0.00")
        else:
            cgst = (tax / Decimal("2")).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            sgst = (tax - cgst).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            igst = Decimal("0.00")
    else:
        taxable = base_gross
        tax = Decimal("0.00")
        cgst = Decimal("0.00")
        sgst = Decimal("0.00")
        igst = Decimal("0.00")
        line_total = base_gross
        rate_excl = _q2(r_dec)
        rate_incl = _q2(r_dec)

    return {
        "gross_amount": float(line_total),
        "taxable_value": float(taxable),
        "tax_amount": float(tax),
        "cgst_amount": float(cgst),
        "sgst_amount": float(sgst),
        "igst_amount": float(igst),
        "rate_excl": float(rate_excl),
        "rate_incl": float(rate_incl),
        "total": float(line_total),
    }


def calculate_gst_inclusive_line(inclusive_rate, qty, gst_rate=0.0, gst_type="CGST+SGST", gst_enabled=True, discount=0.0):
    """Extract taxable value and GST components from a GST-inclusive unit rate."""
    return calculate_gst_line(
        inclusive_rate, qty, gst_rate=gst_rate, gst_type=gst_type,
        gst_enabled=gst_enabled, discount=discount, tax_mode="inclusive"
    )


def round_invoice_total(raw_total, apply_round_off=True):
    """Return (round_off, final_total) with half-up rupee rounding."""
    raw = _q2(max(Decimal("0.00"), Decimal(str(raw_total or 0.0))))
    if apply_round_off and raw > 0:
        rounded = raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        round_off = _q2(rounded - raw)
        final = _q2(max(Decimal("0.00"), raw + round_off))
        return float(round_off), float(final)
    return 0.0, float(raw)


def effective_inclusive_sales_rate(item) -> float:
    """Return inclusive unit rate for a saved SalesItem (supports legacy exclusive rows too)."""
    disc = float(getattr(item, 'discount', 0.0) or 0.0)
    qty = float(getattr(item, 'qty', 0.0) or 0.0)
    rate = float(getattr(item, 'rate', 0.0) or 0.0)
    tax_val = float(getattr(item, 'taxable_value', 0.0) or 0.0)
    tax_amt = float(getattr(item, 'tax_amount', 0.0) or 0.0)
    base_amt = (qty * rate) - disc
    if qty > 0 and tax_amt > 0.01 and abs(base_amt - tax_val) <= 0.02 and abs(base_amt - (tax_val + tax_amt)) > 0.02:
        return float(_q2(Decimal(str(tax_val + tax_amt + disc)) / Decimal(str(qty))))
    return rate


def effective_sale_tax_mode(sale) -> str:
    """Return 'inclusive' or 'exclusive' for a SalesMaster record."""
    mode = getattr(sale, 'tax_mode', None)
    if mode in ('inclusive', 'exclusive'):
        return mode
    for item in getattr(sale, 'items', []) or []:
        disc = float(getattr(item, 'discount', 0.0) or 0.0)
        qty = float(getattr(item, 'qty', 0.0) or 0.0)
        rate = float(getattr(item, 'rate', 0.0) or 0.0)
        tax_val = float(getattr(item, 'taxable_value', 0.0) or 0.0)
        tax_amt = float(getattr(item, 'tax_amount', 0.0) or 0.0)
        base_amt = (qty * rate) - disc
        if qty > 0 and tax_amt > 0.01 and abs(base_amt - tax_val) <= 0.02 and abs(base_amt - (tax_val + tax_amt)) > 0.02:
            return 'exclusive'
    return 'inclusive'


def format_inr(val, decimals=2, symbol=False):
    """
    Formats a number or numeric string into Indian numbering format (Lakhs and Crores).
    :param val: float, int, Decimal, or str representing an amount
    :param decimals: number of decimal digits (default 2)
    :param symbol: whether to include the currency symbol ('₹')
    :return: formatted string
    """
    if val is None or val == "" or val == "-":
        return "-" if not symbol else "₹0.00"
    
    if isinstance(val, str):
        clean_str = val.replace("₹", "").replace(",", "").replace("Rs.", "").replace("Rs", "").strip()
        try:
            fval = float(clean_str)
        except ValueError:
            return val
    else:
        try:
            fval = float(val)
        except (ValueError, TypeError):
            return str(val)

    if abs(fval) < 1e-9:
        is_negative = False
        fval = 0.0
    else:
        is_negative = fval < 0
        fval = abs(fval)

    if decimals > 0:
        s = f"{fval:.{decimals}f}"
        int_part, dec_part = s.split(".")
    else:
        int_part = f"{int(round(fval))}"
        dec_part = ""

    if len(int_part) <= 3:
        formatted_int = int_part
    else:
        last_three = int_part[-3:]
        rem = int_part[:-3]
        groups = []
        while len(rem) > 2:
            groups.append(rem[-2:])
            rem = rem[:-2]
        if rem:
            groups.append(rem)
        groups.reverse()
        formatted_int = ",".join(groups) + "," + last_three

    res = f"{formatted_int}.{dec_part}" if dec_part else formatted_int
    if symbol:
        return f"-₹{res}" if is_negative else f"₹{res}"
    else:
        return f"-{res}" if is_negative else res


INDIAN_STATE_CODES = {
    "01": "Jammu & Kashmir", "02": "Himachal Pradesh", "03": "Punjab",
    "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana",
    "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh",
    "13": "Nagaland", "14": "Manipur", "15": "Mizoram",
    "16": "Tripura", "17": "Meghalaya", "18": "Assam",
    "19": "West Bengal", "20": "Jharkhand", "21": "Odisha",
    "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
    "25": "Daman & Diu", "26": "Dadra & Nagar Haveli and Daman & Diu",
    "27": "Maharashtra", "28": "Andhra Pradesh (Old)", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman & Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other Territory", "99": "Centre Jurisdiction",
}


def validate_gstin(gstin: str, allow_empty: bool = True):
    """Validate 15-char Indian GSTIN regex and Mod-36 checksum. Returns (is_valid, error_msg)."""
    import re
    s = (gstin or "").strip().upper()
    if not s:
        return (True, "") if allow_empty else (False, "GSTIN is required.")
    pattern = r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$"
    if not re.match(pattern, s):
        return False, "Invalid GSTIN format (expected 15-char format e.g. 33ABCDE1234F1Z5)."
    if s[:2] not in INDIAN_STATE_CODES:
        return False, f"Invalid GSTIN state code '{s[:2]}'."
    charset = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for idx, ch in enumerate(s[:14]):
        val = charset.index(ch)
        factor = 2 if idx % 2 else 1
        prod = val * factor
        total += (prod // 36) + (prod % 36)
    expected = charset[(36 - (total % 36)) % 36]
    if s[14] != expected:
        return False, f"Invalid GSTIN checksum character '{s[14]}' (expected '{expected}')."
    return True, ""


def get_state_from_gstin(gstin):
    """Return (state_name, state_code) from the first two digits of a GSTIN."""
    if not gstin:
        return ("", "")
    code = str(gstin).strip()[:2]
    if code in INDIAN_STATE_CODES:
        return (INDIAN_STATE_CODES[code], code)
    return ("", "")


def _int_to_indian_words(n):
    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def two_digits(num):
        if num == 0:
            return ""
        if num < 20:
            return ones[num]
        return (tens[num // 10] + (" " + ones[num % 10] if num % 10 else "")).strip()

    def three_digits(num):
        if num == 0:
            return ""
        parts = []
        if num >= 100:
            parts.append(f"{ones[num // 100]} Hundred")
            num %= 100
        if num > 0:
            parts.append(two_digits(num))
        return " ".join(parts)

    if n == 0:
        return "Zero"

    parts = []
    crore = n // 10000000
    n %= 10000000
    lakh = n // 100000
    n %= 100000
    thousand = n // 1000
    n %= 1000
    if crore:
        parts.append(f"{_int_to_indian_words(crore)} Crore")
    if lakh:
        parts.append(f"{two_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{two_digits(thousand)} Thousand")
    if n:
        parts.append(three_digits(n))
    return " ".join(parts).strip()


def amount_to_words_inr(amount):
    """Convert a rupee amount to Tally-style words, e.g. 'INR Six Thousand Four Hundred Five Only'."""
    val = abs(float(amount or 0.0))
    total_paise = int(round(val * 100))
    rupees = total_paise // 100
    paise = total_paise % 100
    rupee_words = _int_to_indian_words(rupees)
    if paise > 0:
        paise_words = _int_to_indian_words(paise)
        return f"INR {rupee_words} and {paise_words} paise Only"
    return f"INR {rupee_words} Only"

