from django.db import models, transaction
from django.utils import timezone
from django.db.models.signals import post_save,post_delete
from django.dispatch import receiver
from im.models import Product
from django.db.models.functions import Lower
from decimal import Decimal

class Provider(models.Model):
    #Basic Files
    id = models.CharField(primary_key=True,max_length=50,verbose_name='id')
    name = models.CharField(max_length=150, verbose_name='Nombre',unique=True)
    address = models.CharField(max_length=150, null=True, blank=True, verbose_name='Dirección')
    phoneNumber = models.CharField(max_length=150, verbose_name='Teléfono')
    RECEIVING_FORMAT_CHOICES = [
        ('general', 'General'),
        ('soni', 'SONI'),
    ]
    receiving_format = models.CharField(
        max_length=20, choices=RECEIVING_FORMAT_CHOICES, default='general',
        verbose_name='Formato de recepción'
    )
    #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{} ({})'.format(self.name, self.id)

    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (Provider, self).save(*args,**kwargs)

    class Meta:
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'
        ordering=[Lower('name')]

class Purchase(models.Model):
    #basic fields
    id=models.AutoField(primary_key=True,verbose_name='id')
    providerid= models.CharField(max_length=100,default='na', verbose_name='ID de proveedor')

    #foreing fields
    provider= models.ForeignKey(Provider, on_delete=models.SET_NULL, null=True,default='mostrador', verbose_name='Proveedor')

    #utility fields
    date_created= models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.id)

    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (Purchase,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Compra'
        verbose_name_plural='Compras'
        ordering = ['-id']

    @property
    def get_cart_total(self):
        orderitems=self.purchaseitem_set.all()
        total= sum([item.get_total for item in orderitems])
        return total

class purchaseItem(models.Model):
    product= models.ForeignKey('im.Product', on_delete=models.SET_NULL, null=True,blank=True, verbose_name='Producto')
    purchase= models.ForeignKey(Purchase, on_delete=models.CASCADE, verbose_name='Compra')
    quantity=models.IntegerField(default=0,null=True,blank=True, verbose_name='Cantidad')
    cost=models.CharField(max_length=1000,verbose_name='Costo',default=0)

    #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{} {}'.format(self.id, self.purchase)


    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (purchaseItem,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Elemento de compra'
        verbose_name_plural='Elementos de compra'
        ordering = ['-id']

    @property
    def get_total(self):
        total=float(self.cost)*float(self.quantity)
        return total

@receiver(post_save, sender=purchaseItem)
def purchase_item_post_save(sender, instance, **kwargs):
    """Update ProductProvider cost when purchase item is received"""
    if instance.product and instance.purchase.provider and instance.cost:
        from decimal import Decimal
        from im.models import ProductProvider
        
        # Convert cost to Decimal
        cost = Decimal(str(instance.cost))
        
        # Get or create ProductProvider pair
        pp, created = ProductProvider.objects.get_or_create(
            product=instance.product,
            provider=instance.purchase.provider
        )
        
        # Update the bundle price with the received cost (convert per-piece to bundle)
        pp.bundle_price = cost * int(pp.unidad_empaque or 1)
        pp.save()  # This will call update_average_cost() in ProductProvider.save()



@receiver(post_delete, sender=purchaseItem)
def purchase_item_post_delete(sender, instance, **kwargs):
    # Disabled: Stock is now tracked via InventoryUnit status, not updated here
    # Inventory availability is calculated dynamically via Product.stock_ready_to_sale
    pass


# Purchase Order Workflow Models (Phase 3)

class PurchaseOrder(models.Model):
    """
    Represents a purchase order with multi-stage workflow.
    Statuses: draft -> approved -> sent -> received -> completed
    """
    STATUS_CHOICES = [
        ('draft', 'Borrador'),
        ('approved', 'Aprobada'),
        ('sent', 'Enviada al proveedor'),
        ('received', 'Recibida'),
        ('completed', 'Completada'),
    ]

    po_number = models.CharField(max_length=50, unique=True, verbose_name='Número de orden')
    provider = models.ForeignKey(Provider, on_delete=models.PROTECT, verbose_name='Proveedor')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', verbose_name='Estado')
    
    # Order info
    created_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Creado por')
    approved_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Aprobado por')
    received_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Recibido por')
    completed_by = models.CharField(max_length=150, null=True, blank=True, verbose_name='Completado por')
    
    # Tracking info
    order_type = models.CharField(
        max_length=20,
        choices=[('instant', 'Compra instantánea'), ('auto_forecast', 'Automática desde el pronóstico'), ('manual_stock', 'Manual desde mínimos/máximos')],
        default='manual_stock',
        verbose_name='Tipo de orden'
    )
    creation_method = models.CharField(
        max_length=20,
        choices=[('auto_forecast', 'Automática desde el pronóstico'), ('manual_stock', 'Manual desde mínimos/máximos')],
        default='manual_stock',
        verbose_name='Método de creación'
    )
    tracking_reference = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        verbose_name='Referencia de rastreo del proveedor'
    )
    
    # Dates
    created_date = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    approved_date = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de aprobación')
    sent_date = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de envío')
    received_date = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de recepción')
    completed_date = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de finalización')
    
    # IVA flag — marks if this PO/factura includes IVA
    has_iva = models.BooleanField(default=False, verbose_name='Factura con IVA')

    # Totals (calculated)
    total_items = models.IntegerField(default=0, verbose_name='Total de productos')
    total_ordered_cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Costo total pedido'
    )
    total_received_cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Costo total recibido'
    )
    
    class Meta:
        verbose_name = 'Orden de compra'
        verbose_name_plural = 'Órdenes de compra'
        ordering = ['-created_date']
    
    def __str__(self):
        return f"OC {self.po_number} ({self.status}) - {self.provider.name}"


