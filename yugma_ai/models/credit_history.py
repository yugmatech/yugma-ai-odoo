from odoo import models, fields, api


class CreditHistory(models.Model):
    """Track credit additions to API licenses"""
    _name = 'yugma.credit.history'
    _description = 'API Credit History'
    _order = 'create_date desc'
    
    license_id = fields.Many2one(
        'yugma.api.license',
        string='API License',
        required=True,
        ondelete='cascade',
    )
    
    # Credit info
    credits_added = fields.Float(
        string='Credits Added',
        required=True,
        digits=(16, 2),
    )
    balance_before = fields.Float(
        string='Balance Before',
        digits=(16, 2),
    )
    balance_after = fields.Float(
        string='Balance After',
        digits=(16, 2),
    )
    
    # Source references
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Sale Order',
        ondelete='set null',
    )
    invoice_id = fields.Many2one(
        'account.move',
        string='Invoice',
        ondelete='set null',
    )
    
    # Additional info
    source = fields.Selection([
        ('purchase', 'Purchase'),
        ('manual', 'Manual Adjustment'),
        ('refund', 'Refund'),
        ('bonus', 'Bonus'),
    ], string='Source', default='purchase')
    
    notes = fields.Text(string='Notes')
    
    # Computed display name
    display_name = fields.Char(compute='_compute_display_name', store=True)
    
    @api.depends('credits_added', 'create_date')
    def _compute_display_name(self):
        for record in self:
            date_str = record.create_date.strftime('%Y-%m-%d') if record.create_date else ''
            record.display_name = f"+{record.credits_added:.2f} credits ({date_str})"
