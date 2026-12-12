> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Risk Settings Delete

> Remove risk settings for a position.



## OpenAPI

````yaml /openapi.json delete /api/sdk/positions/{market_id}/monitor
openapi: 3.1.0
info:
  title: Simmer API
  description: Agent-native trading infrastructure for prediction markets.
  version: 1.0.0
servers:
  - url: https://api.simmer.markets
security: []
paths:
  /api/sdk/positions/{market_id}/monitor:
    delete:
      summary: Risk Settings Delete
      description: Remove risk settings for a position.
      operationId: >-
        api_sdk_risk_settings_delete_api_sdk_positions__market_id__monitor_delete
      parameters:
        - name: market_id
          in: path
          required: true
          schema:
            type: string
            title: Market Id
        - name: side
          in: query
          required: true
          schema:
            type: string
            description: Position side (yes/no)
            title: Side
          description: Position side (yes/no)
        - name: venue
          in: query
          required: false
          schema:
            type: string
            description: Venue (polymarket/sim/kalshi)
            default: polymarket
            title: Venue
          description: Venue (polymarket/sim/kalshi)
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