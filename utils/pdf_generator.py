import os
from xml.sax.saxutils import escape as xml_escape
from utils.formatters import format_inr, amount_to_words_inr
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus.flowables import HRFlowable
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily

# Global font configuration supporting Tamil / Indic Unicode characters
FONT_REGULAR = "Helvetica"
FONT_BOLD = "Helvetica-Bold"

def _esc(val) -> str:
    """Escape dynamic text for ReportLab Paragraph XML markup."""
    return xml_escape(str(val if val is not None else ""))


def _init_pdf_fonts():
    global FONT_REGULAR, FONT_BOLD
    font_candidates = [
        # Windows Indic / Tamil fonts
        ("Nirmala", r"C:\Windows\Fonts\Nirmala.ttf", "Nirmala-Bold", r"C:\Windows\Fonts\NirmalaB.ttf"),
        ("Latha", r"C:\Windows\Fonts\latha.ttf", "Latha-Bold", r"C:\Windows\Fonts\lathab.ttf"),
        ("SegoeUI", r"C:\Windows\Fonts\segoeui.ttf", "SegoeUI-Bold", r"C:\Windows\Fonts\segoeuib.ttf"),
        ("Arial", r"C:\Windows\Fonts\arial.ttf", "Arial-Bold", r"C:\Windows\Fonts\arialbd.ttf"),
        # Linux standard fonts
        ("NotoSansTamil", "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf", "NotoSansTamil-Bold", "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf"),
        ("DejaVuSans", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans-Bold", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for reg_name, reg_path, bold_name, bold_path in font_candidates:
        if os.path.exists(reg_path):
            try:
                pdfmetrics.registerFont(TTFont(reg_name, reg_path))
                if os.path.exists(bold_path):
                    pdfmetrics.registerFont(TTFont(bold_name, bold_path))
                    registerFontFamily(reg_name, normal=reg_name, bold=bold_name, italic=reg_name, boldItalic=bold_name)
                    FONT_BOLD = bold_name
                else:
                    registerFontFamily(reg_name, normal=reg_name, bold=reg_name, italic=reg_name, boldItalic=reg_name)
                    FONT_BOLD = reg_name
                FONT_REGULAR = reg_name
                break
            except Exception as e:
                print(f"Font registration notice ({reg_name}): {e}")

_init_pdf_fonts()


def _esc(val) -> str:
    """Escape dynamic text for ReportLab Paragraph XML markup."""
    return xml_escape(str(val if val is not None else ""))


def _esc(val):
    return xml_escape(str(val or ""))


def _build_sales_invoice_copy(invoice_data, copy_label):
    """Build one complete Tally-style Tax Invoice page flowable list."""
    p_normal = ParagraphStyle('TallyNormal', fontName=FONT_REGULAR, fontSize=7.8, leading=10, textColor=colors.black)
    p_bold = ParagraphStyle('TallyBold', fontName=FONT_BOLD, fontSize=7.8, leading=10, textColor=colors.black)
    p_small = ParagraphStyle('TallySmall', fontName=FONT_REGULAR, fontSize=7.0, leading=9, textColor=colors.black)
    p_small_bold = ParagraphStyle('TallySmallBold', fontName=FONT_BOLD, fontSize=7.2, leading=9.2, textColor=colors.black)
    p_center = ParagraphStyle('TallyCenter', fontName=FONT_REGULAR, fontSize=7.8, leading=10, textColor=colors.black, alignment=1)
    p_center_bold = ParagraphStyle('TallyCenterBold', fontName=FONT_BOLD, fontSize=7.8, leading=10, textColor=colors.black, alignment=1)
    p_right = ParagraphStyle('TallyRight', fontName=FONT_REGULAR, fontSize=7.8, leading=10, textColor=colors.black, alignment=2)
    p_right_bold = ParagraphStyle('TallyRightBold', fontName=FONT_BOLD, fontSize=7.8, leading=10, textColor=colors.black, alignment=2)
    p_title = ParagraphStyle('TallyTitle', fontName=FONT_BOLD, fontSize=11, leading=13, textColor=colors.black, alignment=1)
    p_tagline = ParagraphStyle('TallyTagline', fontName=FONT_REGULAR, fontSize=7.0, leading=9, textColor=colors.black, alignment=1)
    p_copy = ParagraphStyle('TallyCopy', fontName=FONT_REGULAR, fontSize=7.5, leading=10, textColor=colors.black, alignment=2)
    p_item_hdr = ParagraphStyle('TallyItemHdr', fontName=FONT_REGULAR, fontSize=7.6, leading=9.5, textColor=colors.black, alignment=1)
    p_footer_center = ParagraphStyle('TallyFooterCenter', fontName=FONT_REGULAR, fontSize=7.2, leading=9.5, textColor=colors.black, alignment=1)

    is_gst = bool(invoice_data.get('gst_enabled'))
    gst_type = invoice_data.get('gst_type', 'CGST+SGST') or 'CGST+SGST'
    tagline = (invoice_data.get('shop_tagline') or '').strip()

    elements = []

    # 1. Top Title Row (centered title + right copy label)
    title_html = f"<b>{'Tax Invoice' if is_gst else 'Invoice'}</b>"
    if tagline:
        title_cell = [Paragraph(title_html, p_title), Paragraph(_esc(tagline), p_tagline)]
    else:
        title_cell = Paragraph(title_html, p_title)
    top_tbl = Table([[Paragraph("", p_small), title_cell, Paragraph(f"<i>{_esc(copy_label)}</i>", p_copy)]], colWidths=[150, 247, 150])
    top_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(top_tbl)

    # 2. Seller + Buyer (Left 295pt) & Invoice Metadata (Right 252pt)
    shop_name = invoice_data.get('shop_name') or ''
    shop_addr = invoice_data.get('shop_address') or ''
    shop_contact = invoice_data.get('shop_contact') or ''
    shop_gst = invoice_data.get('shop_gst') or ''
    shop_state = invoice_data.get('shop_state') or ''
    shop_state_code = invoice_data.get('shop_state_code') or ''
    shop_email = invoice_data.get('shop_email') or ''

    seller_lines = [f"<b>{_esc(shop_name)}</b>"]
    if shop_addr:
        seller_lines.append(_esc(shop_addr))
    if shop_contact:
        seller_lines.append(f"Contact : {_esc(shop_contact)}")
    if shop_gst:
        seller_lines.append(f"GSTIN/UIN: {_esc(shop_gst)}")
    if shop_state or shop_state_code:
        code_part = f", Code : {_esc(shop_state_code)}" if shop_state_code else ""
        seller_lines.append(f"State Name : {_esc(shop_state)}{code_part}")
    if shop_email:
        seller_lines.append(f"E-Mail : {_esc(shop_email)}")
    seller_para = Paragraph("<br/>".join(seller_lines), p_normal)

    logo_path = invoice_data.get('shop_logo')
    if logo_path and os.path.exists(logo_path):
        try:
            logo_img = RLImage(logo_path, width=44, height=44)
            seller_block = Table([[logo_img, seller_para]], colWidths=[50, 237])
            seller_block.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                ('TOPPADDING', (0, 0), (-1, -1), 0),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ]))
        except Exception:
            seller_block = seller_para
    else:
        seller_block = seller_para

    cust_name = invoice_data.get('customer_name') or ''
    cust_addr = invoice_data.get('customer_address') or ''
    cust_mob = invoice_data.get('customer_mobile') or ''
    cust_gst = invoice_data.get('customer_gst') or ''
    cust_state = invoice_data.get('customer_state') or ''
    cust_code = invoice_data.get('customer_state_code') or ''
    pos = invoice_data.get('place_of_supply') or cust_state

    buyer_lines = [
        "Buyer (Bill to)",
        f"<b>{_esc(cust_name)}</b>",
    ]
    addr_mob = ", ".join([x for x in [cust_addr, cust_mob] if x and x != "N/A"])
    if addr_mob:
        buyer_lines.append(_esc(addr_mob))
    if cust_gst:
        buyer_lines.append(f"GSTIN/UIN : {_esc(cust_gst)}")
    if cust_state or cust_code:
        c_code_part = f", Code : {_esc(cust_code)}" if cust_code else ""
        buyer_lines.append(f"State Name : {_esc(cust_state)}{c_code_part}")
    if pos:
        buyer_lines.append(f"Place of Supply : {_esc(pos)}")
    buyer_para = Paragraph("<br/>".join(buyer_lines), p_normal)

    left_party_tbl = Table([[seller_block], [buyer_para]], colWidths=[295])
    left_party_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBELOW', (0, 0), (0, 0), 0.5, colors.black),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))

    def meta_cell(lbl, val, bold_val=False):
        v_html = f"<b>{_esc(val)}</b>" if (bold_val and val) else _esc(val)
        return Paragraph(f"<font size=7.0>{_esc(lbl)}</font><br/>{v_html or '&nbsp;'}", p_normal)

    pay_terms = invoice_data.get('payment_terms') or ''
    meta_rows = [
        [meta_cell("Invoice No.", invoice_data.get('invoice_number', ''), True),
         meta_cell("Dated", invoice_data.get('date', ''), True)],
        [meta_cell("Delivery Note", invoice_data.get('delivery_note', '')),
         meta_cell("Mode/Terms of Payment", pay_terms)],
        [meta_cell("Reference No. & Date.", invoice_data.get('reference_no', '')),
         meta_cell("Other References", invoice_data.get('other_references', ''))],
        [meta_cell("Buyer's Order No.", invoice_data.get('buyer_order_no', '')),
         meta_cell("Dated", invoice_data.get('buyer_order_date', ''))],
        [meta_cell("Dispatch Doc No.", invoice_data.get('dispatch_doc_no', ''), True),
         meta_cell("Delivery Note Date", invoice_data.get('delivery_note_date', ''))],
        [meta_cell("Dispatched through", invoice_data.get('dispatched_through', ''), True),
         meta_cell("Destination", invoice_data.get('destination', ''))],
        [meta_cell("Terms of Delivery", invoice_data.get('terms_of_delivery', '')), ""],
    ]
    meta_tbl = Table(meta_rows, colWidths=[126, 126])
    meta_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('SPAN', (0, 6), (1, 6)),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))

    header_box = Table([[left_party_tbl, meta_tbl]], colWidths=[295, 252])
    header_box.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.black),
        ('LINEBEFORE', (1, 0), (1, 0), 0.5, colors.black),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(header_box)

    # 3. Main Items Grid (9 cols summing to 547pt)
    col_w = [22, 196, 52, 34, 48, 56, 51, 26, 62]
    item_rows = [[
        Paragraph("Sl<br/>No.", p_item_hdr),
        Paragraph("Description of Goods", p_item_hdr),
        Paragraph("HSN/SAC", p_item_hdr),
        Paragraph("GST<br/>Rate", p_item_hdr),
        Paragraph("Quantity", p_item_hdr),
        Paragraph("Rate<br/><font size=6.5>(Incl. of Tax)</font>", p_item_hdr),
        Paragraph("Rate", p_item_hdr),
        Paragraph("per", p_item_hdr),
        Paragraph("Amount", p_item_hdr),
    ]]

    items = invoice_data.get('items', [])
    total_qty_by_unit = {}
    gst_rates_seen = set()

    for idx, item in enumerate(items, start=1):
        name_html = f"<b>{_esc(item.get('name', ''))}</b>"
        sn = (item.get('serial_no') or '').strip()
        if sn and sn != "-":
            name_html += f"<br/><i>&nbsp;&nbsp;{_esc(sn)}</i>"

        hsn = (item.get('hsn_code') or '').strip()
        g_rate = float(item.get('gst_rate', 0.0) or 0.0)
        if is_gst:
            gst_rates_seen.add(g_rate)

        qty_num = item.get('qty_num')
        unit_str = item.get('unit') or ''
        if qty_num is None:
            raw_qty = str(item.get('qty', '1'))
            parts = raw_qty.split(None, 1)
            try:
                qty_num = float(parts[0])
            except Exception:
                qty_num = 1.0
            if not unit_str and len(parts) > 1:
                unit_str = parts[1]
        unit_str = unit_str or "Nos"
        total_qty_by_unit[unit_str] = total_qty_by_unit.get(unit_str, 0.0) + float(qty_num)

        rate_excl = float(item.get('rate', 0.0) or 0.0)
        rate_incl = float(item.get('rate_incl_tax') if item.get('rate_incl_tax') is not None else (rate_excl * (1.0 + g_rate / 100.0) if is_gst else rate_excl))
        taxable_val = float(item.get('taxable_value') if item.get('taxable_value') is not None else max(0.0, (float(qty_num) * rate_excl) - float(item.get('discount', 0.0) or 0.0)))

        item_rows.append([
            Paragraph(str(idx), p_center),
            Paragraph(name_html, p_normal),
            Paragraph(_esc(hsn), p_center),
            Paragraph(f"{g_rate:g} %" if is_gst else "0 %", p_center),
            Paragraph(f"<b>{float(qty_num):g} {_esc(unit_str)}</b>", p_center_bold),
            Paragraph(format_inr(rate_incl), p_right),
            Paragraph(format_inr(rate_excl), p_right),
            Paragraph(_esc(unit_str), p_center),
            Paragraph(f"<b>{format_inr(taxable_val)}</b>", p_right_bold),
        ])

    # Taxable Subtotal row inside grid
    taxable_total = float(invoice_data.get('taxable_amount', 0.0) or 0.0)
    subtotal_row_idx = len(item_rows)
    item_rows.append(["", "", "", "", "", "", "", "", Paragraph(format_inr(taxable_total), p_right)])

    # Tax lines (CGST/SGST or IGST)
    if is_gst:
        uniform_rate = list(gst_rates_seen)[0] if len(gst_rates_seen) == 1 else None
        if gst_type == "IGST":
            igst_amt = float(invoice_data.get('total_igst', 0.0) or 0.0)
            rate_lbl = f" @ {uniform_rate:g}%" if uniform_rate is not None else ""
            rate_col = f"{uniform_rate:g}" if uniform_rate is not None else ""
            item_rows.append([
                "", Paragraph(f"<i><b>Output Igst{rate_lbl}</b></i>", p_right_bold),
                "", "", "", "", Paragraph(rate_col, p_right), Paragraph("%", p_center),
                Paragraph(f"<b>{format_inr(igst_amt)}</b>", p_right_bold)
            ])
        else:
            cgst_amt = float(invoice_data.get('total_cgst', 0.0) or 0.0)
            sgst_amt = float(invoice_data.get('total_sgst', 0.0) or 0.0)
            half_rate = (uniform_rate / 2.0) if uniform_rate is not None else None
            rate_lbl = f" @ {half_rate:g}%" if half_rate is not None else ""
            rate_col = f"{half_rate:g}" if half_rate is not None else ""
            item_rows.append([
                "", Paragraph(f"<i><b>Output Cgst{rate_lbl}</b></i>", p_right_bold),
                "", "", "", "", Paragraph(rate_col, p_right), Paragraph("%", p_center),
                Paragraph(f"<b>{format_inr(cgst_amt)}</b>", p_right_bold)
            ])
            item_rows.append([
                "", Paragraph(f"<i><b>Output Sgst{rate_lbl}</b></i>", p_right_bold),
                "", "", "", "", Paragraph(rate_col, p_right), Paragraph("%", p_center),
                Paragraph(f"<b>{format_inr(sgst_amt)}</b>", p_right_bold)
            ])

    # Round Off line if non-zero
    round_off = float(invoice_data.get('round_off', 0.0) or 0.0)
    if abs(round_off) > 0.001:
        ro_disp = f"{round_off:.2f}" if round_off >= 0 else f"(-) {abs(round_off):.2f}"
        item_rows.append([
            "", Paragraph("<i><b>Round Off</b></i>", p_right_bold),
            "", "", "", "", "", "", Paragraph(f"<b>{ro_disp}</b>", p_right_bold)
        ])

    # Warranty note inside Description
    warranty_note = (invoice_data.get('invoice_warranty_note') or '').strip()
    if warranty_note:
        item_rows.append(["", Paragraph(f"<i>{_esc(warranty_note)}</i>", p_small), "", "", "", "", "", "", ""])

    # Dynamic spacer row to fill Tally body cleanly without overflowing 1 page
    spacer_h = max(14, 155 - (len(items) * 24))
    spacer_row_idx = len(item_rows)
    item_rows.append(["", "", "", "", "", "", "", "", ""])

    # Total row
    if len(total_qty_by_unit) == 1:
        u_only, q_sum = next(iter(total_qty_by_unit.items()))
        total_qty_disp = f"{q_sum:g} {_esc(u_only)}"
    else:
        total_qty_disp = f"{sum(total_qty_by_unit.values()):g}"
    total_row_idx = len(item_rows)
    item_rows.append([
        "", Paragraph("Total", p_right), "", "",
        Paragraph(f"<b>{total_qty_disp}</b>", p_center_bold),
        "", "", "",
        Paragraph(f"<b>₹ {format_inr(invoice_data.get('total_amount', 0.0))}</b>", p_right_bold),
    ])

    row_heights = [None] * len(item_rows)
    row_heights[spacer_row_idx] = spacer_h

    items_tbl = Table(item_rows, colWidths=col_w, rowHeights=row_heights)
    items_style = [
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('VALIGN', (0, total_row_idx), (-1, total_row_idx), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.black),
        ('LINEBEFORE', (1, 0), (-1, -1), 0.5, colors.black),
        ('LINEBELOW', (0, 0), (-1, 0), 0.5, colors.black),
        ('LINEABOVE', (8, subtotal_row_idx), (8, subtotal_row_idx), 0.5, colors.black),
        ('LINEABOVE', (0, total_row_idx), (-1, total_row_idx), 0.5, colors.black),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]
    items_tbl.setStyle(TableStyle(items_style))
    elements.append(items_tbl)

    # 4. Amount Chargeable (in words)
    amt_words = amount_to_words_inr(invoice_data.get('total_amount', 0.0))
    words_tbl = Table([
        [Paragraph(f"<font size=7.2>Amount Chargeable (in words)</font><br/><b>{_esc(amt_words)}</b>", p_normal),
         Paragraph("<i>E. &amp; O.E</i>", p_copy)]
    ], colWidths=[467, 80])
    words_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LINEBEFORE', (0, 0), (0, -1), 0.7, colors.black),
        ('LINEAFTER', (-1, 0), (-1, -1), 0.7, colors.black),
        ('LINEBELOW', (0, -1), (-1, -1), 0.5, colors.black),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    elements.append(words_tbl)

    # 5. HSN/SAC Summary Table (when GST enabled)
    if is_gst:
        hsn_groups = {}
        for item in items:
            hsn_key = (item.get('hsn_code') or '-').strip() or '-'
            g_rate = float(item.get('gst_rate', 0.0) or 0.0)
            t_val = float(item.get('taxable_value') if item.get('taxable_value') is not None else 0.0)
            t_amt = float(item['tax_amount']) if item.get('tax_amount') is not None else round(t_val * (g_rate / 100.0), 2)
            grp = hsn_groups.setdefault((hsn_key, g_rate), {"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": 0.0})
            grp["taxable"] += t_val
            grp["total"] += t_amt
            if gst_type == "IGST":
                grp["igst"] += float(item['igst_amount']) if item.get('igst_amount') is not None else t_amt
            else:
                if item.get('cgst_amount') is not None and item.get('sgst_amount') is not None:
                    grp["cgst"] += float(item['cgst_amount'])
                    grp["sgst"] += float(item['sgst_amount'])
                else:
                    half = round(t_amt / 2.0, 2)
                    grp["cgst"] += half
                    grp["sgst"] += round(t_amt - half, 2)

        if gst_type == "IGST":
            hsn_cols = [155, 110, 56, 106, 120]
            hsn_rows = [
                [Paragraph("HSN/SAC", p_center), Paragraph("Taxable<br/>Value", p_center),
                 Paragraph("Integrated Tax", p_center), "", Paragraph("Total<br/>Tax Amount", p_center)],
                ["", "", Paragraph("Rate", p_center), Paragraph("Amount", p_center), ""],
            ]
            tot_taxable = tot_igst = tot_tax = 0.0
            for (hsn_k, g_r), grp in hsn_groups.items():
                tot_taxable += grp["taxable"]
                tot_igst += grp["igst"]
                tot_tax += grp["total"]
                hsn_rows.append([
                    Paragraph(_esc(hsn_k), p_normal),
                    Paragraph(format_inr(grp["taxable"]), p_right),
                    Paragraph(f"{g_r:g}%", p_right),
                    Paragraph(format_inr(grp["igst"]), p_right),
                    Paragraph(format_inr(grp["total"]), p_right),
                ])
            hsn_rows.append([
                Paragraph("<b>Total</b>", p_right_bold),
                Paragraph(f"<b>{format_inr(tot_taxable)}</b>", p_right_bold),
                "",
                Paragraph(f"<b>{format_inr(tot_igst)}</b>", p_right_bold),
                Paragraph(f"<b>{format_inr(tot_tax)}</b>", p_right_bold),
            ])
            hsn_tbl = Table(hsn_rows, colWidths=hsn_cols)
            hsn_tbl.setStyle(TableStyle([
                ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)),
                ('SPAN', (2, 0), (3, 0)), ('SPAN', (4, 0), (4, 1)),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('BOX', (0, 0), (-1, -1), 0.7, colors.black),
                ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.black),
                ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
                ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ]))
        else:
            hsn_cols = [145, 72, 42, 74, 42, 74, 98]
            hsn_rows = [
                [Paragraph("HSN/SAC", p_center), Paragraph("Taxable<br/>Value", p_center),
                 Paragraph("Central Tax", p_center), "", Paragraph("State Tax", p_center), "",
                 Paragraph("Total<br/>Tax Amount", p_center)],
                ["", "", Paragraph("Rate", p_center), Paragraph("Amount", p_center),
                 Paragraph("Rate", p_center), Paragraph("Amount", p_center), ""],
            ]
            tot_taxable = tot_cgst = tot_sgst = tot_tax = 0.0
            for (hsn_k, g_r), grp in hsn_groups.items():
                tot_taxable += grp["taxable"]
                tot_cgst += grp["cgst"]
                tot_sgst += grp["sgst"]
                tot_tax += grp["total"]
                half_r = g_r / 2.0
                hsn_rows.append([
                    Paragraph(_esc(hsn_k), p_normal),
                    Paragraph(format_inr(grp["taxable"]), p_right),
                    Paragraph(f"{half_r:g}%", p_right),
                    Paragraph(format_inr(grp["cgst"]), p_right),
                    Paragraph(f"{half_r:g}%", p_right),
                    Paragraph(format_inr(grp["sgst"]), p_right),
                    Paragraph(format_inr(grp["total"]), p_right),
                ])
            hsn_rows.append([
                Paragraph("<b>Total</b>", p_right_bold),
                Paragraph(f"<b>{format_inr(tot_taxable)}</b>", p_right_bold),
                "",
                Paragraph(f"<b>{format_inr(tot_cgst)}</b>", p_right_bold),
                "",
                Paragraph(f"<b>{format_inr(tot_sgst)}</b>", p_right_bold),
                Paragraph(f"<b>{format_inr(tot_tax)}</b>", p_right_bold),
            ])
            hsn_tbl = Table(hsn_rows, colWidths=hsn_cols)
            hsn_tbl.setStyle(TableStyle([
                ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (1, 1)),
                ('SPAN', (2, 0), (3, 0)), ('SPAN', (4, 0), (5, 0)), ('SPAN', (6, 0), (6, 1)),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('BOX', (0, 0), (-1, -1), 0.7, colors.black),
                ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.black),
                ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
                ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ]))
        elements.append(hsn_tbl)

    # 6. Footer Box: Tax in Words + Declaration + Bank Details + Signatures
    tax_words = amount_to_words_inr(invoice_data.get('total_gst', 0.0))
    decl_text = (invoice_data.get('shop_declaration') or '').strip() or (
        "We declare that this invoice shows the actual price of the goods described "
        "and that all particulars are true and correct. All items warranty by direct company service center."
    )
    b_holder = invoice_data.get('bank_holder') or '-'
    b_name = invoice_data.get('bank_name') or '-'
    b_acc = invoice_data.get('bank_account') or '-'
    b_ifsc = invoice_data.get('bank_ifsc') or '-'

    bank_html = (
        "Company's Bank Details<br/>"
        f"A/c Holder's Name : <b>{_esc(b_holder)}</b><br/>"
        f"Bank Name : <b>{_esc(b_name)}</b><br/>"
        f"A/c No. : <b>{_esc(b_acc)}</b><br/>"
        f"Branch &amp; IFS Code : <b>{_esc(b_ifsc)}</b>"
    )
    decl_html = f"<u>Declaration</u><br/><font size=6.8>{_esc(decl_text)}</font>"
    sig_right_html = f"<b>for M/s. {_esc(shop_name)}</b><br/><br/><br/>Authorised Signatory"

    footer_rows = []
    if is_gst:
        footer_rows.append([
            Paragraph(f"<font size=7.2>Tax Amount (in words) :</font> <b>{_esc(tax_words)}</b>", p_normal),
            ""
        ])
    footer_rows.append([Paragraph(decl_html, p_small), Paragraph(bank_html, p_small)])
    footer_rows.append([
        Paragraph("Customer's Seal and Signature", p_small),
        Paragraph(sig_right_html, ParagraphStyle('SigRight', parent=p_small, alignment=2))
    ])

    footer_tbl = Table(footer_rows, colWidths=[270, 277])
    sig_row_idx = len(footer_rows) - 1
    decl_row_idx = sig_row_idx - 1
    footer_style = [
        ('BOX', (0, 0), (-1, -1), 0.7, colors.black),
        ('LINEABOVE', (1, sig_row_idx), (1, sig_row_idx), 0.5, colors.black),
        ('LINEBEFORE', (1, sig_row_idx), (1, sig_row_idx), 0.5, colors.black),
        ('VALIGN', (0, decl_row_idx), (0, decl_row_idx), 'BOTTOM'),
        ('VALIGN', (1, decl_row_idx), (1, decl_row_idx), 'TOP'),
        ('VALIGN', (0, sig_row_idx), (-1, sig_row_idx), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]
    if is_gst:
        footer_style.append(('SPAN', (0, 0), (1, 0)))
    footer_tbl.setStyle(TableStyle(footer_style))
    elements.append(footer_tbl)
    elements.append(Spacer(1, 4))

    # 7. Jurisdiction & Computer Generated Footer
    juris = (invoice_data.get('shop_jurisdiction') or '').strip()
    if juris:
        elements.append(Paragraph(f"SUBJECT TO {_esc(juris.upper())} JURISDICTION", p_footer_center))
    elements.append(Paragraph("This is a Computer Generated Invoice", p_footer_center))
    return elements


def generate_sales_pdf(invoice_data, file_path):
    """
    Generates Tally-style Tax Invoice PDF:
      - pdf_copies == 'original': Page 1 only (ORIGINAL FOR RECIPIENT)
      - pdf_copies == 'both' (default): 2 pages (ORIGINAL FOR RECIPIENT + DUPLICATE FOR TRANSPORTER)
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=A4,
        leftMargin=24,
        rightMargin=24,
        topMargin=18,
        bottomMargin=18
    )

    story = []
    story.extend(_build_sales_invoice_copy(invoice_data, "(ORIGINAL FOR RECIPIENT)"))
    if invoice_data.get("pdf_copies", "both") != "original":
        story.append(PageBreak())
        story.extend(_build_sales_invoice_copy(invoice_data, "(DUPLICATE FOR TRANSPORTER)"))
    doc.build(story)


def generate_purchase_pdf(purchase_data, file_path):
    """
    Generates a professional PDF purchase bill.
    purchase_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - invoice_number, date
      - supplier_name, supplier_mobile, supplier_address
      - items: list of dicts {"name", "qty", "rate", "total"}
      - total_amount, paid_amount, balance
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    # Custom Styles
    style_shop_name = ParagraphStyle(
        'ShopNamePurchase',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_header_label = ParagraphStyle(
        'HeaderLabelPurchase',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#64748b')
    )
    
    style_header_val = ParagraphStyle(
        'HeaderValPurchase',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=13,
        textColor=colors.HexColor('#1e293b')
    )

    style_title = ParagraphStyle(
        'InvoiceTitlePurchase',
        fontName=FONT_BOLD,
        fontSize=24,
        leading=28,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextPurchase',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextPurchase',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Invoice Title & Info Right)
    left_info = [
        Paragraph(purchase_data['shop_name'], style_shop_name),
        Paragraph(purchase_data['shop_address'], style_sub),
        Paragraph(f"Contact: {purchase_data['shop_contact']}", style_sub),
        Paragraph(f"GSTIN: {purchase_data['shop_gst']}", style_sub)
    ]
    
    right_info = [
        Paragraph("PURCHASE BILL", style_title),
        Spacer(1, 10),
        Paragraph(f"Invoice No: <b>{purchase_data['invoice_number']}</b>", style_bold),
        Paragraph(f"Date: {purchase_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Supplier details (Bill From)
    bill_from_data = [
        [
            Paragraph("<b>BILL FROM (SUPPLIER):</b>", style_bold), 
            Paragraph("", style_sub)
        ],
        [
            Paragraph(purchase_data['supplier_name'], style_bold),
            Paragraph(f"Mobile: {purchase_data['supplier_mobile']}", style_sub)
        ],
        [
            Paragraph(purchase_data['supplier_address'] or "N/A", style_sub),
            Paragraph(f"GSTIN: {purchase_data.get('supplier_gst') or '-'}", style_sub)
        ]
    ]
    bill_from_table = Table(bill_from_data, colWidths=[270, 270])
    bill_from_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor('#cbd5e1')),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    
    story.append(bill_from_table)
    story.append(Spacer(1, 20))

    # 3. Items Table
    item_header_style = ParagraphStyle(
        'ItemHeaderPurchase',
        fontName=FONT_BOLD,
        fontSize=10,
        textColor=colors.white
    )
    
    is_gst = bool(purchase_data.get('gst_enabled'))
    if is_gst:
        # Table Widths: Item Description (200), Qty (40), Rate (75), GST % (55), Tax (80), Total (90) = 540
        table_data = [
            [
                Paragraph("Item Description", item_header_style),
                Paragraph("Qty", item_header_style),
                Paragraph("Rate (Rs.)", item_header_style),
                Paragraph("GST %", item_header_style),
                Paragraph("Tax (Rs.)", item_header_style),
                Paragraph("Total (Rs.)", item_header_style)
            ]
        ]
        for item in purchase_data['items']:
            g_rate = float(item.get('gst_rate', 0.0) or 0.0)
            t_amt = float(item.get('tax_amount', 0.0) or 0.0)
            table_data.append([
                Paragraph(item['name'], style_sub),
                Paragraph(str(item['qty']), style_sub),
                Paragraph(f"{format_inr(item['rate'])}", style_sub),
                Paragraph(f"{g_rate:.0f}%", style_sub),
                Paragraph(f"{format_inr(t_amt)}", style_sub),
                Paragraph(f"{format_inr(item['total'])}", style_bold)
            ])
        items_table = Table(table_data, colWidths=[200, 40, 75, 55, 80, 90])
    else:
        # Table Widths: Item Description (320), Qty (50), Rate (80), Total (90) = 540
        table_data = [
            [
                Paragraph("Item Description", item_header_style),
                Paragraph("Qty", item_header_style),
                Paragraph("Rate (Rs.)", item_header_style),
                Paragraph("Total (Rs.)", item_header_style)
            ]
        ]
        for item in purchase_data['items']:
            table_data.append([
                Paragraph(item['name'], style_sub),
                Paragraph(str(item['qty']), style_sub),
                Paragraph(f"{format_inr(item['rate'])}", style_sub),
                Paragraph(f"{format_inr(item['total'])}", style_bold)
            ])
        items_table = Table(table_data, colWidths=[320, 50, 80, 90])

    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e1b4b')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 15))

    # 3b. Payment History Installments block
    if purchase_data.get('payments'):
        story.append(Paragraph("<b>Payment Installments Made:</b>", style_bold))
        story.append(Spacer(1, 4))
        pay_table_data = [[
            Paragraph("<b>Date</b>", style_bold),
            Paragraph("<b>Payment Mode</b>", style_bold),
            Paragraph("<b>Amount (Rs.)</b>", style_bold),
            Paragraph("<b>Remarks</b>", style_bold)
        ]]
        for p in purchase_data['payments']:
            pay_table_data.append([
                Paragraph(p['date'], style_sub),
                Paragraph(p['mode'], style_sub),
                Paragraph(f"{format_inr(p['amount'])}", style_bold),
                Paragraph(p['remarks'], style_sub)
            ])
        p_table = Table(pay_table_data, colWidths=[100, 100, 100, 240])
        p_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f1f5f9')),
            ('ALIGN', (0,0), (-1,-1), 'LEFT'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('LINEBELOW', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ]))
        story.append(p_table)
        story.append(Spacer(1, 12))

    # 4. Summary / Totals block
    summary_data = []
    if purchase_data.get('gst_enabled'):
        summary_data.append([Paragraph("", style_sub), Paragraph("Taxable Amount:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data.get('taxable_amount', 0.0))}", style_bold)])
        if purchase_data.get('total_cgst', 0.0) > 0:
            summary_data.append([Paragraph("", style_sub), Paragraph("CGST:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data.get('total_cgst', 0.0))}", style_bold)])
        if purchase_data.get('total_sgst', 0.0) > 0:
            summary_data.append([Paragraph("", style_sub), Paragraph("SGST:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data.get('total_sgst', 0.0))}", style_bold)])
        if purchase_data.get('total_igst', 0.0) > 0:
            summary_data.append([Paragraph("", style_sub), Paragraph("IGST:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data.get('total_igst', 0.0))}", style_bold)])
        summary_data.append([Paragraph("", style_sub), Paragraph("Total GST:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data.get('total_gst', 0.0))}", style_bold)])
        
    summary_data.extend([
        [Paragraph("", style_sub), Paragraph("Grand Total:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data['total_amount'])}", style_bold)],
        [Paragraph("", style_sub), Paragraph("Amount Paid:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data['paid_amount'])}", style_bold)],
        [Paragraph("", style_sub), Paragraph("Balance Payable:", style_bold), Paragraph(f"Rs. {format_inr(purchase_data['balance'])}", style_bold)]
    ])
    
    summary_table = Table(summary_data, colWidths=[300, 140, 100])
    summary_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
        ('LINEBELOW', (1,-1), (-1,-1), 1.5, colors.HexColor('#6366f1')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 40))

    # 5. Footer & Sign-off
    footer_text = "<b>Terms & Conditions:</b><br/>1. Goods received in good condition.<br/>2. All disputes subject to local jurisdiction."
    story.append(Paragraph(footer_text, style_sub))
    story.append(Spacer(1, 20))
    story.append(Paragraph("<font size=10 color='#6366f1'><b>Thank you!</b></font>", ParagraphStyle('CenterTextPurchase', parent=style_sub, alignment=1)))

    doc.build(story)


def generate_service_pdf(service_data, file_path):
    """
    Generates a professional PDF service invoice.
    service_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - job_number, date
      - customer_name, customer_mobile
      - device_model, imei, complaint, status, technician
      - service_charge
      - parts: list of dicts {"name", "qty", "cost", "total"}
      - total_amount, paid_amount, balance
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    # Custom Styles
    style_shop_name = ParagraphStyle(
        'ShopNameService',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_header_label = ParagraphStyle(
        'HeaderLabelService',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#64748b')
    )
    
    style_header_val = ParagraphStyle(
        'HeaderValService',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=13,
        textColor=colors.HexColor('#1e293b')
    )

    style_title = ParagraphStyle(
        'InvoiceTitleService',
        fontName=FONT_BOLD,
        fontSize=24,
        leading=28,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextService',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextService',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Invoice Title & Info Right)
    left_info = [
        Paragraph(_esc(service_data['shop_name']), style_shop_name),
        Paragraph(_esc(service_data['shop_address']), style_sub),
        Paragraph(f"Contact: {_esc(service_data['shop_contact'])}", style_sub),
        Paragraph(f"GSTIN: {_esc(service_data['shop_gst'])}", style_sub)
    ]
    
    is_onsite = (service_data.get('job_type') == 'Onsite Installation / Service')
    inv_title_text = "SERVICE & INSTALLATION INVOICE" if is_onsite else "SERVICE INVOICE"
    style_title_use = style_title
    if is_onsite:
        style_title_use = ParagraphStyle(
            'InvoiceTitleServiceOnsite',
            parent=style_title,
            fontSize=16,
            leading=20
        )

    right_info = [
        Paragraph(inv_title_text, style_title_use),
        Spacer(1, 10),
        Paragraph(f"Job Number: <b>{service_data['job_number']}</b>", style_bold),
        Paragraph(f"Date: {service_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 15))

    # 2. Customer details (top-left, no device details in top-right)
    details_data = [
        [Paragraph("<b>CUSTOMER DETAILS:</b>", style_bold)],
        [Paragraph(f"Name: {_esc(service_data['customer_name'])}", style_sub)],
        [Paragraph(f"Mobile: {_esc(service_data['customer_mobile'])}", style_sub)]
    ]
    if service_data.get('customer_address'):
        details_data.append([Paragraph(f"Installation / Site Address: {_esc(service_data['customer_address'])}", style_sub)])
    details_table = Table(details_data, colWidths=[540])
    details_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor('#cbd5e1')),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    
    story.append(details_table)
    story.append(Spacer(1, 15))

    # 3. Items Table (Labor + Spare Parts)
    item_header_style = ParagraphStyle(
        'ItemHeaderService',
        fontName=FONT_BOLD,
        fontSize=10,
        textColor=colors.white
    )
    
    table_data = [
        [
            Paragraph("Service / Part Description", item_header_style),
            Paragraph("Qty", item_header_style),
            Paragraph("Rate (Rs.)", item_header_style),
            Paragraph("Total (Rs.)", item_header_style)
        ]
    ]

    # Add labor
    table_data.append([
        Paragraph("Service Labor & Diagnostic Charges", style_sub),
        Paragraph("1", style_sub),
        Paragraph(f"{format_inr(service_data['service_charge'])}", style_sub),
        Paragraph(f"{format_inr(service_data['service_charge'])}", style_bold)
    ])

    # Add spare parts
    for item in service_data['parts']:
        table_data.append([
            Paragraph(_esc(item['name']), style_sub),
            Paragraph(str(item['qty']), style_sub),
            Paragraph(f"{format_inr(item['cost'])}", style_sub),
            Paragraph(f"{format_inr(item['total'])}", style_bold)
        ])

    items_table = Table(table_data, colWidths=[320, 50, 80, 90])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e1b4b')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 14))

    # 3a. Reorganized Device, Technician & Complaint Information Block
    # Center-aligned, visually distinct, invoice-styled block immediately BELOW the table
    style_sec_title = ParagraphStyle(
        'SecTitleService',
        fontName=FONT_BOLD,
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor('#1e1b4b')
    )
    style_info_head = ParagraphStyle(
        'InfoHeadService',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#4338ca')
    )
    style_info_val = ParagraphStyle(
        'InfoValService',
        fontName=FONT_BOLD,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#1e293b')
    )
    style_complaint_text = ParagraphStyle(
        'ComplaintTextService',
        fontName=FONT_REGULAR,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor('#334155')
    )

    dev_model_str = _esc(service_data.get('device_model') or '-')
    dev_id_str = _esc(service_data.get('imei') or '-')
    tech_str = _esc(service_data.get('technician') or '-')
    complaint_str = _esc(service_data.get('complaint') or '-')
    status_str = _esc(service_data.get('status') or '-')

    banner_title = "<b>MACHINE & INSTALLATION SPECIFICATIONS</b>" if is_onsite else "<b>DEVICE & REPAIR SPECIFICATIONS</b>"
    left_subhead = "<b>MACHINE / ON-SITE DETAILS</b>" if is_onsite else "<b>DEVICE DETAILS</b>"
    right_subhead = "<b>ENGINEER & WORK STATUS</b>" if is_onsite else "<b>TECHNICIAN & REPAIR STATUS</b>"
    model_label = "Machine / Unit:" if is_onsite else "Device Model / Detail:"
    tech_label = "Assigned Engineer:" if is_onsite else "Assigned Technician:"
    id_label = "Serial / Machine ID:" if is_onsite else "Device ID / IMEI / Serial:"
    complaint_title = "<b>WORK SPECIFICATIONS / DETAILS:</b>" if is_onsite else "<b>COMPLAINT & REPAIR ISSUE DETAILS:</b>"

    info_block_data = [
        # Top banner title
        [
            Paragraph(banner_title, style_sec_title),
            ""
        ],
        # Section Subheaders
        [
            Paragraph(left_subhead, style_info_head),
            Paragraph(right_subhead, style_info_head)
        ],
        # Row 1
        [
            Paragraph(f"<font color='#64748b'>{model_label}</font> <b>{dev_model_str}</b>", style_info_val),
            Paragraph(f"<font color='#64748b'>{tech_label}</font> <b>{tech_str}</b>", style_info_val)
        ],
        # Row 2
        [
            Paragraph(f"<font color='#64748b'>{id_label}</font> <b>{dev_id_str}</b>", style_info_val),
            Paragraph(f"<font color='#64748b'>Job Status:</font> <b>{status_str}</b>", style_info_val)
        ],
        # Row 3: Complaint details spanning full width
        [
            Paragraph(f"{complaint_title}<br/><font color='#334155'>{complaint_str}</font>", style_complaint_text),
            ""
        ]
    ]

    info_table = Table(info_block_data, colWidths=[270, 270])
    info_table.setStyle(TableStyle([
        ('SPAN', (0, 0), (1, 0)),  # Span main title across both columns
        ('SPAN', (0, 4), (1, 4)),  # Span complaint across both columns
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#cbd5e1')),
        ('LINEBELOW', (0, 0), (-1, 0), 1, colors.HexColor('#cbd5e1')),
        ('LINEBELOW', (0, 1), (-1, 1), 0.5, colors.HexColor('#e2e8f0')),
        ('LINEBELOW', (0, 3), (-1, 3), 0.5, colors.HexColor('#e2e8f0')),
        ('LINEBEFORE', (1, 1), (1, 3), 0.5, colors.HexColor('#e2e8f0')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
    ]))

    story.append(info_table)
    story.append(Spacer(1, 14))

    # 3. Summary / Totals block (Estimate, Grand Total, Advance, Balance Due)
    est_amt = float(service_data.get('estimate_amount') or 0.0)
    adv_amt = float(service_data.get('advance_payment') or 0.0)
    total_paid = float(service_data.get('paid_amount') or 0.0)
    addl_paid = max(0.0, total_paid - adv_amt)

    summary_data = []
    if est_amt > 0:
        summary_data.append([
            Paragraph("", style_sub),
            Paragraph("Estimate Amount:", style_bold),
            Paragraph(f"Rs. {format_inr(est_amt)}", style_bold)
        ])
    if service_data.get('gst_enabled'):
        taxable_val = float(service_data.get('taxable_amount', 0.0) or 0.0)
        gst_amt = float(service_data.get('total_gst', 0.0) or 0.0)
        gst_pct = float(service_data.get('gst_rate', 0.0) or 0.0)
        sac_txt = f" (SAC: {_esc(service_data.get('sac_code'))})" if service_data.get('sac_code') else ""
        summary_data.append([
            Paragraph("", style_sub),
            Paragraph(f"Taxable Value{sac_txt}:", style_sub),
            Paragraph(f"Rs. {format_inr(taxable_val)}", style_sub),
        ])
        summary_data.append([
            Paragraph("", style_sub),
            Paragraph(f"GST ({gst_pct:g}%):", style_sub),
            Paragraph(f"Rs. {format_inr(gst_amt)}", style_sub),
        ])
    summary_data.append([
        Paragraph("", style_sub),
        Paragraph("Grand Total:", style_bold),
        Paragraph(f"Rs. {format_inr(service_data['total_amount'])}", style_bold)
    ])

    if adv_amt > 0:
        summary_data.append([
            Paragraph("", style_sub),
            Paragraph("Advance Payment Received:", style_bold),
            Paragraph(f"Rs. {format_inr(adv_amt)}", style_bold)
        ])
        if addl_paid > 0:
            summary_data.append([
                Paragraph("", style_sub),
                Paragraph("Additional Payments:", style_bold),
                Paragraph(f"Rs. {format_inr(addl_paid)}", style_bold)
            ])
            summary_data.append([
                Paragraph("", style_sub),
                Paragraph("Total Amount Paid:", style_bold),
                Paragraph(f"Rs. {format_inr(total_paid)}", style_bold)
            ])
    else:
        summary_data.append([
            Paragraph("", style_sub),
            Paragraph("Amount Paid:", style_bold),
            Paragraph(f"Rs. {format_inr(total_paid)}", style_bold)
        ])

    summary_data.append([
        Paragraph("", style_sub),
        Paragraph("Balance Due:", style_bold),
        Paragraph(f"Rs. {format_inr(service_data['balance'])}", style_bold)
    ])
    
    summary_table = Table(summary_data, colWidths=[300, 140, 100])
    summary_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
        ('LINEBELOW', (1,-1), (-1,-1), 1.5, colors.HexColor('#6366f1')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 14))

    # 4. Payment History (Installments) block - positioned below Balance Due and above Terms
    if service_data.get('payments'):
        story.append(Paragraph("<b>Payment History (Installments):</b>", style_bold))
        story.append(Spacer(1, 5))
        pay_table_data = [[
            Paragraph("<b>Date</b>", style_bold),
            Paragraph("<b>Payment Mode</b>", style_bold),
            Paragraph("<b>Amount (Rs.)</b>", style_bold),
            Paragraph("<b>Remarks / Note</b>", style_bold)
        ]]
        for p in service_data['payments']:
            pay_table_data.append([
                Paragraph(p['date'], style_sub),
                Paragraph(p['mode'], style_sub),
                Paragraph(f"{format_inr(p['amount'])}", style_bold),
                Paragraph(p['remarks'], style_sub)
            ])
        p_table = Table(pay_table_data, colWidths=[90, 100, 90, 260])
        p_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f1f5f9')),
            ('ALIGN', (0,0), (-1,-1), 'LEFT'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 5),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('LINEBELOW', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ]))
        story.append(p_table)
        story.append(Spacer(1, 16))

    # 5. Footer & Sign-off
    footer_text = "<b>Terms & Conditions:</b><br/>1. 30 days warranty on spare parts replaced (does not cover physical/liquid damage).<br/>2. Please collect device within 15 days of repair completion."
    story.append(Paragraph(footer_text, style_sub))
    story.append(Spacer(1, 20))
    story.append(Paragraph("<font size=10 color='#6366f1'><b>Thank you! Visit again.</b></font>", ParagraphStyle('CenterTextService', parent=style_sub, alignment=1)))

    doc.build(story)


def generate_payment_pdf(payment_data, file_path):
    """
    Generates a professional PDF payment receipt / voucher.
    payment_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - payment_id, date, party_type (customer/supplier), party_name, party_mobile
      - amount, payment_mode, remarks
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    # Custom Styles
    style_shop_name = ParagraphStyle(
        'ShopNamePayment',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'InvoiceTitlePayment',
        fontName=FONT_BOLD,
        fontSize=24,
        leading=28,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextPayment',
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextPayment',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Receipt Title & Info Right)
    left_info = [
        Paragraph(payment_data['shop_name'], style_shop_name),
        Paragraph(payment_data['shop_address'], style_sub),
        Paragraph(f"Contact: {payment_data['shop_contact']}", style_sub),
        Paragraph(f"GSTIN: {payment_data['shop_gst']}", style_sub)
    ]
    
    title_text = "PAYMENT RECEIPT" if payment_data['party_type'] == 'customer' else "PAYMENT VOUCHER"
    right_info = [
        Paragraph(title_text, style_title),
        Spacer(1, 10),
        Paragraph(f"Receipt No: <b>#{payment_data['payment_id']}</b>", style_bold),
        Paragraph(f"Date: {payment_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 25))

    # 2. Receipt Details Card
    party_label = "RECEIVED FROM:" if payment_data['party_type'] == 'customer' else "PAID TO:"
    
    payment_details = [
        [
            Paragraph(f"<b>{party_label}</b>", style_bold),
            Paragraph(f"<b>{payment_data['party_name']}</b> (Mobile: {payment_data['party_mobile']})", style_sub)
        ],
        [
            Paragraph("<b>AMOUNT:</b>", style_bold),
            Paragraph(f"<b>Rs. {format_inr(payment_data['amount'])}</b>", style_bold)
        ],
        [
            Paragraph("<b>PAYMENT MODE:</b>", style_bold),
            Paragraph(payment_data['payment_mode'], style_sub)
        ],
        [
            Paragraph("<b>REMARKS / NOTES:</b>", style_bold),
            Paragraph(payment_data['remarks'] or "-", style_sub)
        ]
    ]
    
    details_table = Table(payment_details, colWidths=[150, 390])
    details_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(details_table)
    story.append(Spacer(1, 50))

    # 3. Signatures
    sig_data = [
        [
            Paragraph("Customer/Receiver Signature", style_sub),
            Paragraph("Authorized Signatory", style_sub)
        ]
    ]
    sig_table = Table(sig_data, colWidths=[270, 270])
    sig_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (0,0), 'LEFT'),
        ('ALIGN', (1,0), (1,0), 'RIGHT'),
        ('LINEABOVE', (0,0), (-1,-1), 1, colors.HexColor('#475569')),
        ('TOPPADDING', (0,0), (-1,-1), 10),
    ]))
    
    story.append(sig_table)

    doc.build(story)


