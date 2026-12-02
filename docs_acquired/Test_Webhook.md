> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Test Webhook

> Send a test payload to all active webhook subscriptions.



## OpenAPI

````yaml /openapi.json post /api/sdk/webhooks/test
openapi: 3.1.0
info:
  title: Simmer API
  description: Agent-native trading infrastructure for prediction markets.
  version: 1.0.0
servers:
  - url: https://api.simmer.markets
security: []
paths:
  /api/sdk/webhooks/test:
    post:
      tags:
        - sdk-webhooks
      summary: Test Webhook
      description: Send a test payload to all active webhook subscriptions.
      operationId: api_test_webhook_api_sdk_webhooks_test_post
      responses:
        '200':
          description: Successful Response
          content:
            application/json:
              schema: {}

````

This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.