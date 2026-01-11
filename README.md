# Yugma AI - Odoo Module

Odoo 19 module that integrates with the [Yugma AI Gateway](https://github.com/yugmatech/yugma-ai-gateway) FastAPI service.

## Features

- **API License Management** - Create and manage API licenses for customers
- **Credit System** - Track credit balances with 8 decimal precision
- **Usage Tracking** - Monitor API usage with cost, revenue, and profit calculations
- **Customer Portal** - Self-service portal for customers to view usage and credits
- **Real-time Sync** - Syncs usage data and credit balances from FastAPI gateway

## Architecture

```
┌─────────────────┐         ┌─────────────────┐
│   Odoo ERP      │ ◄─────► │  FastAPI        │
│   (This Module) │  Sync   │  AI Gateway     │
└─────────────────┘         └─────────────────┘
        │                           │
        │                           │
        ▼                           ▼
   PostgreSQL               AI Providers
   (yugma_ai_odoo)         (Gemini, OpenAI)
```

## Installation

1. Clone this repository into your Odoo addons directory
2. Update the addons list in Odoo
3. Install the `yugma_ai` module

## Configuration

1. Go to **Yugma AI → AI Gateway Settings**
2. Configure:
   - FastAPI Gateway URL (e.g., `https://ai.yugmatech.com`)
   - Admin API Key
   - API Provider Keys (Gemini, OpenAI)

3. Go to **Yugma AI → AI Models** to configure model pricing

## Menu Structure

- **Yugma AI**
  - API Licenses - Manage customer API keys
  - Usage Summary - Daily usage aggregates
  - Usage Logs - Per-request logs with cost/revenue
  - AI Gateway Settings - FastAPI connection settings
  - AI Models - Model-to-provider mapping and pricing

## Related Repository

- [Yugma AI Gateway (FastAPI)](https://github.com/yugmatech/yugma-ai-gateway) - The AI gateway backend

## License

Proprietary - Yugma Technologies