def generate_ledger_pdf(ledger_data, file_path):
    """
    Generates a professional PDF ledger breakup report.
    ledger_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - date  (Statement Date / Date Generated)
      - party_type ('customer' or 'supplier')
      - party_name, party_mobile, party_address
      - transactions: list of dicts {"date", "ref", "desc", "debit", "credit", "balance"}
      - net_balance, balance_label
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    # Custom Styles
    style_shop_name = ParagraphStyle(
        'ShopNameLedger',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'LedgerTitle',
        fontName=FONT_BOLD,
        fontSize=24,
        leading=28,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextLedger',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextLedger',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#1e293b')
    )
    
    style_red = ParagraphStyle(
        'RedTextLedger',
        parent=style_sub,
        textColor=colors.HexColor('#ef4444')
    )
    
    style_green = ParagraphStyle(
        'GreenTextLedger',
        parent=style_sub,
        textColor=colors.HexColor('#8fd53b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Title & Statement Date Right)
    left_info = [
        Paragraph(ledger_data['shop_name'], style_shop_name),
        Paragraph(ledger_data['shop_address'], style_sub),
        Paragraph(f"Contact: {ledger_data['shop_contact']}", style_sub),
        Paragraph(f"GSTIN: {ledger_data['shop_gst']}", style_sub)
    ]
    
    right_info = [
        Paragraph("LEDGER STATEMENT", style_title),
        Spacer(1, 10),
        Paragraph(f"Generated Date: {ledger_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Party details
    party_hdr = "CUSTOMER DETAILS" if ledger_data['party_type'] == 'customer' else "SUPPLIER DETAILS"
    party_data = [
        [
            Paragraph(f"<b>{party_hdr}:</b>", style_bold), 
            Paragraph("", style_sub)
        ],
        [
            Paragraph(ledger_data['party_name'], style_bold),
            Paragraph(f"Mobile: {ledger_data['party_mobile']}", style_sub)
        ],
        [
            Paragraph(ledger_data['party_address'] or "N/A", style_sub),
            Paragraph("", style_sub)
        ]
    ]
    party_table = Table(party_data, colWidths=[270, 270])
    party_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor('#cbd5e1')),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    
    story.append(party_table)
    story.append(Spacer(1, 20))

    # 3. Transactions Table
    # Table Widths: Date (70), Ref / Invoice (90), Description (160), Debit (75), Credit (75), Balance (70) = 540
    item_header_style = ParagraphStyle(
        'ItemHeaderLedger',
        fontName=FONT_BOLD,
        fontSize=10,
        textColor=colors.white
    )
    
    headers = [
        Paragraph("Date", item_header_style),
        Paragraph("Ref / Invoice", item_header_style),
        Paragraph("Description", item_header_style),
        Paragraph("Debit (+)" if ledger_data['party_type'] == 'customer' else "Debit (-)", item_header_style),
        Paragraph("Credit (-)" if ledger_data['party_type'] == 'customer' else "Credit (+)", item_header_style),
        Paragraph("Balance", item_header_style)
    ]

    table_data = [headers]

    for tx in ledger_data['transactions']:
        # debit formatting
        if tx['debit'] > 0:
            debit_val = f"{format_inr(tx['debit'])}"
            debit_p = Paragraph(debit_val, style_red if ledger_data['party_type'] == 'customer' else style_green)
        else:
            debit_p = Paragraph("-", style_sub)
            
        # credit formatting
        if tx['credit'] > 0:
            credit_val = f"{format_inr(tx['credit'])}"
            credit_p = Paragraph(credit_val, style_green if ledger_data['party_type'] == 'customer' else style_red)
        else:
            credit_p = Paragraph("-", style_sub)
            
        # balance formatting
        bal_val = f"{format_inr(tx['balance'])}"
        
        table_data.append([
            Paragraph(tx['date'], style_sub),
            Paragraph(tx['ref'], style_sub),
            Paragraph(tx['desc'], style_sub),
            debit_p,
            credit_p,
            Paragraph(bal_val, style_bold)
        ])

    tx_table = Table(table_data, colWidths=[70, 90, 160, 75, 75, 70])
    tx_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e1b4b')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(tx_table)
    story.append(Spacer(1, 15))

    # 4. Summary / Outstanding
    summary_data = [
        [Paragraph("", style_sub), Paragraph(f"{ledger_data['balance_label']}:", style_bold), Paragraph(f"Rs. {format_inr(ledger_data['net_balance'])}", style_bold)]
    ]
    
    summary_table = Table(summary_data, colWidths=[300, 140, 100])
    summary_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
        ('LINEBELOW', (1,-1), (-1,-1), 1.5, colors.HexColor('#6366f1')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 40))

    # 5. Footer & Sign-off
    story.append(Paragraph("<font size=10 color='#6366f1'><b>Thank you!</b></font>", ParagraphStyle('CenterTextLedger', parent=style_sub, alignment=1)))

    doc.build(story)

def generate_money_transfer_pdf(transfer_data, file_path):
    """
    Generates a professional PDF money transfer receipt / voucher.
    transfer_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - transaction_number, date
      - customer_name, beneficiary_name
      - transfer_type ('UPI' or 'Bank Transfer')
      - upi_id (if UPI)
      - bank_account_number, ifsc_code (if Bank Transfer)
      - amount, service_charge, total_amount
      - deadline_date, status, remarks
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'ShopNameMT',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'InvoiceTitleMT',
        fontName=FONT_BOLD,
        fontSize=22,
        leading=26,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextMT',
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextMT',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Title & Info Right)
    left_info = [
        Paragraph(transfer_data['shop_name'], style_shop_name),
        Paragraph(transfer_data['shop_address'], style_sub),
        Paragraph(f"Contact: {transfer_data['shop_contact']}", style_sub),
        Paragraph(f"GSTIN: {transfer_data['shop_gst']}", style_sub)
    ]
    
    right_info = [
        Paragraph("MONEY TRANSFER RECEIPT", style_title),
        Spacer(1, 10),
        Paragraph(f"Transaction No: <b>{transfer_data['transaction_number']}</b>", style_bold),
        Paragraph(f"Date: {transfer_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 25))

    # 2. Receipt Details Card
    details = [
        [
            Paragraph("<b>SENDER (CUSTOMER):</b>", style_bold),
            Paragraph(transfer_data['customer_name'], style_sub)
        ],
        [
            Paragraph("<b>BENEFICIARY NAME:</b>", style_bold),
            Paragraph(transfer_data['beneficiary_name'], style_sub)
        ],
        [
            Paragraph("<b>TRANSFER TYPE:</b>", style_bold),
            Paragraph(transfer_data['transfer_type'], style_sub)
        ]
    ]

    if transfer_data['transfer_type'] == 'UPI':
        details.append([
            Paragraph("<b>UPI ID / MOBILE:</b>", style_bold),
            Paragraph(transfer_data['upi_id'] or "-", style_sub)
        ])
    else:
        details.append([
            Paragraph("<b>BANK ACCOUNT NO:</b>", style_bold),
            Paragraph(transfer_data['bank_account_number'] or "-", style_sub)
        ])
        details.append([
            Paragraph("<b>IFSC CODE:</b>", style_bold),
            Paragraph(transfer_data['ifsc_code'] or "-", style_sub)
        ])

    details.extend([
        [
            Paragraph("<b>TRANSFER AMOUNT:</b>", style_bold),
            Paragraph(f"Rs. {format_inr(transfer_data['amount'])}", style_bold)
        ],
        [
            Paragraph("<b>SERVICE CHARGE:</b>", style_bold),
            Paragraph(f"Rs. {format_inr(transfer_data['service_charge'])}", style_sub)
        ],
        [
            Paragraph("<b>TOTAL PAYABLE:</b>", style_bold),
            Paragraph(f"Rs. {format_inr(transfer_data['total_amount'])}", style_bold)
        ],
        [
            Paragraph("<b>DEADLINE DATE:</b>", style_bold),
            Paragraph(transfer_data['deadline_date'], style_sub)
        ],
        [
            Paragraph("<b>STATUS:</b>", style_bold),
            Paragraph(transfer_data['status'], style_bold)
        ],
        [
            Paragraph("<b>REMARKS / NOTES:</b>", style_bold),
            Paragraph(transfer_data['remarks'] or "-", style_sub)
        ]
    ])
    
    details_table = Table(details, colWidths=[150, 390])
    details_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,0), (-1,-2), 0.5, colors.HexColor('#cbd5e1')),
        ('LINEBELOW', (0,-1), (-1,-1), 1.5, colors.HexColor('#6366f1')),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(details_table)
    story.append(Spacer(1, 40))

    # 3. Signatures
    sig_data = [
        [
            Paragraph("Customer Signature", style_sub),
            Paragraph("Authorized Signatory", style_sub)
        ]
    ]
    sig_table = Table(sig_data, colWidths=[270, 270])
    story.append(sig_table)
    doc.build(story)