class PurchaseOrderItem(models.Model):
    """Represents individual items in a purchase order"""
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='items', verbose_name='Orden de compra')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Producto')
    
    # Quantities
    ordered_quantity = models.IntegerField(verbose_name='Cantidad pedida')
    received_quantity = models.IntegerField(null=True, blank=True, default=None, verbose_name='Cantidad recibida')
    
    # Costs
    ordered_cost_per_unit = models.DecimalField(
        max_digits=10, decimal_places=6, verbose_name='Costo pedido por unidad'
    )
    received_cost_per_unit = models.DecimalField(
        max_digits=10, decimal_places=6, null=True, blank=True, verbose_name='Costo recibido por unidad'
    )
    received_price = models.DecimalField(
        max_digits=14, decimal_places=6, null=True, blank=True, verbose_name='Precio recibido'
    )
    received_discount = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, verbose_name='Descuento recibido (%)'
    )
    
    # Totals
    ordered_total = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Total pedido'
    )
    received_total = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, verbose_name='Total recibido'
    )
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Creado el')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Actualizado el')
    
    class Meta:
        verbose_name = 'Elemento de orden de compra'
        verbose_name_plural = 'Elementos de orden de compra'
        unique_together = ('purchase_order', 'product')
        ordering = ['product_id']
    
    def __str__(self):
        return f"{self.purchase_order.po_number} - {self.product.compose_name}"
    
    def save(self, *args, **kwargs):
        # Calculate totals
        self.ordered_total = self.ordered_quantity * self.ordered_cost_per_unit
        if self.received_cost_per_unit and self.received_quantity is not None and self.received_quantity > 0:
            self.received_total = self.received_quantity * self.received_cost_per_unit
        else:
            self.received_total = Decimal('0')
        super().save(*args, **kwargs)


class OrderLog(models.Model):
    """Audit trail for all changes to purchase orders"""
    LOG_ACTIONS = [
        ('created', 'Orden creada'),
        ('quantity_changed', 'Cantidad modificada'),
        ('cost_changed', 'Costo modificado'),
        ('approved', 'Orden aprobada'),
        ('sent', 'Orden enviada'),
        ('received', 'Orden recibida'),
        ('received_qty_changed', 'Cantidad recibida modificada'),
        ('received_cost_changed', 'Costo recibido modificado'),
        ('completed', 'Orden completada'),
        ('status_changed', 'Estado modificado'),
    ]
    
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='logs', verbose_name='Orden de compra')
    po_item = models.ForeignKey(PurchaseOrderItem, on_delete=models.CASCADE, null=True, blank=True, verbose_name='Producto de orden')
    
    action = models.CharField(max_length=30, choices=LOG_ACTIONS, verbose_name='Acción')
    performed_by = models.CharField(max_length=150, verbose_name='Realizado por')
    
    # Change tracking
    field_name = models.CharField(max_length=50, null=True, blank=True, verbose_name='Campo modificado')
    old_value = models.TextField(null=True, blank=True, verbose_name='Valor anterior')
    new_value = models.TextField(null=True, blank=True, verbose_name='Valor nuevo')
    
    notes = models.TextField(null=True, blank=True, verbose_name='Notas')
    
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Fecha y hora')
    
    class Meta:
        verbose_name = 'Registro de orden'
        verbose_name_plural = 'Registros de orden'
        ordering = ['-timestamp']
    
    def __str__(self):
        return f"{self.purchase_order.po_number} - {self.get_action_display()} - {self.timestamp}"


# Signal Handlers for PurchaseOrder workflow

@receiver(post_save, sender=PurchaseOrderItem)
def update_po_totals_on_item_change(sender, instance, created, **kwargs):
    """Recalculate PO totals when an item is created/updated"""
    po = instance.purchase_order
    total_items = 0
    total_ordered_cost = Decimal('0')
    total_received_cost = Decimal('0')
    
    for item in po.items.all():
        total_items += item.ordered_quantity
        total_ordered_cost += item.ordered_total
        if item.received_quantity is not None and item.received_quantity > 0:
            total_received_cost += item.received_total
    
    with transaction.atomic():
        po.total_items = total_items
        po.total_ordered_cost = total_ordered_cost
        po.total_received_cost = total_received_cost
        po.save()


@receiver(post_save, sender=PurchaseOrderItem)
def update_provider_cost_on_po_item_received(sender, instance, created, **kwargs):
    """Update ProductProvider cost when PO item is received with actual cost"""
    # Only update when received_cost_per_unit is set (indicating actual receipt)
    if instance.product and instance.purchase_order.provider and instance.received_cost_per_unit and instance.received_quantity is not None and instance.received_quantity > 0:
        from im.models import ProductProvider
        
        # Get or create ProductProvider pair
        pp, created_pp = ProductProvider.objects.get_or_create(
            product=instance.product,
            provider=instance.purchase_order.provider
        )
        
        from decimal import Decimal
        cost_per_piece = Decimal(str(instance.received_cost_per_unit))
        # Reconstruct full comparable per-piece price
        if instance.purchase_order.has_iva:
            full_per_piece = (cost_per_piece * Decimal('1.16')).quantize(Decimal('0.01'))
        else:
            full_per_piece = cost_per_piece
        
        new_bundle = full_per_piece * int(pp.unidad_empaque or 1)
        # Only update if the price actually changed
        if new_bundle != pp.bundle_price:
            pp.bundle_price = new_bundle
            pp.save()
