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
    "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman & Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}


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