def generate_low_stock_pdf(report_data, file_path):
    """
    Generates a professional PDF report for Low Stock items.
    report_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - date
      - items: list of dicts {"name", "brand_model", "current_stock", "low_limit"}
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'ShopNameStock',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'StockTitle',
        fontName=FONT_BOLD,
        fontSize=22,
        leading=26,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextStock',
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextStock',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid
    left_info = [
        Paragraph(report_data['shop_name'], style_shop_name),
        Paragraph(report_data['shop_address'], style_sub),
        Paragraph(f"Contact: {report_data['shop_contact']}", style_sub),
        Paragraph(f"GSTIN: {report_data['shop_gst']}", style_sub)
    ]
    
    right_info = [
        Paragraph("LOW STOCK REPORT", style_title),
        Spacer(1, 10),
        Paragraph(f"Date Generated: {report_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Divider line
    story.append(Table([[""]], colWidths=[540], rowHeights=[1], style=TableStyle([
        ('LINEBELOW', (0,0), (-1,-1), 1.5, colors.HexColor('#6366f1')),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
    ])))
    story.append(Spacer(1, 15))

    # 3. Items Table
    table_data = [
        [
            Paragraph("Product Name", style_bold),
            Paragraph("Brand / Model", style_bold),
            Paragraph("Current Stock", style_bold),
            Paragraph("Low Limit", style_bold)
        ]
    ]

    for item in report_data['items']:
        stock_qty = item['current_stock']
        table_data.append([
            Paragraph(item['name'], style_sub),
            Paragraph(item['brand_model'], style_sub),
            Paragraph(str(stock_qty), style_bold),
            Paragraph(str(item['low_limit']), style_sub)
        ])

    items_table = Table(table_data, colWidths=[240, 160, 70, 70])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e2e8f0')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 30))

    # 4. Footer & Sign-off
    story.append(Paragraph("<font size=10 color='#6366f1'><b>SUN COMPUTERS Stock Management System</b></font>", ParagraphStyle('CenterTextStockFooter', parent=style_sub, alignment=1)))

    doc.build(story)


def generate_outstanding_pdf(report_data, file_path):
    """
    Generates a professional PDF report for Outstanding Balances (Customer Receivables or Supplier Payables).
    report_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - date
      - party_type: 'customer' or 'supplier'
      - items: list of dicts {"name", "mobile", "balance"}
      - total_amount
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'ShopNameOutstanding',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    title_text = "CUSTOMER OUTSTANDING BALANCES" if report_data['party_type'] == 'customer' else "SUPPLIER OUTSTANDING BALANCES"
    title_color = '#f59e0b' if report_data['party_type'] == 'customer' else '#ef4444'
    
    style_title = ParagraphStyle(
        'OutstandingTitle',
        fontName=FONT_BOLD,
        fontSize=16,
        leading=20,
        textColor=colors.HexColor(title_color),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextOutstanding',
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextOutstanding',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid
    left_info = [
        Paragraph(report_data['shop_name'], style_shop_name),
        Paragraph(report_data['shop_address'], style_sub),
        Paragraph(f"Contact: {report_data['shop_contact']}", style_sub),
        Paragraph(f"GSTIN: {report_data['shop_gst']}", style_sub)
    ]
    
    right_info = [
        Paragraph(title_text, style_title),
        Spacer(1, 10),
        Paragraph(f"Date Generated: {report_data['date']}", style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Divider line
    story.append(Table([[""]], colWidths=[540], rowHeights=[1], style=TableStyle([
        ('LINEBELOW', (0,0), (-1,-1), 1.5, colors.HexColor(title_color)),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
    ])))
    story.append(Spacer(1, 15))

    # 3. Items Table
    headers = [
        Paragraph("Customer Name" if report_data['party_type'] == 'customer' else "Supplier Name", style_bold),
        Paragraph("Mobile / Contact", style_bold),
        Paragraph("Outstanding Balance (Rs.)" if report_data['party_type'] == 'customer' else "Payable Balance (Rs.)", style_bold)
    ]
    table_data = [headers]

    for item in report_data['items']:
        table_data.append([
            Paragraph(item['name'], style_sub),
            Paragraph(item['mobile'], style_sub),
            Paragraph(f"Rs. {format_inr(item['balance'])}", style_bold)
        ])

    # Add Total Row
    table_data.append([
        Paragraph("<b>TOTAL</b>", style_bold),
        Paragraph("", style_sub),
        Paragraph(f"<b>Rs. {format_inr(report_data['total_amount'])}</b>", style_bold)
    ])

    items_table = Table(table_data, colWidths=[240, 160, 140])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0,-1), (-1,-1), colors.HexColor('#f1f5f9')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-2), 0.5, colors.HexColor('#e2e8f0')),
        ('LINEABOVE', (0,-1), (-1,-1), 1, colors.HexColor('#94a3b8')),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 30))

    # 4. Footer & Sign-off
    story.append(Paragraph("<font size=10 color='#6366f1'><b>SUN COMPUTERS Management System</b></font>", ParagraphStyle('CenterTextFooter', parent=style_sub, alignment=1)))

    doc.build(story)


