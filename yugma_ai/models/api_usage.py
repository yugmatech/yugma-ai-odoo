from odoo import models, fields, api


class ApiUsageLog(models.Model):
    _name = 'yugma.api.usage'
    _description = 'API Usage Log'
    _order = 'timestamp desc'
    
    license_id = fields.Many2one('yugma.api.license', string='License', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', related='license_id.partner_id', store=True)
    
    # FastAPI sync tracking
    fastapi_log_id = fields.Integer(string='FastAPI Log ID', readonly=True, index=True)
    
    timestamp = fields.Datetime(string='Timestamp', default=fields.Datetime.now)
    model_used = fields.Char(string='Model Used')
    endpoint = fields.Char(string='Endpoint')
    
    input_tokens = fields.Integer(string='Input Tokens')
    output_tokens = fields.Integer(string='Output Tokens')
    total_tokens = fields.Integer(string='Total Tokens', compute='_compute_total', store=True)
    
    cost = fields.Float(string='Cost ($)', digits=(16, 8))
    credits_used = fields.Float(string='Credits Used', digits=(16, 8))
    revenue = fields.Float(string='Revenue ($)', digits=(16, 8))
    profit = fields.Float(string='Profit ($)', compute='_compute_profit', store=True, digits=(16, 8))
    
    response_time_ms = fields.Integer(string='Response Time (ms)')
    
    provider = fields.Selection([
        ('gemini', 'Gemini'),
        ('openai', 'OpenAI'),
    ], string='Provider Used')
    
    status = fields.Selection([
        ('success', 'Success'),
        ('error', 'Error'),
    ], string='Status', default='success')
    
    @api.depends('input_tokens', 'output_tokens')
    def _compute_total(self):
        for record in self:
            record.total_tokens = (record.input_tokens or 0) + (record.output_tokens or 0)
    
    @api.depends('revenue', 'cost')
    def _compute_profit(self):
        for record in self:
            record.profit = (record.revenue or 0) - (record.cost or 0)


class ApiUsageSummary(models.Model):
    _name = 'yugma.api.usage.summary'
    _description = 'Daily Usage Summary'
    _order = 'date desc'
    
    license_id = fields.Many2one('yugma.api.license', string='License', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', related='license_id.partner_id', store=True)
    
    date = fields.Date(string='Date', required=True)
    
    total_requests = fields.Integer(string='Total Requests')
    total_input_tokens = fields.Float(string='Total Input Tokens')
    total_output_tokens = fields.Float(string='Total Output Tokens')
    
    total_cost = fields.Float(string='Total Cost ($)', digits=(16, 8))
    total_revenue = fields.Float(string='Total Revenue ($)', digits=(16, 8))
    total_profit = fields.Float(string='Total Profit ($)', compute='_compute_profit', store=True, digits=(16, 8))
    
    @api.depends('total_revenue', 'total_cost')
    def _compute_profit(self):
        for record in self:
            record.total_profit = (record.total_revenue or 0) - (record.total_cost or 0)
