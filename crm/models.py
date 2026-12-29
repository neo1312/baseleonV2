from django.db import models, transaction
from django.utils import timezone
from django.db.models.signals import post_save,post_delete,pre_save
from django.dispatch import receiver
from django.db.models import Sum, Count
from decimal import Decimal
from im.models import Product
import math
import logging

logger = logging.getLogger(__name__)

class Client(models.Model):
    tipo=[
            ('menudeo','menudeo'),
            ('mayoreo','mayoreo')
            ]
    #Basic Files
    id = models.CharField(primary_key=True,max_length=50,verbose_name='id')
    name = models.CharField(max_length=150, verbose_name='Nombre')
    address = models.CharField(max_length=150, null=True, blank=True, verbose_name='Dirección')
    phoneNumber = models.CharField(max_length=150, verbose_name='Teléfono')
    tipo= models.CharField(choices=tipo,max_length=150, verbose_name='Tipo',default='menudeo')
    monedero=models.DecimalField(max_digits=9,decimal_places=2,default=0, verbose_name='Monedero')
    #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.name)

    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (Client, self).save(*args,**kwargs)

    class Meta:
        verbose_name = 'Cliente'
        verbose_name_plural = 'Clientes'
        ordering = ['name']

class Sale(models.Model):
    tipos=[
            ('menudeo','menudeo'),
            ('mayoreo','mayoreo'),
            ('transfer','transfer')
            ]
    payment_methods=[
            ('cash','Efectivo'),
            ('card','Tarjeta'),
            ('check','Cheque'),
            ]
    sale_statuses=[
            ('pending','Pendiente'),
            ('completed','Completada'),
            ('cancelled','Cancelada'),
            ]
    #basic fields
    #basic fields
    id=models.AutoField(primary_key=True,verbose_name='id')
    client= models.ForeignKey(Client, on_delete=models.SET_NULL, null=True,default='mostrador', verbose_name='Cliente')
    tipo=models.CharField(choices=tipos,max_length=100,default='menudeo', verbose_name='Tipo')
    monedero=models.BooleanField(default=False, verbose_name='Monedero')
    payment_method=models.CharField(choices=payment_methods,max_length=20,default='cash', verbose_name='Método de pago')
    status=models.CharField(choices=sale_statuses,max_length=20,default='completed', verbose_name='Estado')
    total_items=models.IntegerField(default=0, verbose_name='Total de artículos')
    total_amount=models.DecimalField(max_digits=12,decimal_places=2,default=0, verbose_name='Total')

    #utility fields
    date_created= models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.id)

    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (Sale,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Venta'
        verbose_name_plural='Ventas'
        ordering = ['-id']

    @property
    def get_cart_total(self):
        orderitems=self.saleitem_set.all()
        total= sum([item.get_total for item in orderitems])
        return float(total)
    
    @property
    def get_cart_total_cost(self):
        orderitems=self.saleitem_set.all()
        total= sum([item.get_total_cost for item in orderitems])
        return total

class saleItem(models.Model):
    product= models.ForeignKey('im.Product', on_delete=models.SET_NULL, null=True,blank=True, verbose_name='Producto')
    sale= models.ForeignKey(Sale, on_delete=models.CASCADE, verbose_name='Venta')
    quantity=models.CharField(max_length=50,default=0, verbose_name='Cantidad')
    cost=models.CharField(null=True,blank=True,max_length=50, verbose_name='Costo')
    margen=models.CharField(max_length=100,verbose_name='margen',default=0)
    monedero=models.DecimalField(max_digits=9,decimal_places=2,default=0, verbose_name='Monedero')
    price=models.DecimalField(max_digits=9,decimal_places=2,default=0, verbose_name='Precio')
    sat=models.BooleanField(default=False, verbose_name='SAT') #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.sale)


    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (saleItem,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Elemento de venta'
        verbose_name_plural='Elementos de venta'
        ordering = ['-id']

    @property
    def precioUnitario(self):
        if not self.cost or not self.product:
            return 0.0
        
        cost=float(self.cost)
        margen=float(self.margen)

        if self.product.granel !=True:
            total=math.ceil(cost*(1+margen))
        else:
            if self.product.unidad ==  'Gramos':
                if int(self.product.minimo)<int(self.quantity):
                    total=(math.ceil(cost*(1+margen)*1000))/1000
                else:
                    total=(math.ceil(cost*(1+margen)*1000))/1000
            elif self.product.unidad == 'Pieza':
                if int(self.product.minimo)<=int(self.quantity):
                    total=cost*(1+margen)
                else:
                    total1=cost*(1+margen)
                    total=round(total1*2.0)/2.0
            elif self.product.unidad == 'Metro':
                if int(self.product.minimo)<=int(self.quantity):
                    total=cost*(1+margen)
                else:
                    total1=cost*(1+margen)
                    total=round(total1*2.0)/2.0
        return total


    @property
    def get_total(self):
        total = 0
        total=float(self.precioUnitario)*float(self.quantity)
        return total
 
    @property
    def get_total_cost(self):
        total1=float(self.cost)*float(self.quantity)
        total=round(total1,2)
        return total

class Quote(models.Model):
    tipos=[
            ('menudeo','menudeo'),
            ('mayoreo','mayoreo'),
            ('transfer','transfer')
            ]
    #basic fields
    id=models.AutoField(primary_key=True,verbose_name='id')
    client= models.ForeignKey(Client, on_delete=models.SET_NULL, null=True,default='mostrador', verbose_name='Cliente')
    tipo=models.CharField(choices=tipos,max_length=100,default='menudeo', verbose_name='Tipo')
    monedero=models.BooleanField(default=False, verbose_name='Monedero')

    #utility fields
    date_created= models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.id)

    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (Quote,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Cotización'
        verbose_name_plural='Cotizaciones'
        ordering = ['-id']

    @property
    def get_cart_total(self):
        orderitems=self.quoteitem_set.all()
        total= sum([item.get_total for item in orderitems])
        return float(total)
    
    @property
    def get_cart_total_cost(self):
        orderitems=self.quoteitem_set.all()
        total= sum([item.get_total_cost for item in orderitems])
        return total

class quoteItem(models.Model):
    product= models.ForeignKey('im.Product', on_delete=models.SET_NULL, null=True,blank=True, verbose_name='Producto')
    quote= models.ForeignKey(Quote, on_delete=models.CASCADE, verbose_name='Cotización')
    quantity=models.CharField(max_length=50,default=0, verbose_name='Cantidad')
    cost=models.CharField(null=True,blank=True,max_length=50, verbose_name='Costo')
    margen=models.CharField(max_length=100,verbose_name='margen',default=0)
    monedero=models.DecimalField(max_digits=9,decimal_places=2,default=0, verbose_name='Monedero')

    #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.quote)


    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (quoteItem,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Elemento de cotización'
        verbose_name_plural='Elementos de cotización'
        ordering = ['-id']

    @property
    def precioUnitario(self):
        cost=float(self.cost)
        margen=float(self.margen)

        if not self.product:
            return 0.0
        if self.product.granel !=True:
            total=math.ceil(cost*(1+margen))
        else:
            if self.product.unidad ==  'Gramos':
                if int(self.product.minimo)<int(self.quantity):
                    total=(math.ceil(cost*(1+margen)*1000))/1000
                else:
                    total=(math.ceil(cost*(1+margen)*1000))/1000
            elif self.product.unidad == 'Pieza':
                if int(self.product.minimo)<=int(self.quantity):
                    total=cost*(1+margen)
                else:
                    total1=cost*(1+margen)
                    total=round(total1*2.0)/2.0
            elif self.product.unidad == 'Metro':
                if int(self.product.minimo)<=int(self.quantity):
                    total=cost*(1+margen)
                else:
                    total1=cost*(1+margen)
                    total=round(total1*2.0)/2.0
        return total


    @property
    def get_total(self):
        total = 0
        total=float(self.precioUnitario)*float(self.quantity)
        return total
 
    @property
    def get_total_cost(self):
        total1=float(self.cost)*float(self.quantity)
        total=round(total1,2)
        return total




@receiver(post_save, sender=saleItem)
def OrderItemSignal(sender, instance, created, **kwargs):
    """
    Handle sale item creation/update and client tier rewards.
    NOTE: Stock updates are DISABLED - inventory is now tracked via InventoryUnit status
    and displayed via the calculated Product.stock_ready_to_sale property.
    """
    if instance.product:
        # Stock updates disabled - use InventoryUnit.status instead
        logger.info(f"saleItem saved: {instance.id} - Stock tracking via InventoryUnit (not product.stock)")

    else:
        logger.warning(f"saleItem instance has no associated product: {instance}")

    if instance.sale and instance.sale.client:
        clientId = instance.sale.client.id
        cliente = Client.objects.get(id=clientId)
        
        # Only apply rewards for "menudeo" (retail) clients and sales.
        # Skip wholesale ("mayoreo") clients, at-cost ("transfer") sales, and
        # any unrecognized future sale type (guard: never grant rewards or
        # touch the wallet for a tipo we don't understand).
        if instance.sale.tipo not in ('menudeo', 'mayoreo', 'transfer'):
            logger.warning(f"Unknown sale tipo '{instance.sale.tipo}' on sale {instance.sale.id}; skipping rewards/wallet")
        elif cliente.tipo == 'mayoreo':
            logger.info(f"Skipped reward for mayoreo client {clientId} - rewards only for menudeo clients")
        elif instance.sale.tipo == 'transfer':
            logger.info(f"Skipped reward for transfer sale {instance.sale.id} - rewards only for menudeo sales")
        elif instance.sale.monedero == False and instance.sale.tipo != 'mayoreo':
            # Get tier-based reward percentage
            # NOTE: include_current_sale_amount=0 because post_save fires AFTER item is saved to DB
            try:
                tier_status = cliente.tier_status
                # Tier calculation already includes this item (it's in the DB now)
                tier_status.get_current_tier(include_current_sale_amount=0)
                monedero_percentaje = tier_status.get_wallet_percentage() / 100  # Convert from % to decimal
            except:
                monedero_percentaje = 0
            
            if monedero_percentaje > 0:  # Only add if client has a valid tier
                reward_amount = float(instance.get_total) * monedero_percentaje
                cliente.monedero = float(cliente.monedero) + reward_amount
                cliente.save()
                tier_name = cliente.tier_status.tier.get_name_display() if cliente.tier_status.tier else "None"
                logger.info(f"Added tier-based monedero to client {clientId}: ${reward_amount:.2f} (Tier: {tier_name}, Total 30d: ${cliente.tier_status.last_30_days_sales:.2f})")
        elif instance.sale.tipo == 'mayoreo':
            logger.info(f"Skipped reward for mayoreo sale {instance.sale.id} - rewards only for menudeo")
        else:
            # Wallet payment mode
            if instance.get_total >= cliente.monedero:
                cliente.monedero = 0
                cliente.save()
            else:
                cliente.monedero = float(cliente.monedero) - instance.get_total
                cliente.save()
    else:
        logger.warning(f"saleItem instance has no associated sale or client: {instance}")


 
@receiver(pre_save, sender=saleItem)
def OrderItemSignalPreSave(sender, instance, **kwargs):
    # Store the old quantity for comparison in post_save
    try:
        old_instance = saleItem.objects.get(pk=instance.pk)
        instance._old_quantity = float(old_instance.quantity)
    except saleItem.DoesNotExist:
        instance._old_quantity = 0

@receiver(post_delete, sender=saleItem)
def OrderItemSignalDelete(sender,instance,**kwargs):
    """
    Handle sale item deletion and client wallet adjustments.
    NOTE: Stock restoration is DISABLED - inventory is now tracked via InventoryUnit status
    and displayed via the calculated Product.stock_ready_to_sale property.
    """
    if instance.product:
        # Stock restoration disabled - use InventoryUnit.status instead
        logger.info(f"saleItem deleted: {instance.id} - Stock tracking via InventoryUnit (not product.stock)")
    else:
        logger.warning(f"saleItem instance has no associated product: {instance}")

    # Check if the sale and client exist
    if instance.sale and instance.sale.client:
        clientId = instance.sale.client.id
        cliente = Client.objects.get(id=clientId)
        if instance.sale.monedero == False:
            monedero_percentaje = 0
            cliente.monedero = float(cliente.monedero) - (instance.get_total * monedero_percentaje) 
            cliente.save()
            logger.info(f"Removed monedero from client {clientId}: {instance.get_total * monedero_percentaje}")

        else:#the client is using his monedro to pay
            if instance.get_total >= cliente.monedero:
                cliente.monedero = 0
                cliente.save()
            else:
                cliente.monedero = float(cliente.monedero) - instance.get_total
                cliente.save()

    else:
        logger.warning(f"saleItem instance has no associated sale or client: {instance}")







class Devolution(models.Model):
    tipos=[
            ('menudeo','menudeo'),
            ('mayoreo','mayoreo')
            ]
    #basic fields
    id=models.AutoField(primary_key=True,verbose_name='id')
    client= models.ForeignKey(Client, on_delete=models.SET_NULL, null=True,default='mostrador', verbose_name='Cliente')
    tipo=models.CharField(choices=tipos,max_length=100,default='menudeo', verbose_name='Tipo')
    monedero=models.BooleanField(default=False, verbose_name='Monedero')
    
    #utility fields
    date_created= models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.id)

    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (Devolution,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Devolución'
        verbose_name_plural='Devoluciones'
        ordering = ['date_created']

    @property
    def get_cart_total(self):
        orderitems=self.devolutionitem_set.all()
        total= sum([item.get_total for item in orderitems])
        return total
    
    @property
    def get_cart_total_cost(self):
        orderitems=self.devolutionitem_set.all()
        total= sum([item.get_total_cost for item in orderitems])
        return total

class devolutionItem(models.Model):
    product= models.ForeignKey('im.Product', on_delete=models.SET_NULL, null=True,blank=True, verbose_name='Producto')
    devolution= models.ForeignKey(Devolution, on_delete=models.CASCADE, verbose_name='Devolución')
    quantity=models.CharField(max_length=50,default=0, verbose_name='Cantidad')
    cost=models.CharField(null=True,blank=True,max_length=50, verbose_name='Costo')
    margen=models.CharField(max_length=100,verbose_name='margen',default=0)
    sale_item = models.ForeignKey('crm.saleItem', null=True, blank=True, on_delete=models.SET_NULL, verbose_name='Artículo de venta')
    purchase_with_iva = models.BooleanField(default=False, verbose_name='Comprado con IVA')

    #utility fields
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_update = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return '{}'.format(self.devolution)


    def save    (self,*args,**kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super (devolutionItem,self).save(*args,**kwargs)

    class Meta:
        verbose_name='Elemento de devolución'
        verbose_name_plural='Elementos de devolución'
        ordering = ['-id']

    @property
    def precioUnitario(self):
        try:
            if not self.product:
                return 0
            cost = float(self.cost)
            margen = float(self.margen)
            total = 0  # Initialize total with a default value

            if self.product.granel != True:
                total = math.ceil(cost * (1 + margen))
            else:
                if self.product.unidad == 'Gramos':
                    if int(self.product.minimo) < int(self.quantity):
                        total = (math.ceil(cost * (1 + margen) * 1000)) / 1000
                    else:
                        total = (math.ceil(cost * (1 + margen) * 1000)) / 1000
                elif self.product.unidad == 'Pieza':
                    if int(self.product.minimo) <= int(self.quantity):
                        total = cost * (1 + margen)
                    else:
                        total1 = cost * (1 + margen)
                        total = round(total1 * 2.0) / 2.0
                elif self.product.unidad == 'Metro':
                    if int(self.product.minimo) <= int(self.quantity):
                        total = cost * (1 + margen)
                    else:
                        total1 = cost * (1 + margen)
                        total = round(total1 * 2.0) / 2.0
                else:
                    # Default case for any unexpected `unidad` value
                    total = cost * (1 + margen)

            return total

        except Exception as e:
            # Log or print debugging information
            print(f"Error calculating precioUnitario for item ID {self.id}: {e}")
            print(f"Cost: {self.cost}, Margen: {self.margen}, Product: {self.product}, Unidad: {self.product.unidad}")
            # Optionally return a default value or re-raise the error
            return 0  # or raise e to propagate the error


    @property
    def get_total(self):
        total=float(self.precioUnitario)*float(self.quantity)
        return total
 
    @property
    def get_total_cost(self):
        total1=float(self.cost)*float(self.quantity)


        total=round(total1,2)
        return total


@receiver(post_save, sender=devolutionItem)
def OrderItemSignalDevolutionSave(sender, instance, **kwargs):
    """
    Handle devolution item creation and client tier reward reversal.
    NOTE: Stock restoration is DISABLED - inventory is now tracked via InventoryUnit status
    and displayed via the calculated Product.stock_ready_to_sale property.
    """
    if instance.product:
        # Stock restoration disabled - use InventoryUnit.status instead
        logger.info(f"devolutionItem saved: {instance.id} - Stock tracking via InventoryUnit (not product.stock)")
    else:
        logger.warning(f"devolutionItem instance has no associated product: {instance}")

    # Check if the devolution and client exist
    if instance.devolution and instance.devolution.client:
        clientId = instance.devolution.client.id
        cliente = Client.objects.get(id=clientId)
        if instance.devolution.monedero == False:
            # Remove tier-based reward that was applied during the original sale
            try:
                tier_status = cliente.tier_status
                # First, get the tier that the sale qualified for (BEFORE devolution removal)
                # by calculating with the current sale amount (not the negative devolution)
                tier_before_devolution = tier_status.get_current_tier(include_current_sale_amount=float(instance.get_total))
                
                if tier_before_devolution:
                    # Use the reward percentage from the tier the sale qualified for
                    monedero_percentaje = float(tier_before_devolution.wallet_percentage) / 100
                else:
                    monedero_percentaje = 0
                    
                # Now recalculate tier AFTER removing devolution for future transactions
                tier_status.get_current_tier(include_current_sale_amount=-float(instance.get_total))
            except:
                monedero_percentaje = 0
            
            if monedero_percentaje > 0:
                # Remove the reward amount that was applied
                from decimal import Decimal
                reward_amount = Decimal(str(instance.get_total)) * Decimal(str(monedero_percentaje))
                cliente.monedero = Decimal(str(cliente.monedero)) - reward_amount
                if cliente.monedero < 0:
                    cliente.monedero = 0
                cliente.save()
                tier_name = tier_before_devolution.get_name_display() if tier_before_devolution else "None"
                logger.info(f"Removed tier-based reward from devolution client {clientId}: ${reward_amount:.2f} (Original Tier: {tier_name}, New 30d total: ${cliente.tier_status.last_30_days_sales:.2f})")
            else:
                logger.info(f"Devolution for client {clientId}: no reward to remove (tier < Bronze or below minimum)")

        else:
            # Wallet payment - nothing needed as it was subtracted during devolution
            pass
    else:
        logger.warning(f"devolutionItem instance has no associated devolution or client: {instance}")


@receiver(post_delete, sender=devolutionItem)
def OrderItemSignalDevolutionDelete(sender,instance,**kwargs):
    """
    Handle devolution item deletion and tier reward restoration.
    NOTE: Stock modification is DISABLED - inventory is now tracked via InventoryUnit status
    and displayed via the calculated Product.stock_ready_to_sale property.
    """
    if instance.product:
        # Stock modification disabled - use InventoryUnit.status instead
        logger.info(f"devolutionItem deleted: {instance.id} - Stock tracking via InventoryUnit (not product.stock)")
    else:
        logger.warning(f"devolutionItem instance has no associated product: {instance}")

    # Check if the devolution and client exist
    if instance.devolution and instance.devolution.client:
        clientId = instance.devolution.client.id
        cliente = Client.objects.get(id=clientId)
        
        # When a devolution item is deleted, reverse the reward removal
        # This means we ADD BACK the reward that was removed during the devolution post_save
        try:
            tier_status = cliente.tier_status
            # Recalculate tier as if the devolved item was re-added
            tier_status.get_current_tier(include_current_sale_amount=float(instance.get_total))
            monedero_percentaje = tier_status.get_wallet_percentage() / 100
        except:
            monedero_percentaje = 0
        
        if monedero_percentaje > 0:
            # Add back the reward that was removed
            reward_amount = float(instance.get_total) * monedero_percentaje
            cliente.monedero = float(cliente.monedero) + reward_amount
            cliente.save()
            tier_name = cliente.tier_status.tier.get_name_display() if cliente.tier_status.tier else "None"
            logger.info(f"Restored tier-based reward to devolution client {clientId}: ${reward_amount:.2f} (Tier: {tier_name})")
        else:
            logger.info(f"Devolution deleted for client {clientId}: no reward to restore (tier < Bronze)")

    else:
        logger.warning(f"devolutionItem instance has no associated devolution or client: {instance}")



class ClientTier(models.Model):
    TIER_CHOICES = [
        ('gold', 'Oro'),
        ('silver', 'Plata'),
        ('bronze', 'Bronce'),
    ]
    
    name = models.CharField(
        max_length=50,
        choices=TIER_CHOICES,
        unique=True,
        verbose_name='Nombre del nivel'
    )
    min_monthly_sales = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name='Monto mínimo de ventas mensuales',
        help_text='Monto mínimo de ventas necesario para mantener este nivel'
    )
    wallet_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        verbose_name='Porcentaje de recompensa al monedero',
        help_text='Porcentaje del monto de la venta que se agrega al monedero del cliente'
    )
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        return f'{self.get_name_display()} - Mín: ${self.min_monthly_sales} / Recompensa: {self.wallet_percentage}%'

    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(ClientTier, self).save(*args, **kwargs)

    class Meta:
        verbose_name = 'Nivel de cliente'
        verbose_name_plural = 'Niveles de cliente'
        ordering = ['-min_monthly_sales']


class ClientTierStatus(models.Model):
    client = models.OneToOneField(
        Client,
        on_delete=models.CASCADE,
        related_name='tier_status',
        verbose_name='Cliente'
    )
    tier = models.ForeignKey(
        ClientTier,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='Nivel actual',
        help_text='Se calcula automáticamente con el promedio de ventas de los últimos 30 días'
    )
    last_30_days_sales = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name='Ventas de los últimos 30 días',
        help_text='Total de ventas de los últimos 30 días'
    )
    last_calculated = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Último cálculo de nivel'
    )
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de creación')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Última actualización')

    def __str__(self):
        tier_name = self.tier.get_name_display() if self.tier else "Regular (Sin nivel)"
        return f'{self.client.name} - {tier_name}'

    def get_current_tier(self, include_current_sale_amount=0):
        """Calculate and return the current tier based on last 30 days sales
        
        Args:
            include_current_sale_amount: Amount of current sale to include in calculation
                                        (for the sale being processed now)
        """
        from datetime import timedelta
        from django.utils import timezone
        
        # Get all sales from last 30 days for this client
        thirty_days_ago = timezone.now() - timedelta(days=30)
        sales = Sale.objects.filter(
            client=self.client,
            date_created__gte=thirty_days_ago
        ).prefetch_related('saleitem_set')
        
        # Calculate total by iterating through items
        total_30_days = 0
        for sale in sales:
            for item in sale.saleitem_set.all():
                total_30_days += float(item.get_total)
        
        # Add the current sale amount (for the sale being processed now)
        total_30_days = float(total_30_days) + float(include_current_sale_amount)
        self.last_30_days_sales = total_30_days
        
        # Find appropriate tier based on total including current sale
        tiers = ClientTier.objects.all().order_by('-min_monthly_sales')
        assigned_tier = None
        
        for tier in tiers:
            if float(self.last_30_days_sales) >= float(tier.min_monthly_sales):
                assigned_tier = tier
                break
        
        self.tier = assigned_tier
        self.last_calculated = timezone.now()
        self.save()
        return assigned_tier

    def get_wallet_percentage(self):
        """Get the wallet reward percentage for the current tier"""
        if self.tier:
            return float(self.tier.wallet_percentage)
        return 0

    def save(self, *args, **kwargs):
        if self.date_created is None:
            self.date_created = timezone.localtime(timezone.now())
        self.last_updated = timezone.localtime(timezone.now())
        super(ClientTierStatus, self).save(*args, **kwargs)

    class Meta:
        verbose_name = 'Estado de nivel de cliente'
        verbose_name_plural = 'Estados de nivel de cliente'
        ordering = ['client']