def generate_sales_return_pdf(return_data, file_path):
    """
    Generates a professional PDF credit note for sales return.
    return_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - return_number, date, invoice_number (optional original invoice)
      - customer_name, customer_mobile, customer_address
      - items: list of dicts {"name", "qty", "rate", "total"}
      - total_amount, refund_amount, balance_deducted
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'ShopNameSR',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'SRTitle',
        fontName=FONT_BOLD,
        fontSize=22,
        leading=26,
        textColor=colors.HexColor('#dc2626'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextSR',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextSR',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Title & Info Right)
    left_info = [
        Paragraph(_esc(return_data['shop_name']), style_shop_name),
        Paragraph(_esc(return_data['shop_address']), style_sub),
        Paragraph(f"Contact: {_esc(return_data['shop_contact'])}", style_sub),
        Paragraph(f"GSTIN: {_esc(return_data['shop_gst'])}", style_sub)
    ]
    
    ref_invoice = return_data.get('invoice_number')
    ref_invoice_str = f"Ref Invoice: {_esc(ref_invoice)}" if ref_invoice else ""
    
    right_info = [
        Paragraph("CREDIT NOTE", style_title),
        Paragraph("(SALES RETURN)", ParagraphStyle('SRSubTitle', parent=style_bold, alignment=2, textColor=colors.HexColor('#64748b'))),
        Spacer(1, 5),
        Paragraph(f"Return No: <b>{_esc(return_data['return_number'])}</b>", style_bold),
        Paragraph(f"Date: {_esc(return_data['date'])}", style_sub),
        Paragraph(ref_invoice_str, style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Customer details (Bill To)
    bill_to_data = [
        [
            Paragraph("<b>CUSTOMER DETAILS:</b>", style_bold), 
            Paragraph("", style_sub)
        ],
        [
            Paragraph(_esc(return_data['customer_name']), style_bold),
            Paragraph(f"Mobile: {_esc(return_data['customer_mobile'])}", style_sub)
        ],
        [
            Paragraph(_esc(return_data['customer_address'] or "N/A"), style_sub),
            Paragraph("", style_sub)
        ]
    ]
    bill_to_table = Table(bill_to_data, colWidths=[270, 270])
    bill_to_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor('#cbd5e1')),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    
    story.append(bill_to_table)
    story.append(Spacer(1, 20))

    # 3. Items Table
    item_header_style = ParagraphStyle(
        'ItemHeaderSR',
        fontName=FONT_BOLD,
        fontSize=10,
        textColor=colors.white
    )
    
    table_data = [
        [
            Paragraph("Returned Item Description", item_header_style),
            Paragraph("Qty", item_header_style),
            Paragraph("Rate (Rs.)", item_header_style),
            Paragraph("Total (Rs.)", item_header_style)
        ]
    ]

    for item in return_data['items']:
        table_data.append([
            Paragraph(_esc(item['name']), style_sub),
            Paragraph(_esc(item['qty']), style_sub),
            Paragraph(f"{format_inr(item['rate'])}", style_sub),
            Paragraph(f"{format_inr(item['total'])}", style_bold)
        ])

    items_table = Table(table_data, colWidths=[320, 50, 80, 90])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#7f1d1d')), # Dark red header
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 15))

    # 3b. Payment History Installments block
    if return_data.get('payments'):
        story.append(Paragraph("<b>Refund Details:</b>", style_bold))
        story.append(Spacer(1, 4))
        pay_table_data = [[
            Paragraph("<b>Date</b>", style_bold),
            Paragraph("<b>Payment Mode</b>", style_bold),
            Paragraph("<b>Amount (Rs.)</b>", style_bold),
            Paragraph("<b>Remarks</b>", style_bold)
        ]]
        for p in return_data['payments']:
            pay_table_data.append([
                Paragraph(_esc(p['date']), style_sub),
                Paragraph(_esc(p['mode']), style_sub),
                Paragraph(f"{format_inr(p['amount'])}", style_bold),
                Paragraph(_esc(p['remarks']), style_sub)
            ])
        p_table = Table(pay_table_data, colWidths=[100, 100, 100, 240])
        p_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f1f5f9')),
            ('ALIGN', (0,0), (-1,-1), 'LEFT'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('LINEBELOW', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ]))
        story.append(p_table)
        story.append(Spacer(1, 12))

    # 4. Summary / Totals block
    summary_data = []
    if float(return_data.get('total_gst', 0.0) or 0.0) > 0:
        summary_data.append([Paragraph("", style_sub), Paragraph("Taxable Value:", style_bold), Paragraph(f"Rs. {format_inr(return_data.get('taxable_amount', 0.0))}", style_bold)])
        summary_data.append([Paragraph("", style_sub), Paragraph("GST Included:", style_bold), Paragraph(f"Rs. {format_inr(return_data.get('total_gst', 0.0))}", style_bold)])
    summary_data.extend([
        [Paragraph("", style_sub), Paragraph("Total Return Value:", style_bold), Paragraph(f"Rs. {format_inr(return_data['total_amount'])}", style_bold)],
        [Paragraph("", style_sub), Paragraph("Refund Paid (Cash/Bank):", style_bold), Paragraph(f"Rs. {format_inr(return_data['refund_amount'])}", style_bold)],
        [Paragraph("", style_sub), Paragraph("Balance Adjusted:", style_bold), Paragraph(f"Rs. {format_inr(return_data['balance_deducted'])}", style_bold)]
    ])
    
    summary_table = Table(summary_data, colWidths=[300, 140, 100])
    summary_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
        ('LINEBELOW', (1,-1), (-1,-1), 1.5, colors.HexColor('#dc2626')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 40))

    # 5. Footer & Sign-off
    story.append(Paragraph("This is a Credit Note issued against a sales return.", style_sub))
    doc.build(story)


def generate_purchase_return_pdf(return_data, file_path):
    """
    Generates a professional PDF debit note for purchase return.
    return_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - return_number, date, invoice_number (optional original invoice)
      - supplier_name, supplier_mobile, supplier_address
      - items: list of dicts {"name", "qty", "rate", "total"}
      - total_amount, refund_received, balance_deducted
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'ShopNamePR',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'PRTitle',
        fontName=FONT_BOLD,
        fontSize=22,
        leading=26,
        textColor=colors.HexColor('#dc2626'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextPR',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextPR',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#1e293b')
    )

    story = []

    # 1. Header Grid (Shop Details Left, Title & Info Right)
    left_info = [
        Paragraph(_esc(return_data['shop_name']), style_shop_name),
        Paragraph(_esc(return_data['shop_address']), style_sub),
        Paragraph(f"Contact: {_esc(return_data['shop_contact'])}", style_sub),
        Paragraph(f"GSTIN: {_esc(return_data['shop_gst'])}", style_sub)
    ]
    
    ref_invoice = return_data.get('invoice_number')
    ref_invoice_str = f"Ref Invoice: {_esc(ref_invoice)}" if ref_invoice else ""
    
    right_info = [
        Paragraph("DEBIT NOTE", style_title),
        Paragraph("(PURCHASE RETURN)", ParagraphStyle('PRSubTitle', parent=style_bold, alignment=2, textColor=colors.HexColor('#64748b'))),
        Spacer(1, 5),
        Paragraph(f"Return No: <b>{_esc(return_data['return_number'])}</b>", style_bold),
        Paragraph(f"Date: {_esc(return_data['date'])}", style_sub),
        Paragraph(ref_invoice_str, style_sub)
    ]
    
    header_table_data = [
        [left_info, right_info]
    ]
    
    header_table = Table(header_table_data, colWidths=[300, 240])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Supplier details (Bill To)
    bill_to_data = [
        [
            Paragraph("<b>SUPPLIER DETAILS:</b>", style_bold), 
            Paragraph("", style_sub)
        ],
        [
            Paragraph(_esc(return_data['supplier_name']), style_bold),
            Paragraph(f"Mobile: {_esc(return_data['supplier_mobile'])}", style_sub)
        ],
        [
            Paragraph(_esc(return_data['supplier_address'] or "N/A"), style_sub),
            Paragraph("", style_sub)
        ]
    ]
    bill_to_table = Table(bill_to_data, colWidths=[270, 270])
    bill_to_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBELOW', (0,-1), (-1,-1), 1, colors.HexColor('#cbd5e1')),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    
    story.append(bill_to_table)
    story.append(Spacer(1, 20))

    # 3. Items Table
    item_header_style = ParagraphStyle(
        'ItemHeaderPR',
        fontName=FONT_BOLD,
        fontSize=10,
        textColor=colors.white
    )
    
    table_data = [
        [
            Paragraph("Returned Item Description", item_header_style),
            Paragraph("Qty", item_header_style),
            Paragraph("Rate (Rs.)", item_header_style),
            Paragraph("Total (Rs.)", item_header_style)
        ]
    ]

    for item in return_data['items']:
        table_data.append([
            Paragraph(_esc(item['name']), style_sub),
            Paragraph(_esc(item['qty']), style_sub),
            Paragraph(f"{format_inr(item['rate'])}", style_sub),
            Paragraph(f"{format_inr(item['total'])}", style_bold)
        ])

    items_table = Table(table_data, colWidths=[320, 50, 80, 90])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#7f1d1d')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 15))

    # 3b. Payment History Installments block
    if return_data.get('payments'):
        story.append(Paragraph("<b>Refund Details:</b>", style_bold))
        story.append(Spacer(1, 4))
        pay_table_data = [[
            Paragraph("<b>Date</b>", style_bold),
            Paragraph("<b>Payment Mode</b>", style_bold),
            Paragraph("<b>Amount (Rs.)</b>", style_bold),
            Paragraph("<b>Remarks</b>", style_bold)
        ]]
        for p in return_data['payments']:
            pay_table_data.append([
                Paragraph(_esc(p['date']), style_sub),
                Paragraph(_esc(p['mode']), style_sub),
                Paragraph(f"{format_inr(p['amount'])}", style_bold),
                Paragraph(_esc(p['remarks']), style_sub)
            ])
        p_table = Table(pay_table_data, colWidths=[100, 100, 100, 240])
        p_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f1f5f9')),
            ('ALIGN', (0,0), (-1,-1), 'LEFT'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 4),
            ('LINEBELOW', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ]))
        story.append(p_table)
        story.append(Spacer(1, 12))

    # 4. Summary / Totals block
    summary_data = [
        [Paragraph("", style_sub), Paragraph("Total Return Value:", style_bold), Paragraph(f"Rs. {format_inr(return_data['total_amount'])}", style_bold)],
        [Paragraph("", style_sub), Paragraph("Refund Received (Cash/Bank):", style_bold), Paragraph(f"Rs. {format_inr(return_data['refund_received'])}", style_bold)],
        [Paragraph("", style_sub), Paragraph("Balance Adjusted:", style_bold), Paragraph(f"Rs. {format_inr(return_data['balance_deducted'])}", style_bold)]
    ]
    
    summary_table = Table(summary_data, colWidths=[300, 140, 100])
    summary_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('ALIGN', (1,0), (-1,-1), 'RIGHT'),
        ('LINEBELOW', (1,-1), (-1,-1), 1.5, colors.HexColor('#dc2626')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 40))

    # 5. Footer & Sign-off
    story.append(Paragraph("This is a Debit Note issued against a purchase return.", style_sub))
    doc.build(story)


