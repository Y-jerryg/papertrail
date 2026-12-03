---
id: schema_retry
version: v1
description: Sent once by the LLM gateway after a structured reply failed its schema. The gateway places the rejected reply right before this message.
---
Your previous reply could not be accepted because it does not match the required {schema_name} JSON schema.
The validator reported:
{error}
Reply again with one JSON object that matches the schema exactly. Fill every field the schema requires, use null only where the schema allows it, never write placeholders such as "N/A", and put no text outside the JSON object.