class CajaConfig(models.Model):
    cutoff_time_mon = models.TimeField(
        default=timezone.datetime.strptime('17:30', '%H:%M').time(),
        verbose_name='Hora de corte lunes'
    )
    cutoff_time_tue = models.TimeField(
        default=timezone.datetime.strptime('17:30', '%H:%M').time(),
        verbose_name='Hora de corte martes'
    )
    cutoff_time_wed = models.TimeField(
        default=timezone.datetime.strptime('17:30', '%H:%M').time(),
        verbose_name='Hora de corte miércoles'
    )
    cutoff_time_thu = models.TimeField(
        default=timezone.datetime.strptime('17:30', '%H:%M').time(),
        verbose_name='Hora de corte jueves'
    )
    cutoff_time_fri = models.TimeField(
        default=timezone.datetime.strptime('17:30', '%H:%M').time(),
        verbose_name='Hora de corte viernes'
    )
    cutoff_time_sat = models.TimeField(
        default=timezone.datetime.strptime('15:00', '%H:%M').time(),
        verbose_name='Hora de corte sábado'
    )
    cutoff_time_sun = models.TimeField(
        default=timezone.datetime.strptime('17:30', '%H:%M').time(),
        verbose_name='Hora de corte domingo'
    )

    class Meta:
        verbose_name = 'Configuración de caja'
        verbose_name_plural = 'Configuración de caja'

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def get_cutoff_for_weekday(self, weekday):
        mapping = {
            0: self.cutoff_time_mon,
            1: self.cutoff_time_tue,
            2: self.cutoff_time_wed,
            3: self.cutoff_time_thu,
            4: self.cutoff_time_fri,
            5: self.cutoff_time_sat,
            6: self.cutoff_time_sun,
        }
        return mapping.get(weekday)