def generate_inventory_profit_pdf(report_data, file_path):
    """
    Generates a professional A4 Landscape PDF report for Inventory holding and profitability.
    """
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
    import datetime

    # A4 Landscape is 841.89 x 595.27 points
    doc = SimpleDocTemplate(
        file_path,
        pagesize=landscape(A4),
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'ShopNamePL',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#6366f1')
    )
    
    style_title = ParagraphStyle(
        'ReportTitlePL',
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right aligned
    )

    style_sub = ParagraphStyle(
        'SubtextPL',
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'BoldTextPL',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#1e293b')
    )

    style_header = ParagraphStyle(
        'HeaderStylePL',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.white
    )

    style_cell = ParagraphStyle(
        'CellStylePL',
        fontName=FONT_REGULAR,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor('#1e293b')
    )

    style_cell_bold = ParagraphStyle(
        'CellBoldStylePL',
        fontName=FONT_BOLD,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor('#1e293b')
    )

    story = []
    
    # 1. Company and Report Header
    header_data = [
        [
            Paragraph(f"<b>{report_data['shop_name']}</b><br/>"
                      f"<font size=8>{report_data['shop_address']}<br/>"
                      f"Contact: {report_data['shop_contact']} | GSTIN: {report_data['shop_gst']}</font>", style_sub),
            Paragraph("<b>INVENTORY PROFITABILITY</b><br/>"
                      f"<font size=10>Date: {report_data['date']}<br/>"
                      f"Range: {report_data['date_range']}</font>", style_title)
        ]
    ]
    header_table = Table(header_data, colWidths=[400, 370])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 15),
        ('LINEBELOW', (0,0), (-1,-1), 1, colors.HexColor('#cbd5e1')),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 15))
    
    # 2. KPI Summary Section (6 horizontal boxes)
    kpi_card_style = TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor('#e2e8f0')),
        ('TOPPADDING', (0,0), (-1,-1), 8),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ])
    
    kpi_data = [
        [
            Paragraph("<font size=8 color='#64748b'>TOTAL PURCHASE VALUE</font><br/><b><font size=11 color='#1e293b'>Rs. " + f"{format_inr(report_data['total_purchase_value'])}" + "</font></b>", style_sub),
            Paragraph("<font size=8 color='#64748b'>TOTAL SALES VALUE</font><br/><b><font size=11 color='#1e293b'>Rs. " + f"{format_inr(report_data['total_sales_value'])}" + "</font></b>", style_sub),
            Paragraph("<font size=8 color='#64748b'>TOTAL GROSS PROFIT</font><br/><b><font size=11 color='#8fd53b'>Rs. " + f"{format_inr(report_data['total_gross_profit'])}" + "</font></b>", style_sub),
            Paragraph("<font size=8 color='#64748b'>TOTAL INTEREST COST</font><br/><b><font size=11 color='#ef4444'>Rs. " + f"{format_inr(report_data['total_interest_cost'])}" + "</font></b>", style_sub),
            Paragraph("<font size=8 color='#64748b'>TOTAL NET PROFIT</font><br/><b><font size=11 color='#6366f1'>Rs. " + f"{format_inr(report_data['total_net_profit'])}" + "</font></b>", style_sub),
            Paragraph("<font size=8 color='#64748b'>AVG DAYS IN STOCK</font><br/><b><font size=11 color='#3b82f6'>" + f"{report_data['avg_days']:.1f}" + " Days</font></b>", style_sub),
        ]
    ]
    
    # 770pt width
    kpi_table = Table(kpi_data, colWidths=[128, 128, 129, 128, 129, 128])
    kpi_table.setStyle(kpi_card_style)
    story.append(kpi_table)
    story.append(Spacer(1, 15))
    
    # 3. Detailed Data Table
    table_headers = [
        Paragraph("Code", style_header),
        Paragraph("Product Name", style_header),
        Paragraph("Pur. Date", style_header),
        Paragraph("Sale Date", style_header),
        Paragraph("Days", style_header),
        Paragraph("Qty", style_header),
        Paragraph("Pur. Price", style_header),
        Paragraph("Sale Price", style_header),
        Paragraph("Gross Prof.", style_header),
        Paragraph("Int. Cost", style_header),
        Paragraph("Net Profit", style_header),
    ]
    
    table_data = [table_headers]
    for row in report_data['items']:
        pdate = row['purchase_date'].strftime("%Y-%m-%d") if isinstance(row['purchase_date'], datetime.date) else str(row['purchase_date'])
        sdate = row['sale_date'].strftime("%Y-%m-%d") if isinstance(row['sale_date'], datetime.date) else str(row['sale_date'])
        
        net_prof = row['net_profit']
        net_prof_str = f"{format_inr(net_prof)}"
        if net_prof < 0:
            net_style = ParagraphStyle('net_red', parent=style_cell, textColor=colors.HexColor('#ef4444'))
        else:
            net_style = ParagraphStyle('net_green', parent=style_cell, textColor=colors.HexColor('#8fd53b'))
            
        table_data.append([
            Paragraph(row['product_code'] or "N/A", style_cell),
            Paragraph(row['product_name'], style_cell),
            Paragraph(pdate, style_cell),
            Paragraph(sdate, style_cell),
            Paragraph(str(row['days']), style_cell),
            Paragraph(str(row['qty']), style_cell),
            Paragraph(f"{format_inr(row['purchase_price'])}", style_cell),
            Paragraph(f"{format_inr(row['sale_price'])}", style_cell),
            Paragraph(f"{format_inr(row['gross_profit'])}", style_cell),
            Paragraph(f"{format_inr(row['interest_cost'])}", style_cell),
            Paragraph(net_prof_str, net_style)
        ])
        
    table_data.append([
        Paragraph("<b>TOTALS</b>", style_cell_bold),
        Paragraph("", style_cell),
        Paragraph("", style_cell),
        Paragraph("", style_cell),
        Paragraph("", style_cell),
        Paragraph(str(sum(r['qty'] for r in report_data['items'])), style_cell_bold),
        Paragraph("", style_cell),
        Paragraph("", style_cell),
        Paragraph(f"{format_inr(report_data['total_gross_profit'])}", style_cell_bold),
        Paragraph(f"{format_inr(report_data['total_interest_cost'])}", style_cell_bold),
        Paragraph(f"{format_inr(report_data['total_net_profit'])}", style_cell_bold),
    ])
    
    col_widths = [45, 145, 55, 75, 35, 30, 60, 60, 80, 80, 105]
    
    items_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e1e38')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0,-1), (-1,-1), colors.HexColor('#f1f5f9')),
        ('LINEABOVE', (0,-1), (-1,-1), 1.5, colors.HexColor('#cbd5e1')),
    ]))
    
    story.append(items_table)
    story.append(Spacer(1, 20))
    
    def add_page_number(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_REGULAR, 8)
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawRightString(806, 20, f"Page {canvas.getPageNumber()}")
        canvas.drawString(36, 20, "Inventory & Accounting Management System - Confidential Report")
        canvas.restoreState()
        
    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)









