from odoo import models, fields, api
import requests
import secrets
import logging

_logger = logging.getLogger(__name__)


class ApiLicense(models.Model):
    _name = 'yugma.api.license'
    _description = 'Yugma AI API License'
    _order = 'create_date desc'
    _rec_name = 'display_name'

    # Basic info
    display_name = fields.Char(compute='_compute_display_name', store=True)
    name = fields.Char(string='Key Name', required=True, help='Label for this API key (e.g., Production, Testing, Mobile App)')
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, ondelete='cascade')
    license_key = fields.Char(string='API Key', readonly=True, copy=False)
    
    # Status
    is_active = fields.Boolean(string='Active', default=True)
    expiry_date = fields.Datetime(string='Expiry Date')
    
    # Credits
    credit_balance = fields.Float(string='Credit Balance (tokens)', default=0, digits=(16, 8))
    total_credits_purchased = fields.Float(string='Total Credits Purchased', default=0, digits=(16, 8))
    
    # Rate limits
    max_requests_per_minute = fields.Integer(string='Max Requests/Minute', default=10)
    max_requests_per_day = fields.Integer(string='Max Requests/Day', default=1000)
    
    # Usage tracking
    total_requests = fields.Integer(string='Total Requests', default=0, readonly=True)
    total_input_tokens = fields.Float(string='Total Input Tokens', default=0, readonly=True)
    total_output_tokens = fields.Float(string='Total Output Tokens', default=0, readonly=True)
    last_used = fields.Datetime(string='Last Used', readonly=True)
    
    # Revenue tracking (synced from FastAPI)
    total_our_cost = fields.Float(string='Total Our Cost', default=0, readonly=True, digits=(16, 6),
                                   help='What we paid to AI providers (Gemini/OpenAI)')
    total_customer_charge = fields.Float(string='Total Customer Charge', default=0, readonly=True, digits=(16, 6),
                                          help='What we charged the customer')
    total_profit = fields.Float(string='Total Profit', compute='_compute_profit', store=True, digits=(16, 6))
    
    # FastAPI sync
    fastapi_license_id = fields.Integer(string='FastAPI License ID', readonly=True)
    fastapi_synced = fields.Boolean(string='Synced to FastAPI', default=False)
    
    # Notes
    notes = fields.Text(string='Internal Notes')
    
    # Credit history
    credit_history_ids = fields.One2many(
        'yugma.credit.history',
        'license_id',
        string='Credit History',
    )
    
    @api.depends('partner_id', 'license_key', 'name')
    def _compute_display_name(self):
        for record in self:
            if record.name:
                record.display_name = f"{record.name} ({record.partner_id.name})"
            elif record.partner_id and record.license_key:
                record.display_name = f"{record.partner_id.name} - {record.license_key[:12]}..."
            elif record.partner_id:
                record.display_name = record.partner_id.name
            else:
                record.display_name = "New License"
    
    @api.depends('total_customer_charge', 'total_our_cost')
    def _compute_profit(self):
        for record in self:
            record.total_profit = record.total_customer_charge - record.total_our_cost
    
    @api.model_create_multi
    def create(self, vals_list):
        """Generate license key and sync to FastAPI on create"""
        for vals in vals_list:
            if not vals.get('license_key'):
                vals['license_key'] = 'yugma_' + secrets.token_hex(24)
        
        records = super().create(vals_list)
        records._sync_to_fastapi()
        return records
    
    def write(self, vals):
        """Sync to FastAPI on important changes"""
        result = super().write(vals)
        # Skip sync if we're pulling data FROM FastAPI (to avoid overwriting)
        if self.env.context.get('skip_sync'):
            return result
        sync_fields = ['is_active', 'credit_balance', 'max_requests_per_minute', 
                       'max_requests_per_day', 'expiry_date', 'name']
        if any(f in vals for f in sync_fields):
            self._sync_to_fastapi()
        return result
    
    def unlink(self):
        """Check for credits before delete and sync deletion to FastAPI"""
        from odoo.exceptions import UserError
        
        for record in self:
            # Check if license has remaining credits
            if record.credit_balance > 0:
                raise UserError(
                    f"Cannot delete API key '{record.name or record.license_key[:16]}...' because it has "
                    f"{int(record.credit_balance):,} credits remaining.\n\n"
                    "Please either:\n"
                    "• Disable the key instead (uncheck 'Active')\n"
                    "• Transfer credits to another key\n"
                    "• Contact support for assistance"
                )
            
            # Delete from FastAPI if synced
            if record.fastapi_license_id:
                record._delete_from_fastapi()
        
        return super().unlink()
    
    def _delete_from_fastapi(self):
        """Delete license from FastAPI gateway"""
        config = self._get_fastapi_config()
        
        for record in self:
            if not record.fastapi_license_id:
                continue
                
            try:
                headers = {
                    'X-Admin-Key': config['admin_key'],
                    'Content-Type': 'application/json'
                }
                
                response = requests.delete(
                    f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}",
                    headers=headers,
                    timeout=10
                )
                
                if response.status_code in [200, 204, 404]:
                    _logger.info(f"Deleted license {record.id} from FastAPI (ID: {record.fastapi_license_id})")
                else:
                    _logger.warning(f"Failed to delete license from FastAPI: {response.text}")
                    
            except Exception as e:
                _logger.warning(f"Could not delete license from FastAPI: {e}")
    
    def _get_fastapi_config(self):
        """Get FastAPI configuration from system parameters"""
        ICP = self.env['ir.config_parameter'].sudo()
        return {
            'url': ICP.get_param('yugma_ai.fastapi_url', 'http://127.0.0.1:8100'),
            'admin_key': ICP.get_param('yugma_ai.fastapi_admin_key', 'yugma_admin_key_change_me'),
        }
    
    def _sync_to_fastapi(self):
        """Sync license to FastAPI gateway"""
        config = self._get_fastapi_config()
        
        for record in self:
            try:
                headers = {
                    'X-Admin-Key': config['admin_key'],
                    'Content-Type': 'application/json'
                }
                
                data = {
                    'license_key': record.license_key,
                    'name': record.name,  # Key name/label
                    'customer_name': record.partner_id.name,
                    'customer_email': record.partner_id.email or '',
                    'is_active': record.is_active,
                    'max_requests_per_day': record.max_requests_per_day,
                    'max_requests_per_minute': record.max_requests_per_minute,
                    # NOTE: credit_balance is NOT synced from Odoo to FastAPI
                    # FastAPI manages credit deductions; Odoo only pulls via "Sync Usage"
                    'notes': f'Odoo ID: {record.id}',
                }
                
                if record.expiry_date:
                    data['expiry_date'] = record.expiry_date.isoformat()
                
                if record.fastapi_license_id:
                    # Update existing
                    response = requests.put(
                        f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}",
                        json=data,
                        headers=headers,
                        timeout=10
                    )
                else:
                    # Create new
                    response = requests.post(
                        f"{config['url']}/api/admin/licenses",
                        json=data,
                        headers=headers,
                        timeout=10
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        record.write({
                            'fastapi_license_id': result.get('id'),
                            'fastapi_synced': True
                        })
                
                if response.status_code == 200:
                    record.fastapi_synced = True
                    _logger.info(f"Synced license {record.license_key} to FastAPI")
                else:
                    _logger.warning(f"Failed to sync license: {response.text}")
                    
            except Exception as e:
                _logger.error(f"Error syncing license to FastAPI: {e}")
    
    def _sync_credit_balance_to_fastapi(self, new_balance):
        """Explicitly sync credit balance to FastAPI (for Add Credits)"""
        config = self._get_fastapi_config()
        
        for record in self:
            if not record.fastapi_license_id:
                continue
                
            try:
                headers = {
                    'X-Admin-Key': config['admin_key'],
                    'Content-Type': 'application/json'
                }
                
                # Only update credit_balance
                response = requests.patch(
                    f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}/credits",
                    json={'credit_balance': new_balance},
                    headers=headers,
                    timeout=10
                )
                
                if response.status_code == 200:
                    _logger.info(f"Synced credit balance {new_balance} to FastAPI for license {record.license_key}")
                else:
                    # Fallback: use PUT to update full license with new balance
                    data = {
                        'license_key': record.license_key,
                        'name': record.name,
                        'customer_name': record.partner_id.name,
                        'customer_email': record.partner_id.email or '',
                        'is_active': record.is_active,
                        'max_requests_per_day': record.max_requests_per_day,
                        'max_requests_per_minute': record.max_requests_per_minute,
                        'credit_balance': new_balance,  # Include credit balance for explicit update
                        'notes': f'Odoo ID: {record.id}',
                    }
                    if record.expiry_date:
                        data['expiry_date'] = record.expiry_date.isoformat()
                    
                    response = requests.put(
                        f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}",
                        json=data,
                        headers=headers,
                        timeout=10
                    )
                    if response.status_code == 200:
                        _logger.info(f"Synced credit balance {new_balance} via PUT to FastAPI")
                    else:
                        _logger.warning(f"Failed to sync credit balance: {response.text}")
                        
            except Exception as e:
                _logger.error(f"Error syncing credit balance to FastAPI: {e}")

    
    def action_sync_usage_from_fastapi(self):
        """Fetch usage data and credit balance from FastAPI"""
        from datetime import datetime
        config = self._get_fastapi_config()
        UsageSummary = self.env['yugma.api.usage.summary']
        
        for record in self:
            if not record.fastapi_license_id:
                continue
                
            try:
                headers = {'X-Admin-Key': config['admin_key']}
                
                # Fetch usage stats
                usage_response = requests.get(
                    f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}/usage",
                    headers=headers,
                    timeout=10
                )
                
                total_requests = 0
                total_input = 0
                total_output = 0
                daily_usage = []
                
                if usage_response.status_code == 200:
                    data = usage_response.json()
                    daily_usage = data.get('usage', [])
                    
                    total_requests = sum(d.get('total_requests', 0) for d in daily_usage)
                    total_input = sum(d.get('total_input_tokens', 0) for d in daily_usage)
                    total_output = sum(d.get('total_output_tokens', 0) for d in daily_usage)
                    
                    # Sync daily usage to Usage Summary model
                    for day_data in daily_usage:
                        date_str = day_data.get('date')
                        if not date_str:
                            continue
                        
                        usage_date = datetime.strptime(date_str, '%Y-%m-%d').date()
                        
                        # Find or create summary record for this date
                        existing = UsageSummary.search([
                            ('license_id', '=', record.id),
                            ('date', '=', usage_date)
                        ], limit=1)
                        
                        summary_vals = {
                            'license_id': record.id,
                            'date': usage_date,
                            'total_requests': day_data.get('total_requests', 0),
                            'total_input_tokens': day_data.get('total_input_tokens', 0),
                            'total_output_tokens': day_data.get('total_output_tokens', 0),
                            'total_cost': day_data.get('total_cost', 0),
                            'total_revenue': day_data.get('total_revenue', 0),
                        }
                        
                        if existing:
                            existing.write(summary_vals)
                        else:
                            UsageSummary.create(summary_vals)
                
                # Fetch individual usage logs (per-request history)
                UsageLog = self.env['yugma.api.usage']
                logs_response = requests.get(
                    f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}/logs?limit=500",
                    headers=headers,
                    timeout=30
                )
                
                if logs_response.status_code == 200:
                    logs_data = logs_response.json()
                    logs = logs_data.get('logs', [])
                    
                    for log in logs:
                        fastapi_log_id = log.get('id')
                        if not fastapi_log_id:
                            continue
                        
                        # Check if log already exists
                        existing_log = UsageLog.search([
                            ('fastapi_log_id', '=', fastapi_log_id)
                        ], limit=1)
                        
                        if existing_log:
                            continue  # Skip existing logs
                        
                        # Parse timestamp
                        timestamp_str = log.get('timestamp')
                        timestamp = None
                        if timestamp_str:
                            try:
                                timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                            except:
                                pass
                        
                        # Create new log entry
                        UsageLog.create({
                            'license_id': record.id,
                            'fastapi_log_id': fastapi_log_id,
                            'timestamp': timestamp,
                            'model_used': log.get('model', 'yugma-ai'),
                            'endpoint': log.get('endpoint', ''),
                            'input_tokens': log.get('input_tokens', 0),
                            'output_tokens': log.get('output_tokens', 0),
                            'cost': log.get('total_cost', 0),
                            'credits_used': log.get('credits_used', 0),
                            'revenue': log.get('total_revenue', 0),
                            'response_time_ms': log.get('response_time_ms', 0),
                            'status': log.get('status', 'success'),
                        })
                
                # Fetch license details (including credit_balance)
                license_response = requests.get(
                    f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}",
                    headers=headers,
                    timeout=10
                )
                
                credit_balance = record.credit_balance  # Keep current if fetch fails
                if license_response.status_code == 200:
                    license_data = license_response.json()
                    fetched_balance = license_data.get('credit_balance')
                    if fetched_balance is not None:
                        credit_balance = fetched_balance
                
                # Fetch revenue data (our cost, customer charge, profit)
                revenue_response = requests.get(
                    f"{config['url']}/api/admin/licenses/{record.fastapi_license_id}/revenue",
                    headers=headers,
                    timeout=10
                )
                
                total_our_cost = 0
                total_customer_charge = 0
                if revenue_response.status_code == 200:
                    revenue_data = revenue_response.json()
                    total_our_cost = revenue_data.get('total_our_cost', 0)
                    total_customer_charge = revenue_data.get('total_customer_charge', 0)
                
                # Use skip_sync to avoid pushing this data back to FastAPI
                record.with_context(skip_sync=True).write({
                    'total_requests': total_requests,
                    'total_input_tokens': total_input,
                    'total_output_tokens': total_output,
                    'credit_balance': credit_balance,
                    'total_our_cost': total_our_cost,
                    'total_customer_charge': total_customer_charge,
                })
                _logger.info(f"Synced usage, credits, and revenue for license {record.license_key}")
                    
            except Exception as e:
                _logger.error(f"Error fetching from FastAPI: {e}")
    
    def action_regenerate_key(self):
        """Regenerate API key"""
        self.ensure_one()
        old_key = self.license_key
        self.license_key = 'yugma_' + secrets.token_hex(24)
        self._sync_to_fastapi()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'API Key Regenerated',
                'message': f'Old key ({old_key[:12]}...) has been replaced.',
                'type': 'success',
            }
        }
    
    def action_add_credits(self):
        """Open wizard to add credits"""
        return {
            'type': 'ir.actions.act_window',
            'name': 'Add Credits',
            'res_model': 'yugma.api.license.add.credits.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_license_id': self.id}
        }


class ApiLicenseAddCreditsWizard(models.TransientModel):
    _name = 'yugma.api.license.add.credits.wizard'
    _description = 'Add Credits Wizard'
    
    license_id = fields.Many2one('yugma.api.license', string='License', required=True)
    credits_to_add = fields.Float(string='Credits to Add (tokens)', required=True, default=100000)
    reason = fields.Char(string='Reason')
    
    def action_add_credits(self):
        """Add credits to the license and sync to FastAPI"""
        self.ensure_one()
        new_balance = self.license_id.credit_balance + self.credits_to_add
        
        # Update Odoo
        self.license_id.with_context(skip_sync=True).write({
            'credit_balance': new_balance,
            'total_credits_purchased': self.license_id.total_credits_purchased + self.credits_to_add,
        })
        
        # Explicitly sync credit balance to FastAPI
        self.license_id._sync_credit_balance_to_fastapi(new_balance)
        
        return {'type': 'ir.actions.act_window_close'}
