> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Cancel All Orders

> Cancel all open orders across all markets via PolyNode relay.



## OpenAPI

````yaml /openapi.json delete /api/sdk/orders
openapi: 3.1.0
info:
  title: Simmer API
  description: Agent-native trading infrastructure for prediction markets.
  version: 1.0.0
servers:
  - url: https://api.simmer.markets
security: []
paths:
  /api/sdk/orders:
    delete:
      summary: Cancel All Orders
      description: Cancel all open orders across all markets via PolyNode relay.
      operationId: api_sdk_cancel_all_orders_api_sdk_orders_delete
      responses:
        '200':
          description: Successful Response
          content:
            application/json:
              schema: {}

````

This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.