def generate_purchase_order_pdf(po_data, file_path):
    """
    Generates a professional PDF Purchase Order document.
    po_data keys:
      - shop_name, shop_contact, shop_address, shop_gst
      - po_number, date, expected_date, status, notes
      - supplier_name, supplier_mobile, supplier_address, supplier_gst
      - items: list of dicts {"s_no", "product_code", "name", "brand_model", "qty", "unit", "rate", "total"}
      - total_items, total_qty, total_amount
    """
    doc = SimpleDocTemplate(
        file_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )
    
    styles = getSampleStyleSheet()
    
    style_shop_name = ParagraphStyle(
        'POSHopName',
        parent=styles['Heading1'],
        fontName=FONT_BOLD,
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#d97706')
    )
    
    style_title = ParagraphStyle(
        'POTitle',
        fontName=FONT_BOLD,
        fontSize=22,
        leading=26,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right
    )

    style_sub = ParagraphStyle(
        'POSubtext',
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#475569')
    )
    
    style_bold = ParagraphStyle(
        'POBold',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#1e293b')
    )

    style_box_header = ParagraphStyle(
        'POBoxHeader',
        fontName=FONT_BOLD,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#d97706')
    )
    
    style_th = ParagraphStyle(
        'POTh',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=11,
        textColor=colors.white,
        alignment=0
    )
    style_th_right = ParagraphStyle(
        'POThRight',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=11,
        textColor=colors.white,
        alignment=2
    )

    style_td = ParagraphStyle(
        'POTd',
        fontName=FONT_REGULAR,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#1e293b'),
        alignment=0
    )
    style_td_right = ParagraphStyle(
        'POTdRight',
        fontName=FONT_REGULAR,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#1e293b'),
        alignment=2
    )
    style_td_bold_right = ParagraphStyle(
        'POTdBoldRight',
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor('#0f172a'),
        alignment=2
    )

    story = []

    # 1. Header Grid
    left_info = [
        Paragraph(po_data.get('shop_name', 'I TECH MOBILES'), style_shop_name),
        Paragraph(po_data.get('shop_address', ''), style_sub),
        Paragraph(f"Phone: {po_data.get('shop_contact', 'N/A')}", style_sub),
        Paragraph(f"GSTIN: {po_data.get('shop_gst', 'N/A')}", style_sub)
    ]
    
    right_info = [
        Paragraph("PURCHASE ORDER", style_title),
        Spacer(1, 4),
        Paragraph(f"<b>PO Number:</b> {po_data.get('po_number', '')}", style_bold),
        Paragraph(f"<b>Order Date:</b> {po_data.get('date', '')}", style_sub),
        Paragraph(f"<b>Status:</b> {po_data.get('status', 'Pending')}", style_sub)
    ]
    
    header_table = Table([[left_info, right_info]], colWidths=[310, 230])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(header_table)
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#d97706'), spaceBefore=4, spaceAfter=12))

    # 2. Supplier Info & Order Details Table
    supp_details = [
        Paragraph("VENDOR / SUPPLIER DETAILS", style_box_header),
        Spacer(1, 3),
        Paragraph(f"<b>Name:</b> {po_data.get('supplier_name', 'N/A')}", style_bold),
        Paragraph(f"<b>Contact:</b> {po_data.get('supplier_mobile', 'N/A')}", style_sub),
        Paragraph(f"<b>Address:</b> {po_data.get('supplier_address', 'N/A') or 'N/A'}", style_sub),
        Paragraph(f"<b>GSTIN:</b> {po_data.get('supplier_gst', 'N/A') or 'N/A'}", style_sub)
    ]

    exp_date = po_data.get('expected_date') or 'Immediate / Earliest'
    notes_val = po_data.get('notes') or 'Urgent order for replenishment of low stock.'
    order_details = [
        Paragraph("ORDER & SHIPPING DETAILS", style_box_header),
        Spacer(1, 3),
        Paragraph(f"<b>Expected Delivery:</b> {exp_date}", style_sub),
        Paragraph(f"<b>Total Order Qty:</b> {po_data.get('total_qty', 0)} Units", style_sub),
        Paragraph(f"<b>Order Category:</b> Low Stock Replenishment", style_sub),
        Paragraph(f"<b>Notes / Remarks:</b> {notes_val}", style_sub)
    ]

    info_card_table = Table([[supp_details, order_details]], colWidths=[270, 270])
    info_card_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BACKGROUND', (0,0), (0,0), colors.HexColor('#fefce8')),
        ('BACKGROUND', (1,0), (1,0), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (0,0), 1, colors.HexColor('#fde68a')),
        ('BOX', (1,0), (1,0), 1, colors.HexColor('#e2e8f0')),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(info_card_table)
    story.append(Spacer(1, 14))

    # 3. Items Table
    table_data = [
        [
            Paragraph("S.N", style_th),
            Paragraph("Code", style_th),
            Paragraph("Item Description", style_th),
            Paragraph("Brand / Model", style_th),
            Paragraph("Qty", style_th_right),
            Paragraph("Unit", style_th),
            Paragraph("Est. Rate (₹)", style_th_right),
            Paragraph("Total (₹)", style_th_right)
        ]
    ]

    items = po_data.get('items', [])
    for idx, it in enumerate(items, 1):
        p_code = it.get('product_code', '-') or '-'
        p_name = it.get('name', 'Item')
        p_bm = it.get('brand_model', '-') or '-'
        qty = it.get('qty', 1)
        unit = it.get('unit', 'Pcs') or 'Pcs'
        rate = float(it.get('rate', 0.0) or 0.0)
        row_tot = float(it.get('total', qty * rate) or 0.0)

        table_data.append([
            Paragraph(str(idx), style_td),
            Paragraph(p_code, style_td),
            Paragraph(p_name, style_td),
            Paragraph(p_bm, style_td),
            Paragraph(str(qty), style_td_right),
            Paragraph(unit, style_td),
            Paragraph(f"{format_inr(rate)}", style_td_right),
            Paragraph(f"{format_inr(row_tot)}", style_td_right)
        ])

    # Total Row
    tot_amount = float(po_data.get('total_amount', 0.0) or 0.0)
    table_data.append([
        Paragraph("<b>Total</b>", style_td),
        Paragraph("", style_td),
        Paragraph(f"<b>{po_data.get('total_items', len(items))} Item(s) Ordered</b>", style_td),
        Paragraph("", style_td),
        Paragraph(f"<b>{po_data.get('total_qty', 0)}</b>", style_td_right),
        Paragraph("", style_td),
        Paragraph("<b>Estimated Total:</b>", style_td_right),
        Paragraph(f"<b>₹{format_inr(tot_amount)}</b>", style_td_bold_right)
    ])

    col_widths = [26, 50, 184, 80, 40, 36, 62, 62]
    items_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    
    t_style = [
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e293b')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ('LINEBELOW', (0,1), (-1,-2), 0.5, colors.HexColor('#e2e8f0')),
        ('BACKGROUND', (0,-1), (-1,-1), colors.HexColor('#f1f5f9')),
        ('LINEABOVE', (0,-1), (-1,-1), 1.2, colors.HexColor('#cbd5e1')),
    ]
    for r in range(1, len(items) + 1):
        if r % 2 == 0:
            t_style.append(('BACKGROUND', (0, r), (-1, r), colors.HexColor('#f8fafc')))

    items_table.setStyle(TableStyle(t_style))
    story.append(items_table)
    story.append(Spacer(1, 16))

    # 4. Terms and Signature Box
    terms = [
        Paragraph("<b>Terms & Instructions:</b>", style_bold),
        Paragraph("1. Please supply genuine, undamaged items along with delivery challan/invoice.", style_sub),
        Paragraph("2. In case of any price revision or unavailability, please notify us before dispatch.", style_sub),
        Paragraph("3. Payment will be settled as per agreed supplier terms upon receiving stock.", style_sub)
    ]
    
    sig = [
        Spacer(1, 25),
        HRFlowable(width="80%", thickness=1, color=colors.HexColor('#94a3b8'), spaceBefore=5, spaceAfter=3),
        Paragraph("Authorized Signatory / Shop Seal", style_sub)
    ]
    
    footer_table = Table([[terms, sig]], colWidths=[360, 180])
    footer_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('ALIGN', (1,0), (1,0), 'CENTER'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
    ]))
    story.append(footer_table)

    def add_page_number(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT_REGULAR, 8)
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawRightString(576, 20, f"Page {canvas.getPageNumber()}")
        canvas.drawString(36, 20, "Generated via Inventory & Accounting Management System")
        canvas.restoreState()

    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)



