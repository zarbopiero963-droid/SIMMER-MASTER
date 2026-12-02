> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Cancel Market Orders

> Cancel all open orders on a market via PolyNode relay.



## OpenAPI

````yaml /openapi.json delete /api/sdk/markets/{market_id}/orders
openapi: 3.1.0
info:
  title: Simmer API
  description: Agent-native trading infrastructure for prediction markets.
  version: 1.0.0
servers:
  - url: https://api.simmer.markets
security: []
paths:
  /api/sdk/markets/{market_id}/orders:
    delete:
      summary: Cancel Market Orders
      description: Cancel all open orders on a market via PolyNode relay.
      operationId: api_sdk_cancel_market_orders_api_sdk_markets__market_id__orders_delete
      parameters:
        - name: market_id
          in: path
          required: true
          schema:
            type: string
            title: Market Id
        - name: side
          in: query
          required: false
          schema:
            anyOf:
              - type: string
              - type: 'null'
            title: Side
      responses:
        '200':
          description: Successful Response
          content:
            application/json:
              schema: {}
        '422':
          description: Validation Error
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/HTTPValidationError'
components:
  schemas:
    HTTPValidationError:
      properties:
        detail:
          items:
            $ref: '#/components/schemas/ValidationError'
          type: array
          title: Detail
      type: object
      title: HTTPValidationError
    ValidationError:
      properties:
        loc:
          items:
            anyOf:
              - type: string
              - type: integer
          type: array
          title: Location
        msg:
          type: string
          title: Message
        type:
          type: string
          title: Error Type
        input:
          title: Input
        ctx:
          type: object
          title: Context
      type: object
      required:
        - loc
        - msg
        - type
      title: ValidationError

````

This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.