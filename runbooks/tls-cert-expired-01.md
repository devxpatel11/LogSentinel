---
id: tls-cert-expired-01
component: tls
kind: distractor
title: TLS certificate expired
source_url: https://letsencrypt.org/docs/faq/
---

Symptoms: Clients fail with 'certificate has expired' or 'certificate verify failed'; browsers show a security warning; the error starts at one exact time for all clients and affects every endpoint behind that certificate.

Probable causes (most likely first): 1) the certificate passed its validity end date and was not renewed (Let's Encrypt certificates are valid for 90 days by default); 2) renewal ran but the server was not reloaded.

Checks: Read the certificate's notAfter date; check the renewal job's log; check whether the server serves the new file.

Safe remediation: Renew and reload; monitor expiry dates with an alert weeks ahead.