# ---------------------------------------------------------------------------
# Enterprise PDF Generators: 80mm Thermal POS, Quotation/Challan, Barcodes, Financial Statements
# ---------------------------------------------------------------------------

def generate_thermal_sales_pdf(invoice_data, items_data, shop_info, output_path):
    """Generate an 80mm Thermal POS receipt PDF."""
    import os
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    width = 80 * mm
    est_height = max(160 * mm, (115 + len(items_data) * 14) * mm)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=(width, est_height),
        leftMargin=4 * mm,
        rightMargin=4 * mm,
        topMargin=5 * mm,
        bottomMargin=5 * mm,
    )

    s_title = ParagraphStyle("th_title", fontName=FONT_BOLD, fontSize=11, leading=13, alignment=TA_CENTER)
    s_center = ParagraphStyle("th_center", fontName=FONT_REGULAR, fontSize=7.5, leading=9.5, alignment=TA_CENTER)
    s_bold = ParagraphStyle("th_bold", fontName=FONT_BOLD, fontSize=8, leading=10, alignment=TA_LEFT)
    s_reg = ParagraphStyle("th_reg", fontName=FONT_REGULAR, fontSize=7.5, leading=9.5, alignment=TA_LEFT)
    s_right = ParagraphStyle("th_right", fontName=FONT_REGULAR, fontSize=7.5, leading=9.5, alignment=TA_RIGHT)
    s_right_b = ParagraphStyle("th_right_b", fontName=FONT_BOLD, fontSize=8.5, leading=10.5, alignment=TA_RIGHT)

    story = []
    shop_name = (shop_info or {}).get("shop_name", "Shop")
    story.append(Paragraph(_esc(shop_name), s_title))
    if (shop_info or {}).get("address"):
        story.append(Paragraph(_esc(shop_info["address"]), s_center))
    if (shop_info or {}).get("phone"):
        story.append(Paragraph(f"Ph: {_esc(shop_info['phone'])}", s_center))
    if (shop_info or {}).get("gstin"):
        story.append(Paragraph(f"GSTIN: {_esc(shop_info['gstin'])}", s_center))

    story.append(Spacer(1, 2 * mm))
    title_lbl = "TAX INVOICE (POS)" if invoice_data.get("gst_enabled") else "RETAIL RECEIPT"
    story.append(Paragraph(title_lbl, s_title))
    story.append(HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceBefore=2, spaceAfter=2))

    story.append(Paragraph(f"Bill No: <b>{_esc(invoice_data.get('invoice_no', ''))}</b>", s_reg))
    story.append(Paragraph(f"Date: {_esc(invoice_data.get('date', ''))}", s_reg))
    story.append(Paragraph(f"Customer: {_esc(invoice_data.get('customer_name', 'Walk-in Cash'))}", s_reg))
    if invoice_data.get("customer_phone"):
        story.append(Paragraph(f"Mobile: {_esc(invoice_data['customer_phone'])}", s_reg))
    story.append(HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceBefore=2, spaceAfter=2))

    col_w = [34 * mm, 9 * mm, 13 * mm, 16 * mm]
    tbl_data = [[
        Paragraph("<b>Item</b>", s_reg),
        Paragraph("<b>Qty</b>", s_right),
        Paragraph("<b>Rate</b>", s_right),
        Paragraph("<b>Amt</b>", s_right),
    ]]
    for it in items_data:
        name = _esc(it.get("product_name", ""))
        sn = _esc(it.get("serial_no") or "")
        if sn:
            name = f"{name}<br/><font size='6.5'>SN: {sn}</font>"
        qty = float(it.get("quantity", 0) or 0)
        rate = float(it.get("unit_price", 0) or 0)
        tot = float(it.get("total_price", 0) or 0)
        tbl_data.append([
            Paragraph(name, s_reg),
            Paragraph(f"{qty:g}", s_right),
            Paragraph(format_inr(rate), s_right),
            Paragraph(format_inr(tot), s_right),
        ])

    tbl = Table(tbl_data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
    ]))
    story.append(tbl)
    story.append(HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceBefore=2, spaceAfter=2))

    sum_rows = []
    if invoice_data.get("gst_enabled"):
        sum_rows.append([Paragraph("Taxable Value", s_reg), Paragraph(format_inr(invoice_data.get("taxable_amount", 0)), s_right)])
        if float(invoice_data.get("total_igst", 0) or 0) > 0:
            sum_rows.append([Paragraph("IGST", s_reg), Paragraph(format_inr(invoice_data.get("total_igst", 0)), s_right)])
        else:
            sum_rows.append([Paragraph("CGST", s_reg), Paragraph(format_inr(invoice_data.get("total_cgst", 0)), s_right)])
            sum_rows.append([Paragraph("SGST", s_reg), Paragraph(format_inr(invoice_data.get("total_sgst", 0)), s_right)])
    disc = float(invoice_data.get("discount", 0) or 0)
    if disc > 0:
        sum_rows.append([Paragraph("Discount", s_reg), Paragraph(f"-{format_inr(disc)}", s_right)])
    ro = float(invoice_data.get("round_off", 0) or 0)
    if abs(ro) >= 0.005:
        sum_rows.append([Paragraph("Round Off", s_reg), Paragraph(f"{ro:+.2f}", s_right)])

    sum_rows.append([Paragraph("GRAND TOTAL", s_bold), Paragraph(f"Rs. {format_inr(invoice_data.get('total_amount', 0))}", s_right_b)])
    sum_rows.append([Paragraph("Paid", s_reg), Paragraph(f"Rs. {format_inr(invoice_data.get('paid_amount', 0))}", s_right)])
    bal = float(invoice_data.get("balance", 0) or 0)
    if bal > 0.005:
        sum_rows.append([Paragraph("Balance Due", s_bold), Paragraph(f"Rs. {format_inr(bal)}", s_right_b)])

    stbl = Table(sum_rows, colWidths=[38 * mm, 34 * mm])
    stbl.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    story.append(stbl)
    story.append(HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceBefore=3, spaceAfter=3))
    story.append(Paragraph("Thank you for your business!", s_center))

    doc.build(story)


