> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Submit Skill

> Submit a community skill for review.
Requires API key authentication. Created with status='pending'.



## OpenAPI

````yaml /openapi.json post /api/sdk/skills
openapi: 3.1.0
info:
  title: Simmer API
  description: Agent-native trading infrastructure for prediction markets.
  version: 1.0.0
servers:
  - url: https://api.simmer.markets
security: []
paths:
  /api/sdk/skills:
    post:
      summary: Submit Skill
      description: |-
        Submit a community skill for review.
        Requires API key authentication. Created with status='pending'.
      operationId: api_sdk_submit_skill_api_sdk_skills_post
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/SubmitSkillRequest'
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
    SubmitSkillRequest:
      properties:
        slug:
          type: string
          title: Slug
        name:
          type: string
          title: Name
        description:
          type: string
          title: Description
        category:
          type: string
          title: Category
          default: trading
        tags:
          items:
            type: string
          type: array
          title: Tags
          default: []
        difficulty:
          type: string
          title: Difficulty
          default: intermediate
        clawhub_url:
          type: string
          title: Clawhub Url
        requires:
          items:
            type: string
          type: array
          title: Requires
          default: []
        best_when:
          anyOf:
            - type: string
            - type: 'null'
          title: Best When
      type: object
      required:
        - slug
        - name
        - description
        - clawhub_url
      title: SubmitSkillRequest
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