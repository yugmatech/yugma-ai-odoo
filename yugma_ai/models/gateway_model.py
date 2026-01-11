from odoo import models, fields, api
from odoo.exceptions import UserError
import requests
import logging

_logger = logging.getLogger(__name__)


class GatewayModel(models.Model):
    _name = 'yugma.gateway.model'
    _description = 'AI Gateway Model'
    _order = 'id'
    _rec_name = 'name'
    
    # Sync tracking
    fastapi_model_id = fields.Integer(string='FastAPI ID', readonly=True, index=True)
    
    # Model configuration
    name = fields.Char(string='Model Name', required=True)
    gemini_model = fields.Char(string='Gemini Backend', default='gemini-2.0-flash')
    openai_model = fields.Char(string='OpenAI Backend', default='gpt-4o-mini')
    description = fields.Text(string='Description')
    
    # Cost (what you pay)
    cost_input_per_1m = fields.Float(string='Cost Input/1M ($)', digits=(10, 4), default=0.10)
    cost_output_per_1m = fields.Float(string='Cost Output/1M ($)', digits=(10, 4), default=0.40)
    
    # Credit pricing (what customer pays)
    input_credits_per_1m = fields.Float(string='Input Credits/1M', digits=(10, 2), default=1000)
    output_credits_per_1m = fields.Float(string='Output Credits/1M', digits=(10, 2), default=4000)
    
    is_active = fields.Boolean(string='Active', default=True)
    
    def _get_fastapi_config(self):
        """Get FastAPI configuration from system parameters"""
        ICP = self.env['ir.config_parameter'].sudo()
        base_url = ICP.get_param('yugma_ai.fastapi_url', 'http://localhost:8100')
        # Ensure URL ends with /api for admin endpoints
        if not base_url.endswith('/api'):
            base_url = base_url.rstrip('/') + '/api'
        return {
            'url': base_url,
            'admin_key': ICP.get_param('yugma_ai.fastapi_admin_key', ''),
        }
    
    @api.model
    def action_sync_from_fastapi(self):
        """Fetch all models from FastAPI and sync to Odoo"""
        config = self._get_fastapi_config()
        
        if not config['admin_key']:
            raise UserError("FastAPI admin key not configured")
        
        headers = {'X-Admin-Key': config['admin_key']}
        
        try:
            response = requests.get(
                f"{config['url']}/admin/models",
                headers=headers,
                timeout=10
            )
            
            if response.status_code == 200:
                models_data = response.json()
                
                for model_data in models_data:
                    fastapi_id = model_data.get('id')
                    existing = self.search([('fastapi_model_id', '=', fastapi_id)], limit=1)
                    
                    vals = {
                        'fastapi_model_id': fastapi_id,
                        'name': model_data.get('display_name'),
                        'gemini_model': model_data.get('gemini_model'),
                        'openai_model': model_data.get('openai_model'),
                        'description': model_data.get('description'),
                        'cost_input_per_1m': model_data.get('cost_input_per_1m', 0.10),
                        'cost_output_per_1m': model_data.get('cost_output_per_1m', 0.40),
                        'input_credits_per_1m': model_data.get('input_credits_per_1m', 1000),
                        'output_credits_per_1m': model_data.get('output_credits_per_1m', 4000),
                        'is_active': model_data.get('is_active', True),
                    }
                    
                    if existing:
                        existing.write(vals)
                    else:
                        self.create(vals)
                
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': 'Success',
                        'message': f'Synced {len(models_data)} models from FastAPI',
                        'type': 'success',
                    }
                }
            else:
                raise UserError(f"Failed to fetch models: {response.text}")
                
        except requests.RequestException as e:
            raise UserError(f"Connection error: {str(e)}")
    
    def _sync_to_fastapi(self, action='create'):
        """Sync model to FastAPI"""
        self.ensure_one()
        config = self._get_fastapi_config()
        
        if not config['admin_key']:
            return
        
        headers = {
            'X-Admin-Key': config['admin_key'],
            'Content-Type': 'application/json'
        }
        
        payload = {
            'display_name': self.name,
            'gemini_model': self.gemini_model,
            'openai_model': self.openai_model,
            'description': self.description or '',
            'cost_input_per_1m': self.cost_input_per_1m,
            'cost_output_per_1m': self.cost_output_per_1m,
            'input_credits_per_1m': self.input_credits_per_1m,
            'output_credits_per_1m': self.output_credits_per_1m,
            'is_active': self.is_active,
        }
        
        try:
            if action == 'create':
                response = requests.post(
                    f"{config['url']}/admin/models",
                    headers=headers,
                    json=payload,
                    timeout=10
                )
                if response.status_code == 200:
                    data = response.json()
                    self.fastapi_model_id = data.get('id')
            elif action == 'update' and self.fastapi_model_id:
                requests.put(
                    f"{config['url']}/admin/models/{self.fastapi_model_id}",
                    headers=headers,
                    json=payload,
                    timeout=10
                )
            elif action == 'delete' and self.fastapi_model_id:
                requests.delete(
                    f"{config['url']}/admin/models/{self.fastapi_model_id}",
                    headers=headers,
                    timeout=10
                )
        except Exception as e:
            _logger.error(f"Failed to sync model to FastAPI: {e}")
    
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            if not record.fastapi_model_id:
                record._sync_to_fastapi('create')
        return records
    
    def write(self, vals):
        result = super().write(vals)
        for record in self:
            if record.fastapi_model_id:
                record._sync_to_fastapi('update')
        return result
    
    def unlink(self):
        for record in self:
            record._sync_to_fastapi('delete')
        return super().unlink()