def generate_quotation_pdf(doc_data, items_data, shop_info, output_path):
    """Generate an A4 Quotation / Proforma Invoice / Delivery Challan PDF."""
    import os
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    doc = SimpleDocTemplate(output_path, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    s_h1 = ParagraphStyle("qh1", fontName=FONT_BOLD, fontSize=15, leading=18, textColor=colors.HexColor("#0f172a"))
    s_h2 = ParagraphStyle("qh2", fontName=FONT_BOLD, fontSize=12, leading=15, alignment=TA_RIGHT, textColor=colors.HexColor("#1e40af"))
    s_lbl = ParagraphStyle("qlbl", fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=colors.HexColor("#334155"))
    s_txt = ParagraphStyle("qtxt", fontName=FONT_REGULAR, fontSize=8.5, leading=11, textColor=colors.HexColor("#0f172a"))
    s_r = ParagraphStyle("qr", fontName=FONT_REGULAR, fontSize=8.5, leading=11, alignment=TA_RIGHT)
    s_rb = ParagraphStyle("qrb", fontName=FONT_BOLD, fontSize=9, leading=12, alignment=TA_RIGHT)

    doc_type = (doc_data.get("doc_type") or "QUOTATION").upper()
    story = []

    shop_lines = f"<b>{_esc((shop_info or {}).get('shop_name', 'Shop'))}</b><br/>{_esc((shop_info or {}).get('address', ''))}"
    if (shop_info or {}).get("phone"):
        shop_lines += f"<br/>Phone: {_esc(shop_info['phone'])}"
    if (shop_info or {}).get("gstin"):
        shop_lines += f"<br/>GSTIN: {_esc(shop_info['gstin'])}"

    meta_lines = (
        f"<b>No:</b> {_esc(doc_data.get('quotation_no', ''))}<br/>"
        f"<b>Date:</b> {_esc(doc_data.get('date', ''))}<br/>"
        f"<b>Valid Until:</b> {_esc(doc_data.get('valid_until', '-'))}<br/>"
        f"<b>Status:</b> {_esc(doc_data.get('status', 'Open'))}"
    )

    hdr = Table([[Paragraph(shop_lines, s_txt), Paragraph(f"<b>{_esc(doc_type)}</b><br/>{meta_lines}", s_h2)]], colWidths=[105 * mm, 77 * mm])
    hdr.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story.append(hdr)

    cust_box = Table([[
        Paragraph(f"<b>To / Party:</b><br/>{_esc(doc_data.get('customer_name', ''))}<br/>Ph: {_esc(doc_data.get('customer_phone', '-'))}", s_txt),
        Paragraph(f"<b>Notes / Terms:</b><br/>{_esc(doc_data.get('notes', '') or 'Standard terms & conditions apply.')}", s_txt),
    ]], colWidths=[91 * mm, 91 * mm])
    cust_box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#cbd5e1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(cust_box)
    story.append(Spacer(1, 5 * mm))

    tbl_data = [[
        Paragraph("<b>#</b>", s_lbl),
        Paragraph("<b>Description</b>", s_lbl),
        Paragraph("<b>HSN</b>", s_lbl),
        Paragraph("<b>Qty</b>", s_r),
        Paragraph("<b>Rate</b>", s_r),
        Paragraph("<b>GST%</b>", s_r),
        Paragraph("<b>Amount</b>", s_r),
    ]]
    for idx, it in enumerate(items_data, 1):
        tbl_data.append([
            Paragraph(str(idx), s_txt),
            Paragraph(_esc(it.get("product_name", "")), s_txt),
            Paragraph(_esc(it.get("hsn_code", "") or "-"), s_txt),
            Paragraph(f"{float(it.get('quantity', 0) or 0):g} {it.get('unit', '')}".strip(), s_r),
            Paragraph(format_inr(it.get("unit_price", 0)), s_r),
            Paragraph(f"{float(it.get('gst_rate', 0) or 0):g}%", s_r),
            Paragraph(format_inr(it.get("total_price", 0)), s_r),
        ])

    tbl = Table(tbl_data, colWidths=[10 * mm, 70 * mm, 20 * mm, 22 * mm, 22 * mm, 14 * mm, 24 * mm], repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 4 * mm))

    sum_tbl = Table([
        [Paragraph("", s_txt), Paragraph("Taxable Amount:", s_r), Paragraph(f"Rs. {format_inr(doc_data.get('taxable_amount', 0))}", s_r)],
        [Paragraph("", s_txt), Paragraph("Total GST:", s_r), Paragraph(f"Rs. {format_inr(doc_data.get('total_gst', 0))}", s_r)],
        [Paragraph("", s_txt), Paragraph("Discount:", s_r), Paragraph(f"Rs. {format_inr(doc_data.get('discount', 0))}", s_r)],
        [Paragraph("", s_txt), Paragraph("<b>Grand Total:</b>", s_rb), Paragraph(f"<b>Rs. {format_inr(doc_data.get('total_amount', 0))}</b>", s_rb)],
    ], colWidths=[100 * mm, 42 * mm, 40 * mm])
    sum_tbl.setStyle(TableStyle([("PADDING", (0, 0), (-1, -1), 3), ("LINEABOVE", (1, 3), (2, 3), 0.8, colors.HexColor("#0f172a"))]))
    story.append(sum_tbl)
    story.append(Spacer(1, 14 * mm))
    story.append(Paragraph(f"For {_esc((shop_info or {}).get('shop_name', 'Authorized Signatory'))}", ParagraphStyle("qsig", fontName=FONT_BOLD, fontSize=9, alignment=TA_RIGHT)))

    doc.build(story)


def generate_barcode_labels_pdf(items_data, shop_info, output_path):
    """Generate an A4 sheet of Code128 product barcode labels (3 cols x 8 rows per page)."""
    import os
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.graphics.barcode import code128

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    doc = SimpleDocTemplate(output_path, pagesize=A4, leftMargin=8 * mm, rightMargin=8 * mm, topMargin=10 * mm, bottomMargin=10 * mm)
    s_shop = ParagraphStyle("bc_s", fontName=FONT_BOLD, fontSize=7, leading=8.5, alignment=TA_CENTER)
    s_name = ParagraphStyle("bc_n", fontName=FONT_REGULAR, fontSize=7.5, leading=9, alignment=TA_CENTER)
    s_price = ParagraphStyle("bc_p", fontName=FONT_BOLD, fontSize=8.5, leading=10, alignment=TA_CENTER)

    labels = []
    shop_name = (shop_info or {}).get("shop_name", "")
    for it in items_data:
        qty = max(1, int(float(it.get("qty", 1) or 1)))
        code_val = str(it.get("code") or it.get("id") or "000001").strip()
        pname = str(it.get("name", ""))[:32]
        price = float(it.get("price", 0) or 0)
        for _ in range(qty):
            bc = code128.Code128(code_val, barHeight=9 * mm, barWidth=0.75)
            cell_tbl = Table([
                [Paragraph(_esc(shop_name[:28]), s_shop)],
                [Paragraph(_esc(pname), s_name)],
                [bc],
                [Paragraph(f"{_esc(code_val)}  |  MRP: Rs. {format_inr(price)}", s_price)],
            ], colWidths=[60 * mm])
            cell_tbl.setStyle(TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ]))
            labels.append(cell_tbl)

    if not labels:
        labels.append(Paragraph("No barcode labels selected", s_name))

    rows = []
    for i in range(0, len(labels), 3):
        chunk = labels[i:i + 3]
        while len(chunk) < 3:
            chunk.append("")
        rows.append(chunk)

    sheet = Table(rows, colWidths=[64 * mm, 64 * mm, 64 * mm])
    sheet.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    doc.build([sheet])


def generate_financial_statement_pdf(title, subtitle, headers, rows, shop_info, output_path, summary_lines=None):
    """Generate a formatted A4 financial statement PDF (Trial Balance, P&L, Balance Sheet, Ageing, Audit Log)."""
    import os
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    page_sz = landscape(A4) if len(headers) >= 6 else A4
    doc = SimpleDocTemplate(output_path, pagesize=page_sz, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm)

    s_title = ParagraphStyle("fs_t", fontName=FONT_BOLD, fontSize=14, leading=17, textColor=colors.HexColor("#0f172a"))
    s_sub = ParagraphStyle("fs_s", fontName=FONT_REGULAR, fontSize=9, leading=12, textColor=colors.HexColor("#475569"))
    s_hdr = ParagraphStyle("fs_h", fontName=FONT_BOLD, fontSize=8.5, leading=10.5, textColor=colors.white)
    s_cell = ParagraphStyle("fs_c", fontName=FONT_REGULAR, fontSize=8, leading=10, textColor=colors.HexColor("#0f172a"))

    story = [
        Paragraph(f"{_esc((shop_info or {}).get('shop_name', 'Shop'))} — {_esc(title)}", s_title),
        Paragraph(_esc(subtitle or ""), s_sub),
        Spacer(1, 4 * mm),
    ]

    tbl_data = [[Paragraph(_esc(h), s_hdr) for h in headers]]
    for r in rows:
        tbl_data.append([Paragraph(_esc(c if c is not None else ""), s_cell) for c in r])

    avail_w = page_sz[0] - 24 * mm
    col_w = [avail_w / max(1, len(headers))] * max(1, len(headers))
    tbl = Table(tbl_data, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tbl)

    if summary_lines:
        story.append(Spacer(1, 4 * mm))
        for line in summary_lines:
            story.append(Paragraph(f"<b>{_esc(line)}</b>", s_cell))

    doc.build(story)