class CashRegisterSession(models.Model):
    statuses = [
        ('open', 'Abierta'),
        ('closed', 'Cerrada'),
    ]
    cashier = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, verbose_name='Cajero')
    opened_at = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de apertura')
    closed_at = models.DateTimeField(blank=True, null=True, verbose_name='Fecha de cierre')
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Fondo fijo de caja')
    carryover_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Efectivo post-corte (arrastre)')
    post_cutoff_cash = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Efectivo post-corte (va al siguiente día)')
    status = models.CharField(choices=statuses, max_length=20, default='open', verbose_name='Estado')
    effective_date = models.DateField(blank=True, null=True, verbose_name='Fecha efectiva')
    notes = models.TextField(blank=True, null=True, verbose_name='Notas')

    def __str__(self):
        return f'#{self.id} - {self.cashier} - {self.opened_at}'

    def save(self, *args, **kwargs):
        if self.opened_at is None:
            self.opened_at = timezone.localtime(timezone.now())
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = 'Sesión de caja'
        verbose_name_plural = 'Sesiones de caja'
        ordering = ['-opened_at']

    def expected_cash_total(self):
        from crm.models import Sale, Devolution
        qs = Sale.objects.filter(
            date_created__gte=self.opened_at,
            date_created__lt=self.closed_at or timezone.now(),
            payment_method='cash',
            status='completed',
        )
        cash_sales = qs.aggregate(total=Sum('total_amount'))['total'] or 0
        dev_total = sum(
            d.get_cart_total for d in Devolution.objects.filter(
                date_created__gte=self.opened_at,
                date_created__lt=self.closed_at or timezone.now(),
            )
        )
        return self.opening_balance + cash_sales - Decimal(str(dev_total))

    def expected_card_total(self):
        from crm.models import Sale
        qs = Sale.objects.filter(
            date_created__gte=self.opened_at,
            date_created__lt=self.closed_at or timezone.now(),
            payment_method='card',
            status='completed',
        )
        return qs.aggregate(total=Sum('total_amount'))['total'] or 0

    def expected_check_total(self):
        from crm.models import Sale
        qs = Sale.objects.filter(
            date_created__gte=self.opened_at,
            date_created__lt=self.closed_at or timezone.now(),
            payment_method='check',
            status='completed',
        )
        return qs.aggregate(total=Sum('total_amount'))['total'] or 0

    def total_expected(self):
        return self.expected_cash_total() + self.expected_card_total() + self.expected_check_total()

    def expected_sales_breakdown(self):
        from crm.models import Sale
        sales_in_range = Sale.objects.filter(
            date_created__gte=self.opened_at,
            date_created__lt=self.closed_at or timezone.now(),
            status='completed',
        )
        breakdown = sales_in_range.values('payment_method').annotate(
            total=Sum('total_amount'),
            count=Count('id'),
        )
        return {b['payment_method']: {'total': b['total'] or 0, 'count': b['count']} for b in breakdown}


