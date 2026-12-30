"""
Generate PDF for Purchase Orders
"""
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
from io import BytesIO
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape


def generate_po_pdf(po):
    """
    Generate a PDF for a Purchase Order.
    Returns bytes of the PDF.
    
    PDF includes:
    - PO Header (number, date, provider)
    - Items table (SKU, Product, Quantity to Order)
    - Excludes pricing information
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=0.5*inch, bottomMargin=0.5*inch)
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=18,
        textColor=colors.HexColor('#1f4788'),
        spaceAfter=12,
        alignment=TA_CENTER
    )
    
    heading_style = ParagraphStyle(
        'CustomHeading',
        parent=styles['Heading2'],
        fontSize=12,
        textColor=colors.HexColor('#333333'),
        spaceAfter=6,
        spaceBefore=6
    )
    
    normal_style = ParagraphStyle(
        'Normal',
        parent=styles['Normal'],
        fontSize=10,
        spaceAfter=4
    )
    
    # Build document content
    content = []

    from im.models import StoreProfile
    try:
        profile = StoreProfile.load()
    except Exception:
        profile = None
    store_name = ((profile.name if profile else '') or 'Ferretería León').strip()
    store_address = (profile.address if profile else '').strip()
    store_phone = (profile.phone if profile else '').strip()
    address_style = ParagraphStyle(
        'StoreAddress',
        parent=styles['Normal'],
        fontSize=9,
        alignment=TA_CENTER,
        textColor=colors.grey,
        spaceAfter=2,
    )

    # Title
    content.append(Paragraph(xml_escape(store_name), title_style))
    if store_address:
        content.append(Paragraph(xml_escape(store_address).replace('\n', '<br/>'), address_style))
    if store_phone:
        content.append(Paragraph('Tel: ' + xml_escape(store_phone), address_style))
    content.append(Spacer(1, 0.1*inch))
    content.append(Paragraph("ORDEN DE COMPRA", heading_style))
    content.append(Spacer(1, 0.2*inch))
    
    # Header information
    header_data = [
        [Paragraph(f"<b>Número de orden:</b> {po.po_number}", normal_style), 
         Paragraph(f"<b>Estado:</b> {po.get_status_display()}", normal_style)],
        [Paragraph(f"<b>Proveedor:</b> {po.provider.name}", normal_style), 
         Paragraph(f"<b>Creada:</b> {po.created_date.strftime('%Y-%m-%d')}", normal_style)],
        [Paragraph(f"<b>Teléfono:</b> {po.provider.phoneNumber}", normal_style), 
         Paragraph(f"<b>Productos:</b> {po.items.count()}", normal_style)],
    ]
    
    header_table = Table(header_data, colWidths=[3.5*inch, 3.5*inch])
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f0f0f0')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    content.append(header_table)
    content.append(Spacer(1, 0.2*inch))
    
    # Items table
    content.append(Paragraph("PRODUCTOS DE LA ORDEN", heading_style))
    
    desc_style = ParagraphStyle(
        'Desc',
        parent=styles['Normal'],
        fontSize=8,
        leading=10,
        spaceAfter=0,
        spaceBefore=0,
    )

    items_data = [
        ['SKU', 'Descripción del producto', 'Unidad', 'Cant.'],
        ['', '', 'Empaque', 'a pedir'],
    ]
    
    def _sort_key(pv1):
        try:
            return (0, int(str(pv1)))
        except (ValueError, TypeError):
            return (1, str(pv1 or ''))

    for po_item in po.items.all():
        pv1 = po_item.product.get_pv1(po.provider) if po_item.product else ''
        unidad_empaque = po_item.product.get_unidad_empaque(po.provider) if po_item.product else 1
        qty = str(int(po_item.ordered_quantity / unidad_empaque)) if unidad_empaque > 1 else str(po_item.ordered_quantity)
        items_data.append([
            str(pv1) if pv1 else '',
            Paragraph(str(po_item.product.compose_name), desc_style),
            str(unidad_empaque),
            qty
        ])
    
    # Sort by SKU/pv1 (skip 2 header rows)
    items_data[2:] = sorted(items_data[2:], key=lambda x: _sort_key(x[0]))
    
    items_table = Table(items_data, colWidths=[1.1*inch, 4.8*inch, 0.8*inch, 0.8*inch])
    items_table.setStyle(TableStyle([
        # Header background spans 2 rows
        ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#1f4788')),
        ('TEXTCOLOR', (0, 0), (-1, 1), colors.whitesmoke),
        ('FONTNAME', (0, 0), (-1, 1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 1), 9),
        # Merge SKU and Description across 2 header rows
        ('SPAN', (0, 0), (0, 1)),
        ('SPAN', (1, 0), (1, 1)),
        # Data rows
        ('BACKGROUND', (0, 2), (-1, -1), colors.HexColor('#f9f9f9')),
        ('GRID', (0, 0), (-1, -1), 1, colors.HexColor('#cccccc')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        # Center all columns except description
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (2, 0), (-1, -1), 'CENTER'),
        # Description left-aligned
        ('ALIGN', (1, 0), (1, -1), 'LEFT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('FONTSIZE', (0, 2), (-1, -1), 9),
        # Smaller font for description column
        ('FONTSIZE', (1, 2), (1, -1), 8),
    ]))
    content.append(items_table)
    content.append(Spacer(1, 0.2*inch))
    
    # Footer
    footer_text = Paragraph(
        f"<i>Generado el {datetime.now().strftime('%Y-%m-%d %H:%M')} - Esta es una confirmación automática de orden</i>",
        ParagraphStyle('Footer', parent=styles['Normal'], fontSize=9, textColor=colors.grey, alignment=TA_CENTER)
    )
    content.append(footer_text)
    
    # Build PDF
    doc.build(content)
    buffer.seek(0)
    return buffer.getvalue()
