# Code Signing — Setup Guide

Signing the Nexus `.exe` with an Authenticode certificate is what makes the
binary **tamper-evident**: Windows verifies the signature on launch, and any
modification (patching out a license check, rebuilding "an app like ours" under
our name) invalidates it. It also removes the "Unknown publisher" SmartScreen
warning that scares off non-technical users.

This is the real anti-tamper mechanism. A self-hash check written in the app
would be trivially patched out of a decompiled build, so we rely on Authenticode
instead.

---

## Important: you can no longer download a `.pfx` for a new cert

Since June 2023, the CA/Browser Forum requires the private key of **all** new
code-signing certificates (OV and EV alike) to live on certified hardware — a
USB token (OV/EV) or an HSM / cloud key service. **You cannot export a new
standard cert as a `.pfx` file.**

That changes which signing route works:

| Route | Private key | Works with `.pfx`-in-secrets CI step? |
|---|---|---|
| **Cloud signing service** (recommended) | Vendor HSM, used via API | No — uses a signing action instead |
| Legacy `.pfx` you already own (issued pre-June 2023) | A file you hold | Yes |
| New OV/EV USB token | Physical token | No — can't sign on a cloud runner without the token plugged in |

**For a cloud CI build like ours, pick a cloud signing service.** A USB-token
cert cannot sign on a GitHub-hosted Windows runner (nothing to plug the token
into).

---

## Recommended: Azure Trusted Signing

The cheapest modern option that works cleanly with GitHub Actions. Microsoft runs
the HSM; there is no token to manage and nothing to export.

- **Cost:** ~$10/month (USD) on a pay-as-you-go Azure subscription.
- **Trust:** publicly trusted; SmartScreen reputation accrues as downloads grow
  (same as a standard OV cert). Not instant-clean like a legacy EV cert, but it
  gets there and is far cheaper.
- **No hardware**, no `.pfx`, no secrets holding a private key.

### Steps

1. **Create an Azure account** and a pay-as-you-go subscription at
   https://portal.azure.com (needs a credit card).
2. In the portal, search **"Trusted Signing"** and create a **Trusted Signing
   Account** (pick a region close to you).
3. Create an **Identity Validation**:
   - *Organization* (needs a business with ~3+ years of verifiable existence), or
   - *Individual* (personal identity verification).
   This validation is the step that takes time — hours to a few business days.
4. Once validated, create a **Certificate Profile** under the account. Note the
   **account name**, **profile name**, and the account's **endpoint URL**
   (e.g. `https://eus.codesigning.azure.net/`).
5. Create a service principal for CI (Azure AD → App registration) and give it
   the **Trusted Signing Certificate Profile Signer** role on the account. Record
   its **tenant ID**, **client ID**, and a **client secret**.

### Repo secrets to set (Settings → Secrets and variables → Actions)

| Secret | Value |
|---|---|
| `AZURE_TENANT_ID` | service principal tenant ID |
| `AZURE_CLIENT_ID` | service principal client ID |
| `AZURE_CLIENT_SECRET` | service principal client secret |
| `AZURE_SIGNING_ENDPOINT` | account endpoint URL |
| `AZURE_SIGNING_ACCOUNT` | Trusted Signing account name |
| `AZURE_SIGNING_PROFILE` | certificate profile name |

> The signing step in `.github/workflows/nuitka-build.yml` currently implements
> the **legacy `.pfx`** path. If you choose Azure Trusted Signing (recommended),
> ask Claude to swap it for the `azure/trusted-signing-action` — it's a one-step
> change that reads the six secrets above.

---

## Alternative A: legacy `.pfx` you already own

Only if you were issued a code-signing cert **before June 2023** and still hold
the exportable `.pfx`. This matches the signing step already in the workflow.

1. Base64-encode the `.pfx`:
   - PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("cert.pfx")) > cert.txt`
   - macOS/Linux: `base64 -w0 cert.pfx > cert.txt`
2. Set repo secrets:

| Secret | Value |
|---|---|
| `WINDOWS_CERT_PFX_BASE64` | contents of `cert.txt` |
| `WINDOWS_CERT_PASSWORD` | the `.pfx` password |

3. The build signs and timestamps automatically. No secrets → unsigned exe, build
   still succeeds.

---

## Alternative B: other cloud signing services

Equivalent to Azure Trusted Signing; pick on price/validation:

- **SSL.com eSigner** — OV ~$250+/yr, EV available; API/cloud signing.
- **DigiCert KeyLocker** — enterprise, HSM-backed cloud signing.
- **Certum** (open-source / individual) — cheaper individual certs, cloud or token.

Each provides its own GitHub Action or a `signtool` dlib plugin. Same idea:
secrets hold API credentials, never a private key.

---

## What signing does and does not do

- **Does:** prove the exe came from you and is unmodified; remove "Unknown
  publisher"; make tampering detectable by the OS.
- **Does not:** encrypt or hide the code (that's Nuitka's job), stop a determined
  reverser from reading logic, or replace a server-side license check for
  stopping unpaid use.

Signing is one layer. The revenue protection that actually matters — license key
+ hardware fingerprint + periodic server check — is separate and still to build.
