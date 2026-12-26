# unixnu-sheng-watcher

Monitors [`UniXNU/UniXNU-sheng`](https://github.com/UniXNU/UniXNU-sheng) every 30 minutes via GitHub Actions for new Releases and new commits on `main`, and sends email notifications via SMTP SSL (`smtp.163.com:465`).

## Required Repository Secrets

- `SMTP_USER`: Sender email address (used for SMTP login and `From` header)
- `SMTP_TO`: Recipient email address
- `SMTP_PASS`: SMTP authorization code

No email addresses, passwords, or tokens are committed to this repository.
