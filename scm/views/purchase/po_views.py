"""
Purchase Order creation and management views.
Provides simple UI for creating, managing, and receiving purchase orders.
"""
import logging

logger = logging.getLogger(__name__)

from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Q
from django.db import transaction
from scm.models import Provider, PurchaseOrder, PurchaseOrderItem
from im.models import Product, DemandForecast, ProductProvider, InventoryUnit, TransferOrder
from scm.po_operations import (
    create_po_from_manual,
    create_po_from_forecast,
    approve_purchase_order,
    send_purchase_order,
    receive_purchase_order,
    update_received_quantity,
    update_received_cost,
    complete_purchase_order,
)
from scm.po_pdf import generate_po_pdf
from scm.po_whatsapp import send_po_via_whatsapp


def _barcode_sort_key(barcode):
    """Sort barcodes numerically when possible, lexicographically otherwise."""
    try:
        return (0, int(str(barcode)))
    except (ValueError, TypeError):
        return (1, str(barcode or ''))


def _calc_soni_line(qty, price, discount, has_iva):
    """Calculate a SONI note line using 16% IVA SAT rounding.

    Precio is IVA-inclusive. Base unit price is rounded to 2 decimals,
    discount % is applied to the base, then IVA 16% is added.
    Returned values: subtotal (sin IVA), iva, importe (con IVA), cost_unit (base).
    """
    qty_dec = Decimal(str(qty or 0))
    price_dec = Decimal(str(price or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    disc_dec = Decimal(str(discount or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if disc_dec < 0:
        disc_dec = Decimal('0.00')
    if disc_dec > 100:
        disc_dec = Decimal('100.00')
    base_unit = (price_dec / Decimal('1.16')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if has_iva else price_dec
    discounted_unit = base_unit * (Decimal('1') - disc_dec / Decimal('100'))
    subtotal = (qty_dec * discounted_unit).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    iva = (subtotal * Decimal('0.16')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if has_iva else Decimal('0.00')
    importe = (subtotal + iva).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    cost_unit = (subtotal / qty_dec) if qty_dec > 0 else Decimal('0')
    return {
        'price': price_dec,
        'discount': disc_dec,
        'base_unit': base_unit,
        'subtotal': subtotal,
        'iva': iva,
        'importe': importe,
        'cost_unit': cost_unit,
    }


def po_create(request):
    """Initial PO creation page - select provider and method"""
    providers = Provider.objects.all()
    context = {
        'title': 'Hacer pedido',
        'providers': providers,
    }
    return render(request, 'purchase/po/create.html', context)


def po_select_provider(request):
    """AJAX endpoint to get provider and prepare items list"""
    if request.method == 'GET':
        provider_id = request.GET.get('provider_id')
        method = request.GET.get('method')  # 'manual' or 'auto'
        
        if not provider_id or not method:
            return JsonResponse({'error': 'Faltan parámetros'}, status=400)
        
        provider = get_object_or_404(Provider, id=provider_id)
        
        # Get products that have a ProductProvider entry for this provider
        from im.models import ProductProvider
        product_ids = ProductProvider.objects.filter(provider=provider).values_list('product_id', flat=True)
        products = Product.objects.filter(id__in=product_ids, active=True)
        
        # Filter by stock needed (faltante1 != 0 and != 'no')
        items = []
        seen_groups = set()
        for p in products:
            # Skip if this product's group was already handled
            if p.group and p.group.id in seen_groups:
                continue
            faltante = getattr(p, 'faltante1', 0)
            if faltante and faltante != 'no' and faltante != 0:
                if p.group:
                    seen_groups.add(p.group.id)
                pp_unidad = p.get_unidad_empaque(provider)
                quantity_needed = int(faltante) * pp_unidad
                provider_per_piece = float(p.get_provider_cost(provider))
                items.append({
                    'id': p.id,
                    'name': p.name,
                    'compose_name': p.compose_name,
                    'sku': p.get_pv1(provider),
                    'barcode': p.barcode,
                    'available_stock': p.stock_ready_to_sale,
                    'group_stock': sum(m.stock_ready_to_sale for m in p.group.products.all()) if p.group else None,
                    'costo': provider_per_piece,
                    'quantity_needed': quantity_needed,
                    'packaging_unit': pp_unidad,
                })
        
        return JsonResponse({
            'provider_id': provider.id,
            'provider_name': provider.name,
            'method': method,
            'items': sorted(items, key=lambda x: _barcode_sort_key(x.get('sku', ''))),
        })
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


def po_items_list(request, provider_id):
    """Display items needing order with editable quantities"""
    provider = get_object_or_404(Provider, id=provider_id)
    method = request.GET.get('method', 'manual')
    
    # Get products that have a ProductProvider entry for this provider
    from im.models import ProductProvider
    product_ids = ProductProvider.objects.filter(provider=provider).values_list('product_id', flat=True)
    products = Product.objects.filter(id__in=product_ids, active=True)
    
    # Prepare items data
    items_data = []
    
    if method == 'auto':
        # Auto method: Show all products with DemandForecast using EOQ
        for p in products:
            try:
                forecast = DemandForecast.objects.get(product=p)
                quantity = int(forecast.eoq or 10)  # Default to 10 if EOQ not set
                cost_per_unit = p.get_provider_cost(provider)
                
                unit_sin_iva = cost_per_unit / Decimal('1.16')
                items_data.append({
                    'product': p,
                    'pv1': p.get_pv1(provider),
                    'quantity_needed': quantity,
                    'quantity': quantity,
                    'cost_per_unit': cost_per_unit,
                    'unit_sin_iva': unit_sin_iva,
                    'iva_amount': cost_per_unit - unit_sin_iva,
                    'total': quantity * cost_per_unit,
                })
            except DemandForecast.DoesNotExist:
                # Skip products without forecasts
                pass
    else:
        # Manual method: Show products with faltante > 0 (user can add more manually)
        import math
        seen_groups = set()
        for p in products:
            if p.group and p.group.id in seen_groups:
                continue
            faltante = getattr(p, 'faltante1', 0)
            if faltante and faltante != 'no' and faltante != 0:
                if p.group:
                    seen_groups.add(p.group.id)
                pp_unidad = p.get_unidad_empaque(provider)
                pieces_needed = int(faltante)
                package_qty = math.ceil(pieces_needed / pp_unidad)
                cost_per_piece = p.get_provider_cost(provider)
                cost_per_package = cost_per_piece * pp_unidad

                unit_sin_iva = cost_per_package / Decimal('1.16')
                items_data.append({
                    'product': p,
                    'pv1': p.get_pv1(provider),
                    'quantity_needed': pieces_needed,
                    'quantity': package_qty,
                    'cost_per_unit': cost_per_package,
                    'unit_sin_iva': unit_sin_iva,
                    'iva_amount': cost_per_package - unit_sin_iva,
                    'unidad_empaque': pp_unidad,
                    'total': package_qty * cost_per_package,
                    'group_stock': sum(m.stock_ready_to_sale for m in p.group.products.all()) if p.group else None,
                    'group_min': p.group.stockMin if p.group else None,
                    'group_max': p.group.stockMax if p.group else None,
                })
    
    items_data.sort(key=lambda x: _barcode_sort_key(x['pv1']))

    context = {
        'title': f'Orden de compra para {provider.name} ({method.upper()})',
        'provider': provider,
        'method': method,
        'items': items_data,
        'cart_total': sum(item['total'] for item in items_data),
    }
    
    return render(request, 'purchase/po/items.html', context)


def po_search_product(request):
    """AJAX: search products from a provider by barcode or name"""
    provider_id = request.GET.get('provider_id')
    q = request.GET.get('q', '').strip()
    if not provider_id or not q:
        return JsonResponse({'results': []})
    from im.models import ProductProvider
    products = Product.objects.filter(
        provider_pairs__provider_id=provider_id,
        active=True,
    ).filter(
        Q(barcode__icontains=q) | Q(name__icontains=q)
    ).order_by('barcode')[:20]
    results = []
    for p in products:
        pp = ProductProvider.objects.filter(provider_id=provider_id, product=p).first()
        results.append({
            'id': p.id,
            'barcode': p.barcode,
            'pv1': pp.pv1 if pp else '',
            'name': p.name,
            'compose_name': p.compose_name,
            'cost': float(p.get_provider_cost(provider_id)),
            'unidad_empaque': int(p.get_unidad_empaque(provider_id) or 1),
        })
    return JsonResponse({'results': results})


def po_submit(request):
    """Process PO submission"""
    if request.method != 'POST':
        return redirect('scm:po_create')
    
    provider_id = request.POST.get('provider_id')
    method = request.POST.get('method')
    
    if not provider_id or not method:
        messages.error(request, 'Parámetros inválidos')
        return redirect('scm:po_create')
    
    provider = get_object_or_404(Provider, id=provider_id)
    
    try:
        if method == 'auto':
            # Create auto PO from forecast
            po = create_po_from_forecast(provider, created_by=str(request.user))
        else:
            # Create manual PO from form data
            items_data = []
            # Parse POST data for items
            product_ids = request.POST.getlist('product_id')
            quantities = request.POST.getlist('quantity')
            costs = request.POST.getlist('cost')
            
            has_iva = request.POST.get('has_iva') == '1'
            for product_id, qty, cost in zip(product_ids, quantities, costs):
                if qty and int(qty) > 0:
                    product = Product.objects.get(id=product_id)
                    pp_unidad = product.get_unidad_empaque(provider)
                    actual_qty = int(qty) * pp_unidad
                    cost_per_piece = Decimal(str(cost or 0)) / pp_unidad
                    items_data.append({
                        'product_id': product_id,
                        'quantity': actual_qty,
                        'cost_per_unit': cost_per_piece,
                    })
            
            if not items_data:
                messages.warning(request, 'No se seleccionaron productos')
                return redirect(f'scm:po_items_list', provider_id=provider_id)
            
            po = create_po_from_manual(provider, items_data, created_by=str(request.user))
            po.has_iva = has_iva
            po.save(update_fields=['has_iva'])
        
        # Approve the PO immediately
        approve_purchase_order(po, approved_by=str(request.user))
        
        # Count created inventory units
        from im.models import InventoryUnit
        units_count = InventoryUnit.objects.filter(purchase_order=po).count()
        
        messages.success(request, f'Orden de compra {po.po_number} creada con {po.items.count()} productos y {units_count} unidades de inventario listas para envío.')
        return redirect('scm:po_placed_orders')
        
    except Exception as e:
        messages.error(request, f'Error al crear la orden: {str(e)}')
        return redirect('scm:po_create')


def po_placed_orders(request):
    """Display list of approved/sent/received/completed purchase orders with optional date and status filtering"""
    from datetime import datetime, timedelta
    from django.utils import timezone
    
    pos = PurchaseOrder.objects.filter(
        status__in=['approved', 'sent', 'received', 'completed']
    ).order_by('-created_date')
    
    # Get status filter parameter
    status_filter = request.GET.get('status', '')
    if status_filter in ['approved', 'sent', 'received', 'completed']:
        pos = pos.filter(status=status_filter)
    
    # Get date filter parameters - default to today
    today = timezone.localtime(timezone.now()).date()
    date_from = request.GET.get('date_from', today.strftime('%Y-%m-%d'))
    date_to = request.GET.get('date_to', today.strftime('%Y-%m-%d'))
    
    if date_from:
        try:
            from_date = datetime.strptime(date_from, '%Y-%m-%d').date()
            pos = pos.filter(created_date__date__gte=from_date)
        except ValueError:
            pass
    
    if date_to:
        try:
            to_date = datetime.strptime(date_to, '%Y-%m-%d').date()
            # Add 1 day to include the entire end date
            to_date = to_date + timedelta(days=1)
            pos = pos.filter(created_date__date__lt=to_date)
        except ValueError:
            pass
    
    # Annotate IVA breakdown for each PO
    from decimal import Decimal
    for po in pos:
        if po.has_iva:
            po.iva_received = (po.total_received_cost * Decimal('0.16')).quantize(Decimal('0.01'))
            po.invoice_total = (po.total_received_cost + po.iva_received).quantize(Decimal('0.01'))
        else:
            po.iva_received = Decimal('0')
            po.invoice_total = po.total_received_cost

    # Transfer orders between instances (shown alongside purchase orders)
    transfer_orders = TransferOrder.objects.filter(status='completed').order_by('-date_created')
    if status_filter and status_filter != 'completed':
        transfer_orders = transfer_orders.none()
    if date_from:
        try:
            from_date_t = datetime.strptime(date_from, '%Y-%m-%d').date()
            transfer_orders = transfer_orders.filter(date_created__date__gte=from_date_t)
        except ValueError:
            pass
    if date_to:
        try:
            to_date_t = datetime.strptime(date_to, '%Y-%m-%d').date() + timedelta(days=1)
            transfer_orders = transfer_orders.filter(date_created__date__lt=to_date_t)
        except ValueError:
            pass

    context = {
        'title': 'Pedidos hechos',
        'purchase_orders': pos,
        'transfer_orders': transfer_orders,
        'date_from': date_from,
        'date_to': date_to,
        'status_filter': status_filter,
    }
    
    return render(request, 'purchase/po/placed.html', context)


def transfer_order_detail_json(request, order_id):
    """Detail payload for a transfer order (outgoing or incoming)."""
    order = get_object_or_404(TransferOrder, id=order_id)
    report = order.report or {}
    lines = report.get('lines') or []
    if not lines:
        lines = [{
            'barcode': item.barcode,
            'name': item.product_name,
            'target_product_name': item.target_product_name,
            'quantity': item.quantity,
            'cost': float(item.cost or 0),
            'status': item.status,
            'reason': item.reason,
            'line_total': float(item.line_total or 0),
        } for item in order.items.all()]
    if order.direction == 'incoming':
        direction_label = 'ENTRANTE'
        counterpart = order.source_name or order.source_instance or '-'
    else:
        direction_label = 'SALIENTE'
        counterpart = order.target_name or order.target_instance or '-'
    source_profile = report.get('source_profile') or {
        'id': order.source_instance or '-',
        'name': order.source_name or '-',
        'address': '',
        'admin_name': '',
        'phone': '',
    }
    target_profile = report.get('target_profile') or {
        'id': order.target_instance or '-',
        'name': order.target_name or '-',
        'address': '',
        'admin_name': '',
        'phone': '',
    }
    return JsonResponse({
        'id': order.id,
        'uuid': str(order.uuid),
        'direction': order.direction,
        'direction_label': direction_label,
        'source': order.source_name or order.source_instance or '-',
        'source_instance': order.source_instance or '-',
        'target': order.target_name or order.target_instance or '-',
        'target_instance': order.target_instance or '-',
        'counterpart': counterpart,
        'status': order.get_status_display(),
        'date': timezone.localtime(order.date_created).strftime('%b %d, %Y %H:%M'),
        'created_by': order.created_by or '-',
        'total_items': order.total_items,
        'total_units': order.total_units,
        'total_cost': float(order.total_cost or 0),
        'transferred_lines': report.get('transferred_lines', order.total_items),
        'skipped_lines': report.get('skipped_lines', 0),
        'source_profile': source_profile,
        'target_profile': target_profile,
        'lines': lines,
    })


@csrf_exempt
def po_detail_json(request, po_id):
    po = get_object_or_404(PurchaseOrder, id=po_id)
    items = []
    for item in po.items.all():
        items.append({
            'name': item.product.compose_name if item.product else 'Producto eliminado',
            'ordered_qty': item.ordered_quantity,
            'received_qty': item.received_quantity,
            'cost': float(item.ordered_cost_per_unit),
            'ordered_total': float(item.ordered_total),
        })
    iva_received = float(po.total_received_cost * Decimal('0.16')) if po.has_iva else 0
    invoice_total = float(po.total_received_cost) + iva_received
    return JsonResponse({
        'po_number': po.po_number,
        'provider': po.provider.name,
        'status': po.get_status_display(),
        'date': po.created_date.strftime('%b %d, %Y'),
        'created_by': po.created_by or '-',
        'order_type': po.get_order_type_display() or '-',
        'tracking': po.tracking_reference or '-',
        'has_iva': po.has_iva,
        'total_ordered': float(po.total_ordered_cost),
        'total_received': float(po.total_received_cost),
        'iva': iva_received,
        'invoice_total': invoice_total,
        'items': items,
    })


def po_send(request, po_id):
    """Send a purchase order to supplier (approved -> sent) with PDF via WhatsApp"""
    po = get_object_or_404(PurchaseOrder, id=po_id)
    
    # Get send method from POST data
    send_method = request.POST.get('send_method', 'pdf') if request.method == 'POST' else 'pdf'
    
    try:
        # Transition PO status (always happens)
        send_purchase_order(po, sent_by=str(request.user))
        
        # Generate PDF if requested
        pdf_content = None
        if send_method in ['pdf', 'both']:
            pdf_content = generate_po_pdf(po)
        
        # Send WhatsApp if requested
        whatsapp_result = None
        if send_method in ['whatsapp', 'both']:
            if not pdf_content:
                pdf_content = generate_po_pdf(po)
            whatsapp_result = send_po_via_whatsapp(po, pdf_content)
        
        # If PDF-only method, return the PDF as download
        if send_method == 'pdf':
            response = HttpResponse(pdf_content, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="OC-{po.po_number}.pdf"'
            return response
        
        # Show appropriate message based on send method and results
        if send_method == 'whatsapp':
            if whatsapp_result and whatsapp_result['sent_via'] == 'whatsapp':
                messages.success(
                    request,
                    f"✓ Orden {po.po_number} enviada correctamente por WhatsApp a {po.provider.phoneNumber}"
                )
            elif whatsapp_result and whatsapp_result['sent_via'] == 'not_sent':
                messages.warning(
                    request,
                    f"✓ Estado de la orden {po.po_number} actualizado a 'enviada' (WhatsApp no configurado - modo desarrollo)"
                )
            else:
                messages.warning(
                    request,
                    f"✓ Estado de la orden {po.po_number} actualizado. Falló el envío por WhatsApp: {whatsapp_result.get('message', 'Error desconocido') if whatsapp_result else 'Error'}"
                )
        else:  # both
            if whatsapp_result and whatsapp_result['sent_via'] == 'whatsapp':
                messages.success(
                    request,
                    f"✓ Orden {po.po_number} enviada correctamente por PDF y WhatsApp a {po.provider.phoneNumber}"
                )
            elif whatsapp_result and whatsapp_result['sent_via'] == 'not_sent':
                messages.warning(
                    request,
                    f"✓ PDF de la orden {po.po_number} listo (WhatsApp no configurado - modo desarrollo)"
                )
            else:
                messages.warning(
                    request,
                    f"✓ PDF de la orden {po.po_number} generado. Falló el envío por WhatsApp: {whatsapp_result.get('message', 'Error desconocido') if whatsapp_result else 'Error'}"
                )
            
    except Exception as e:
        messages.error(request, f'Error al enviar la orden: {str(e)}')
    
    return redirect('scm:po_placed_orders')


def po_receive(request, po_id):
    """Receive a purchase order with quantity/cost modifications"""
    po = get_object_or_404(PurchaseOrder, id=po_id)
    
    if request.method == 'POST':
        action = request.POST.get('action', 'receive')
        try:
            with transaction.atomic():
                # Update quantities and costs from POST data
                po_items_all = sorted(po.items.all(), key=lambda x: _barcode_sort_key(x.product.get_pv1(po.provider)))
                for po_item in po_items_all:
                    qty_key = f'received_qty_{po_item.id}'
                    cost_key = f'received_cost_{po_item.id}'
                    price_key = f'soni_price_{po_item.id}'
                    discount_key = f'soni_discount_{po_item.id}'
                    is_soni_post = po.provider.receiving_format == 'soni' and price_key in request.POST

                    if qty_key in request.POST:
                        received_qty_str = request.POST.get(qty_key, '')
                        received_qty = int(received_qty_str) if received_qty_str else 0
                        update_received_quantity(po_item, received_qty, updated_by=str(request.user))

                    if cost_key in request.POST and not is_soni_post:
                        received_cost_str = request.POST.get(cost_key, '')
                        if received_cost_str:
                            try:
                                received_cost = Decimal(str(received_cost_str))
                                if received_cost > 0:
                                    update_received_cost(po_item, received_cost, updated_by=str(request.user))
                            except Exception:
                                pass

                    if is_soni_post:
                        try:
                            precio = Decimal(str(request.POST.get(price_key, '0') or '0'))
                            descuento = Decimal(str(request.POST.get(discount_key, '0') or '0'))
                        except Exception:
                            precio = Decimal('0')
                            descuento = Decimal('0')
                        if precio < 0:
                            precio = Decimal('0')
                        if descuento < 0:
                            descuento = Decimal('0')
                        if descuento > 100:
                            descuento = Decimal('100')
                        qty_val = po_item.received_quantity or 0
                        calc = _calc_soni_line(qty_val, precio, descuento, po.has_iva)
                        precio = calc['price']
                        descuento = calc['discount']
                        base_unit = calc['cost_unit'].quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)

                        po_item.received_price = precio
                        po_item.received_discount = descuento
                        if qty_val > 0 and base_unit > 0:
                            update_received_cost(
                                po_item,
                                base_unit,
                                updated_by=str(request.user),
                            )
                        else:
                            po_item.save()

                        if po_item.product:
                            ProductProvider.objects.filter(
                                product=po_item.product, provider=po.provider
                            ).update(last_price=precio, last_discount=descuento)
                
                # Handle action within same transaction
                if action == 'receive' and po.status == 'sent':
                    receive_purchase_order(po, received_by=str(request.user))
                    tx_message = 'success'
                    tx_success = f'Orden {po.po_number} marcada como recibida. Edita cantidades/costos si es necesario.'
                    tx_redirect = 'scm:po_receive'
                    tx_redirect_id = po_id
                    
                elif action == 'complete' and po.status == 'received':
                    purchase = complete_purchase_order(po, completed_by=str(request.user))
                    tx_message = 'success'
                    tx_success = f'Orden {po.po_number} completada. Compra #{purchase.id} creada con productos de inventario listos para venta.'
                    tx_redirect = 'scm:po_placed_orders'
                    tx_redirect_id = None
                    
                elif action == 'receive' and po.status == 'received':
                    # Edit mode: quantities already saved above, just refresh
                    tx_message = 'success'
                    tx_success = f'Cantidades de la orden {po.po_number} actualizadas.'
                    tx_redirect = 'scm:po_receive'
                    tx_redirect_id = po_id
                    
                else:
                    tx_message = 'error'
                    tx_success = f'Acción inválida "{action}" para el estado de la orden "{po.get_status_display()}".'
                    tx_redirect = 'scm:po_placed_orders'
                    tx_redirect_id = None
            
            # Handle redirect/message after transaction commits
            if tx_message == 'success':
                messages.success(request, tx_success)
            else:
                messages.error(request, tx_success)
            
            if tx_redirect_id:
                return redirect(tx_redirect, po_id=tx_redirect_id)
            return redirect(tx_redirect)
            
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
    
    po_items = list(po.items.select_related('product').all())
    po_items.sort(key=lambda x: _barcode_sort_key(x.product.get_pv1(po.provider)))

    # Add IVA breakdown for each item
    for item in po_items:
        base_cost = item.received_cost_per_unit if item.received_cost_per_unit is not None else item.ordered_cost_per_unit
        if item.purchase_order.has_iva:
            # ordered_cost_per_unit is already base price without IVA
            item.unit_sin_iva = base_cost
            item.iva_amount = (base_cost * Decimal('0.16')).quantize(Decimal('0.01'))
            # unit_con_iva = base price * 1.16 for the initial display
            item.unit_con_iva = (base_cost * Decimal('1.16')).quantize(Decimal('0.01'))
        else:
            # ordered_cost_per_unit is the full price, no IVA
            item.unit_sin_iva = base_cost
            item.iva_amount = Decimal('0')
            item.unit_con_iva = base_cost

    is_soni = po.provider.receiving_format == 'soni'
    if is_soni:
        pp_by_product = {
            pp.product_id: pp
            for pp in ProductProvider.objects.filter(
                provider=po.provider,
                product_id__in=[item.product_id for item in po_items],
            )
        }
        for item in po_items:
            pp = pp_by_product.get(item.product_id)
            base_cost = item.received_cost_per_unit if item.received_cost_per_unit is not None else item.ordered_cost_per_unit
            if item.received_price is not None:
                price = item.received_price
                discount = item.received_discount if item.received_discount is not None else Decimal('0')
            else:
                if pp and pp.last_price and pp.last_price > 0:
                    price = pp.last_price
                else:
                    price = base_cost * Decimal('1.16') if po.has_iva else base_cost
                price = price.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                discount = pp.last_discount if pp and pp.last_discount is not None else Decimal('0')
            price = price.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            discount = discount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

            qty = item.received_quantity if item.received_quantity is not None else item.ordered_quantity
            calc = _calc_soni_line(qty, price, discount, po.has_iva)
            unit_con_iva = (calc['importe'] / Decimal(qty)) if qty > 0 else Decimal('0')
            item.soni_qty = qty
            item.soni_price = calc['price']
            item.soni_discount = calc['discount']
            item.soni_importe = calc['importe']
            item.soni_base_total = calc['subtotal']
            item.soni_base_costo = calc['cost_unit'].quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
            item.soni_precio_unitario = unit_con_iva.quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
            item.soni_unit_label = 'PZA' if (item.product and item.product.unidad == 'Pieza') else (item.product.unidad if item.product else '')

    context = {
        'title': f'Recibir {po.po_number}',
        'po': po,
        'po_items': po_items,
        'is_soni': is_soni,
        'can_complete': po.status == 'received',
        'url_js': '/static/lib/java/purchase/create.js',
    }
    
    return render(request, 'purchase/po/receive.html', context)


def po_delete(request, po_id):
    """Delete a purchase order (allowed for approved, sent, or received status)"""
    po = get_object_or_404(PurchaseOrder, id=po_id)
    
    if request.method == 'POST':
        # Allow deletion of approved, sent, received, or completed orders
        if po.status not in ['approved', 'sent', 'received', 'completed']:
            messages.error(request, f'No se puede eliminar la orden con estado "{po.get_status_display()}". Solo se pueden eliminar órdenes aprobadas, enviadas o recibidas.')
            return redirect('scm:po_placed_orders')
        
        try:
            po_number = po.po_number
            # Cascade delete will handle:
            # - PurchaseOrderItems
            # - InventoryUnits (via FK with CASCADE)
            po.delete()
            messages.success(request, f'Orden {po_number} y todas sus unidades de inventario asociadas fueron eliminadas.')
        except Exception as e:
            messages.error(request, f'Error al eliminar la orden: {str(e)}')
        
        return redirect('scm:po_placed_orders')
    
    # If GET request, show placed orders (form should only POST)
    return redirect('scm:po_placed_orders')


def po_upload_csv(request):
    """Upload CSV to create a purchase order"""
    providers = Provider.objects.all()

    if request.method == 'POST':
        provider_id = request.POST.get('provider_id')
        csv_file = request.FILES.get('csv')

        if not provider_id or not csv_file:
            messages.error(request, 'Selecciona un proveedor y sube un archivo CSV')
            return redirect('scm:po_upload_csv')

        provider = get_object_or_404(Provider, id=provider_id)

        try:
            if csv_file.size > 10 * 1024 * 1024:
                messages.error(request, 'El archivo es demasiado grande (máx. 10 MB).')
                return redirect('scm:po_upload_csv')
        except Exception:
            pass

        try:
            rows, errors = _parse_po_csv(csv_file, provider)
        except Exception as e:
            logger.error('PO CSV parse error: %s', e, exc_info=True)
            messages.error(request, 'Error al analizar el CSV: {}'.format(e))
            return redirect('scm:po_upload_csv')

        if errors:
            for err in errors:
                messages.error(request, err)
            return redirect('scm:po_upload_csv')

        if not rows:
            messages.error(request, 'No se encontraron filas válidas en el CSV')
            return redirect('scm:po_upload_csv')

        session_rows = [
            {
                'product_id': r['product_id'],
                'product_name': r['product'].name,
                'pv1': r['pv1'],
                'quantity': r['quantity'],
                'cost': str(r['cost']),
                'total': str(r['total']),
            }
            for r in rows
        ]

        # Add IVA breakdown to rows for template display
        for r in rows:
            cost_dec = r['cost']
            unit_sin_iva = cost_dec / Decimal('1.16')
            r['iva_amount'] = cost_dec - unit_sin_iva
        request.session['po_csv_data'] = {
            'provider_id': provider.id,
            'provider_name': provider.name,
            'rows': session_rows,
        }

        context = {
            'title': 'Verificar datos del CSV',
            'provider': provider,
            'rows': rows,
            'total': sum(r['total'] for r in rows),
        }
        return render(request, 'purchase/po/upload_csv_preview.html', context)

    context = {
        'title': 'Subir CSV - Orden de compra',
        'providers': providers,
    }
    return render(request, 'purchase/po/upload_csv.html', context)


def _parse_po_csv(csv_file, provider):
    """Parse CSV file and return (rows, errors). Each row: {product, product_id, pv1, quantity, cost, total}"""
    import csv
    from io import TextIOWrapper
    from im.models import ProductProvider

    rows = []
    errors = []
    reader = csv.DictReader(TextIOWrapper(csv_file, encoding='utf-8-sig'))

    for i, row in enumerate(reader, start=2):
        pv1 = (row.get('pv1') or '').strip()
        qty_str = (row.get('quantity') or '').strip()
        cost_str = (row.get('cost') or '').strip()

        if not pv1:
            errors.append(f'Fila {i}: falta pv1')
            continue

        if not qty_str:
            errors.append(f'Fila {i}: falta la cantidad')
            continue

        try:
            quantity = int(qty_str)
            if quantity <= 0:
                errors.append(f'Fila {i}: la cantidad debe ser mayor a 0')
                continue
        except ValueError:
            errors.append(f'Fila {i}: la cantidad debe ser un número entero')
            continue

        pp = ProductProvider.objects.filter(pv1=pv1, provider=provider).select_related('product').first()
        if not pp:
            errors.append(f'Fila {i}: PV1 "{pv1}" no encontrado para {provider.name}')
            continue

        product = pp.product
        try:
            cost = Decimal(cost_str) if cost_str else product.get_provider_cost(provider)
        except Exception as exc:
            logger.warning('Row %s: cost parse failed (%s), using default provider cost', i, exc)
            try:
                cost = product.get_provider_cost(provider)
            except Exception as exc2:
                logger.error('Row %s: could not get provider cost either: %s', i, exc2)
                errors.append('Fila {}: costo inválido y no hay costo predeterminado disponible'.format(i))
                continue

        rows.append({
            'product': product,
            'product_id': product.id,
            'pv1': pv1,
            'quantity': quantity,
            'cost': cost,
            'total': quantity * cost,
        })

    # Merge duplicate products (same product_id) — one PO item per product is allowed
    merged = {}
    for r in rows:
        existing = merged.get(r['product_id'])
        if existing:
            existing['quantity'] += r['quantity']
            existing['total'] = existing['quantity'] * existing['cost']
        else:
            merged[r['product_id']] = dict(r)

    return list(merged.values()), errors


def po_upload_csv_confirm(request):
    """Confirm CSV data and create the purchase order"""
    data = request.session.pop('po_csv_data', None)
    if not data:
        messages.error(request, 'No se encontraron datos del CSV. Sube el archivo de nuevo.')
        return redirect('scm:po_upload_csv')

    provider = get_object_or_404(Provider, id=data['provider_id'])
    items_data = [
        {'product_id': r['product_id'], 'quantity': r['quantity'], 'cost_per_unit': str(r['cost'])}
        for r in data['rows']
    ]

    try:
        po = create_po_from_manual(provider, items_data, created_by=str(request.user))
        po.has_iva = request.POST.get('has_iva') == '1'
        po.save(update_fields=['has_iva'])
        approve_purchase_order(po, approved_by=str(request.user))

        units_count = InventoryUnit.objects.filter(purchase_order=po).count()
        messages.success(
            request,
            f'Orden {po.po_number} creada desde CSV con {po.items.count()} productos y {units_count} unidades de inventario.'
        )
        return redirect('scm:po_placed_orders')
    except Exception as e:
        logger.error('PO CSV confirm error: %s', e, exc_info=True)
        messages.error(request, f'Error al crear la orden: {str(e)}')
        return redirect('scm:po_upload_csv')


def test_whatsapp(request):
    """Test WhatsApp integration (development/debugging)"""
    import os
    
    context = {
        'title': 'Probar WhatsApp',
        'account_sid_set': bool(os.getenv('WHATSAPP_ACCOUNT_SID', '').strip()),
        'auth_token_set': bool(os.getenv('WHATSAPP_AUTH_TOKEN', '').strip()),
        'from_number': os.getenv('WHATSAPP_FROM_NUMBER', '').strip(),
    }
    
    if request.method == 'POST':
        po_id = request.POST.get('po_id')
        send_method = request.POST.get('send_method', 'both')
        
        if not po_id:
            messages.error(request, 'Selecciona una orden de compra')
            return render(request, 'purchase/po/test_whatsapp.html', context | {'purchase_orders': PurchaseOrder.objects.all()})
        
        po = get_object_or_404(PurchaseOrder, id=po_id)
        
        # Check credentials
        account_sid = os.getenv('WHATSAPP_ACCOUNT_SID', '').strip()
        auth_token = os.getenv('WHATSAPP_AUTH_TOKEN', '').strip()
        from_number = os.getenv('WHATSAPP_FROM_NUMBER', '').strip()
        
        if not all([account_sid, auth_token, from_number]):
            messages.error(request, 'WhatsApp no está configurado. Define las variables de entorno: WHATSAPP_ACCOUNT_SID, WHATSAPP_AUTH_TOKEN, WHATSAPP_FROM_NUMBER')
            context['purchase_orders'] = PurchaseOrder.objects.all()
            return render(request, 'purchase/po/test_whatsapp.html', context)
        
        try:
            # Generate PDF if requested
            pdf_content = None
            if send_method in ['pdf', 'both']:
                pdf_content = generate_po_pdf(po)
            
            # Send via WhatsApp if requested
            result = None
            if send_method in ['whatsapp', 'both']:
                result = send_po_via_whatsapp(po, pdf_content)
                
                if result['success']:
                    messages.success(request, f"✓ {result['message']}")
                else:
                    messages.error(request, f"✗ {result['message']}")
            
            if send_method == 'pdf' and pdf_content:
                messages.success(request, f"✓ PDF generado ({len(pdf_content)} bytes)")
            
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
        
        context['purchase_orders'] = PurchaseOrder.objects.all()
        return render(request, 'purchase/po/test_whatsapp.html', context)
    
    # GET request
    context['purchase_orders'] = PurchaseOrder.objects.all()
    return render(request, 'purchase/po/test_whatsapp.html', context)


def po_instant_create(request):
    """Manual order - select provider and add items"""
    providers = Provider.objects.all()
    context = {
        'title': 'Orden de compra manual',
        'providers': providers,
    }
    return render(request, 'purchase/po/instant_create_standalone.html', context)


def po_instant_lookup_pv1(request):
    """AJAX endpoint to validate PV1 and get product details"""
    if request.method == 'GET':
        pv1 = request.GET.get('pv1', '').strip()
        provider_id = request.GET.get('provider_id')
        
        if not pv1 or not provider_id:
            return JsonResponse({'error': 'Falta PV1 o proveedor'}, status=400)
        
        try:
            provider = Provider.objects.get(id=provider_id)
            # Find ProductProvider entry for this PV1 and provider
            product_provider = ProductProvider.objects.select_related('product').get(
                pv1=pv1,
                provider=provider
            )
            product = product_provider.product
            cost = float(product.get_provider_cost(provider))
            
            return JsonResponse({
                'success': True,
                'product_id': product.id,
                'product_name': product.compose_name,
                'pv1': product_provider.pv1,
                'cost': cost,
                'unit': product.unidad,
            })
        except ProductProvider.DoesNotExist:
            return JsonResponse({'error': f'PV1 {pv1} no encontrado para este proveedor'}, status=404)
        except Exception as e:
            return JsonResponse({'error': f'Error: {str(e)}'}, status=500)
    
    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


def po_instant_submit(request):
    """Create purchase order following normal workflow (draft -> approve)"""
    if request.method == 'POST':
        try:
            provider_id = request.POST.get('provider_id')
            items_json = request.POST.get('items')

            if not provider_id or not items_json:
                return JsonResponse({'error': 'Falta el proveedor o los productos'}, status=400)

            import json
            items = json.loads(items_json)

            if not items:
                return JsonResponse({'error': 'No se enviaron productos'}, status=400)

            provider = get_object_or_404(Provider, id=provider_id)

            items_data = [
                {'product_id': int(item['product_id']), 'quantity': int(item['quantity']), 'cost_per_unit': str(item['cost'])}
                for item in items
            ]

            po = create_po_from_manual(provider, items_data, created_by=str(request.user))
            po.has_iva = request.POST.get('has_iva') == '1'
            po.save(update_fields=['has_iva'])
            approve_purchase_order(po, approved_by=str(request.user))

            return JsonResponse({
                'success': True,
                'po_id': po.id,
                'po_number': po.po_number,
                'message': f'Orden {po.po_number} creada y aprobada — lista para enviar',
            })

        except Exception as e:
            return JsonResponse({'error': f'Error: {str(e)}'}, status=500)

    return JsonResponse({'error': 'Solicitud inválida'}, status=400)


def po_instant_full_create(request):
    """Instant order page — user scans PV1 and adds items, then submits"""
    providers = Provider.objects.all()
    context = {
        'title': 'Compra instantánea',
        'providers': providers,
    }
    return render(request, 'purchase/po/instant_full.html', context)


def po_instant_full_submit(request):
    """Instant order submit — full workflow draft -> approved -> sent -> received -> completed (ready to sale)"""
    if request.method == 'POST':
        try:
            provider_id = request.POST.get('provider_id')
            items_json = request.POST.get('items')

            if not provider_id or not items_json:
                return JsonResponse({'error': 'Falta el proveedor o los productos'}, status=400)

            import json
            items = json.loads(items_json)

            if not items:
                return JsonResponse({'error': 'No se enviaron productos'}, status=400)

            provider = get_object_or_404(Provider, id=provider_id)

            items_data = [
                {'product_id': int(item['product_id']), 'quantity': int(item['quantity']), 'cost_per_unit': str(item['cost'])}
                for item in items
            ]

            po = create_po_from_manual(provider, items_data, created_by=str(request.user))
            po.has_iva = request.POST.get('has_iva') == '1'
            po.save(update_fields=['has_iva'])
            approve_purchase_order(po, approved_by=str(request.user))
            send_purchase_order(po, sent_by=str(request.user))
            receive_purchase_order(po, received_by=str(request.user))
            complete_purchase_order(po, completed_by=str(request.user))

            return JsonResponse({
                'success': True,
                'po_id': po.id,
                'po_number': po.po_number,
                'message': f'{po.total_items} productos — ¡todos listos para venta!',
            })

        except Exception as e:
            logger.error('Instant order full submit failed: %s', e, exc_info=True)
            return JsonResponse({'error': str(e)}, status=500)

    return JsonResponse({'error': 'Solicitud inválida'}, status=400)
