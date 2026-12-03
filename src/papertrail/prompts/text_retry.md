---
id: text_retry
version: v1
description: Sent once by a node after a plain-text reply broke a rule that code checks (step 07 - a section with bullet lists or headings, a length far outside its word budget, citation keys outside its evidence, a result claim in a planned section; an abstract with citation markers or more than one paragraph). The node passes its previous reply right before this message through the gateway's follow-up messages; it is not a prompt of its own. The plain-text counterpart of check_retry.
---
Your previous reply could not be accepted as it is. Code that checks it found these problems:
{problems}
Write the text again in full. Fix these problems and keep everything else as it was, including the citation markers that are allowed. Return only the text.
