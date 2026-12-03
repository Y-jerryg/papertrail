---
id: check_retry
version: v1
description: Sent once by a node after a structured reply that fitted its schema broke a rule that code checks (step 06 - an idea citing an evidence id that does not exist, a novelty verdict naming a key that was not shown). The node passes its previous reply, as JSON, right before this message through the gateway's follow-up messages; it is not a prompt of its own.
---
Your previous reply could not be accepted as it is. Code that checks it against the task found these problems:
{problems}
Reply again with the complete answer as one JSON object in the same format. Fix these problems and keep everything else as it was.
