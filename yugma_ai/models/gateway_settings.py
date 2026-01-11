from odoo import models, fields, api
from odoo.exceptions import UserError
import requests
import logging

_logger = logging.getLogger(__name__)


class GatewaySettings(models.Model):
    _name = 'yugma.gateway.settings'
    _description = 'AI Gateway Settings'
    _rec_name = 'id'
    
    # API Keys (stored locally for display, synced with FastAPI)
    gemini_api_key = fields.Char(string='Gemini API Key')
    openai_api_key = fields.Char(string='OpenAI API Key')
    
    # Pricing
    sell_price_input_per_1m = fields.Float(string='Sell Price Input (per 1M)', digits=(10, 4), default=1.50)
    sell_price_output_per_1m = fields.Float(string='Sell Price Output (per 1M)', digits=(10, 4), default=5.00)
    
    # Rate Limits
    global_max_requests_per_minute = fields.Integer(string='Max Requests/Minute', default=10)
    global_max_requests_per_day = fields.Integer(string='Max Requests/Day', default=1000)
    global_max_tokens_per_day = fields.Integer(string='Max Tokens/Day', default=100000)
    
    # Sync status
    last_sync = fields.Datetime(string='Last Synced', readonly=True)
    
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
    
    def _mask_key(self, key):
        """Mask API key for display"""
        if not key or len(key) < 8:
            return "Not configured"
        return key[:4] + "..." + key[-4:]
    
    def action_fetch_settings(self):
        """Fetch settings from FastAPI"""
        self.ensure_one()
        config = self._get_fastapi_config()
        
        if not config['admin_key']:
            raise UserError("FastAPI admin key not configured")
        
        headers = {'X-Admin-Key': config['admin_key']}
        
        try:
            response = requests.get(
                f"{config['url']}/admin/settings",
                headers=headers,
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                self.write({
                    'gemini_api_key': data.get('gemini_api_key', 'Not configured'),
                    'openai_api_key': data.get('openai_api_key', 'Not configured'),
                    'sell_price_input_per_1m': data.get('sell_price_input_per_1m', 1.50),
                    'sell_price_output_per_1m': data.get('sell_price_output_per_1m', 5.00),
                    'global_max_requests_per_minute': data.get('global_max_requests_per_minute', 10),
                    'global_max_requests_per_day': data.get('global_max_requests_per_day', 1000),
                    'global_max_tokens_per_day': data.get('global_max_tokens_per_day', 100000),
                    'last_sync': fields.Datetime.now(),
                })
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': 'Success',
                        'message': 'Settings fetched from FastAPI',
                        'type': 'success',
                    }
                }
            else:
                raise UserError(f"Failed to fetch settings: {response.text}")
                
        except requests.RequestException as e:
            raise UserError(f"Connection error: {str(e)}")
    
    def action_save_settings(self):
        """Save settings to FastAPI"""
        self.ensure_one()
        config = self._get_fastapi_config()
        
        if not config['admin_key']:
            raise UserError("FastAPI admin key not configured")
        
        headers = {
            'X-Admin-Key': config['admin_key'],
            'Content-Type': 'application/json'
        }
        
        # Build update payload (only non-masked values)
        payload = {
            'sell_price_input_per_1m': self.sell_price_input_per_1m,
            'sell_price_output_per_1m': self.sell_price_output_per_1m,
            'global_max_requests_per_minute': self.global_max_requests_per_minute,
            'global_max_requests_per_day': self.global_max_requests_per_day,
            'global_max_tokens_per_day': self.global_max_tokens_per_day,
        }
        
        # Only include API keys if they look like real keys (not masked)
        if self.gemini_api_key and '...' not in self.gemini_api_key:
            payload['gemini_api_key'] = self.gemini_api_key
        if self.openai_api_key and '...' not in self.openai_api_key:
            payload['openai_api_key'] = self.openai_api_key
        
        try:
            response = requests.put(
                f"{config['url']}/admin/settings",
                headers=headers,
                json=payload,
                timeout=10
            )
            
            if response.status_code == 200:
                self.last_sync = fields.Datetime.now()
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': 'Success',
                        'message': 'Settings saved to FastAPI',
                        'type': 'success',
                    }
                }
            else:
                raise UserError(f"Failed to save settings: {response.text}")
                
        except requests.RequestException as e:
            raise UserError(f"Connection error: {str(e)}")
    
    def action_fetch_models(self):
        """Fetch models from FastAPI"""
        self.ensure_one()
        return self.env['yugma.gateway.model'].action_sync_from_fastapi()
    
    @api.model
    def get_or_create_settings(self):
        """Get existing settings record or create one"""
        settings = self.search([], limit=1)
        if not settings:
            settings = self.create({})
        return settings