class CashCount(models.Model):
    session = models.OneToOneField(CashRegisterSession, on_delete=models.CASCADE, related_name='cash_count', verbose_name='Sesión')

    bill_1000 = models.IntegerField(default=0, verbose_name='Billete de $1,000')
    bill_500 = models.IntegerField(default=0, verbose_name='Billete de $500')
    bill_200 = models.IntegerField(default=0, verbose_name='Billete de $200')
    bill_100 = models.IntegerField(default=0, verbose_name='Billete de $100')
    bill_50 = models.IntegerField(default=0, verbose_name='Billete de $50')
    bill_20 = models.IntegerField(default=0, verbose_name='Billete de $20')

    coin_10 = models.IntegerField(default=0, verbose_name='Moneda de $10')
    coin_5 = models.IntegerField(default=0, verbose_name='Moneda de $5')
    coin_2 = models.IntegerField(default=0, verbose_name='Moneda de $2')
    coin_1 = models.IntegerField(default=0, verbose_name='Moneda de $1')
    coin_50ctv = models.IntegerField(default=0, verbose_name='Moneda de 50 centavos')

    counted_card_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total contado en tarjeta')
    counted_check_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total contado en cheque')
    counted_credit_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Créditos entregados')

    counted_cash_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total contado en efectivo')
    total_counted = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total contado')

    expected_cash_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total esperado en efectivo')
    expected_card_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total esperado en tarjeta')
    expected_check_total = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Total esperado en cheque')

    cash_difference = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Diferencia en efectivo')
    total_difference = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Diferencia total')

    counted_at = models.DateTimeField(blank=True, null=True, verbose_name='Fecha del conteo')
    notes = models.TextField(blank=True, null=True, verbose_name='Notas')

    DENOMINATIONS = [
        ('bill_1000', 1000), ('bill_500', 500), ('bill_200', 200),
        ('bill_100', 100), ('bill_50', 50), ('bill_20', 20),
        ('coin_10', 10), ('coin_5', 5), ('coin_2', 2), ('coin_1', 1),
        ('coin_50ctv', 0.50),
    ]

    def calculate_cash_total(self):
        total = 0
        for field, value in self.DENOMINATIONS:
            count = getattr(self, field, 0) or 0
            total += count * value
        return Decimal(str(round(total, 2)))

    def save(self, *args, **kwargs):
        self.counted_cash_total = self.calculate_cash_total()
        self.total_counted = (
            self.counted_cash_total + self.counted_card_total
            + self.counted_check_total + self.counted_credit_total
        )
        self.cash_difference = self.counted_cash_total - self.expected_cash_total
        self.total_difference = self.total_counted - (
            self.expected_cash_total + self.expected_card_total + self.expected_check_total
        )
        if self.counted_at is None:
            self.counted_at = timezone.localtime(timezone.now())
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = 'Arqueo de caja'
        verbose_name_plural = 'Arqueos de caja'


