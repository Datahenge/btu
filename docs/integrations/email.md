# Email integration

BTU sends task notifications through Frappe's email stack.

## Configuration (15.2+)

1. Create or select a Frappe **Email Account** (SMTP).
2. Set **BTU Configuration → Default Email Account**.
3. Set **Environment Prefix** for the subject prefix.

If **Default Email Account** is empty, BTU sends no notification emails. Saving BTU Configuration warns you about this.

Migration from legacy BTU SMTP fields runs on `bench migrate`.

## Failure vs email failure

A failure to **send** email does not mark the underlying task as failed — task outcome and delivery are separate.

See [Email on failure recipe](../recipes/email-on-failure.md).
