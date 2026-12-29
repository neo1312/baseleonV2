from django.db import models


class PrintJob(models.Model):
    """A queued print job for the tablet print bridge (Bluetooth SPP)."""

    JOB_TICKET = 'ticket'
    JOB_LABEL = 'label'
    JOB_TYPES = [
        (JOB_TICKET, 'Ticket'),
        (JOB_LABEL, 'Etiqueta'),
    ]

    STATUS_PENDING = 'pending'
    STATUS_PROCESSING = 'processing'
    STATUS_DONE = 'done'
    STATUS_FAILED = 'failed'
    STATUSES = [
        (STATUS_PENDING, 'Pendiente'),
        (STATUS_PROCESSING, 'Procesando'),
        (STATUS_DONE, 'Listo'),
        (STATUS_FAILED, 'Falló'),
    ]

    job_type = models.CharField(max_length=10, choices=JOB_TYPES, default=JOB_TICKET, verbose_name='Tipo de trabajo')
    ticket_type = models.CharField(max_length=20, blank=True, default='', verbose_name='Tipo de ticket')
    ref_id = models.IntegerField(null=True, blank=True, verbose_name='ID de referencia')
    value = models.CharField(max_length=255, blank=True, default='', verbose_name='Valor')
    copies = models.PositiveIntegerField(default=1, verbose_name='Copias')
    blank = models.BooleanField(default=False, verbose_name='En blanco')
    status = models.CharField(max_length=12, choices=STATUSES, default=STATUS_PENDING, verbose_name='Estado')
    error = models.TextField(blank=True, default='', verbose_name='Error')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    claimed_at = models.DateTimeField(null=True, blank=True, verbose_name='Tomado el')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Última actualización')

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.job_type} #{self.pk} [{self.status}]'