class CashCountCredit(models.Model):
    cash_count = models.ForeignKey(CashCount, on_delete=models.CASCADE, related_name='credits', verbose_name='Arqueo de caja')
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Monto')
    note_number = models.CharField(max_length=100, verbose_name='Número de nota')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    def __str__(self):
        return f'{self.note_number} - ${self.amount}'

    class Meta:
        verbose_name = 'Crédito de cierre'
        verbose_name_plural = 'Créditos de cierre'
        ordering = ['id']



class UserCardAccess(models.Model):
    """Per-user click counter for dashboard cards."""
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='dashboard_card_accesses', verbose_name='Usuario')
    card_url = models.CharField(max_length=255, verbose_name='URL de la tarjeta')
    access_count = models.PositiveIntegerField(default=0, verbose_name='Veces usada')
    last_accessed = models.DateTimeField(auto_now=True, verbose_name='Último acceso')

    def __str__(self):
        return f'{self.user.username} · {self.card_url} ({self.access_count})'

    class Meta:
        verbose_name = 'Uso de tarjeta'
        verbose_name_plural = 'Usos de tarjetas'
        unique_together = ('user', 'card_url')
        ordering = ['-access_count', '-last_accessed']


@receiver(post_save, sender=Client)
def create_client_tier_status(sender, instance, created, **kwargs):
    """Automatically create ClientTierStatus when a new client is created"""
    if created:
        # Only create tier status for menudeo clients
        # Mayoreo (wholesale) clients don't get tier rewards
        if instance.tipo == 'menudeo':
            # Create tier status with no tier initially (None)
            # Client will qualify for tier only after making purchases
            ClientTierStatus.objects.get_or_create(
                client=instance,
                defaults={'tier': None, 'last_30_days_sales': 0}
            )
        else:
            logger.info(f"Skipped tier status creation for mayoreo client {instance.id}")
