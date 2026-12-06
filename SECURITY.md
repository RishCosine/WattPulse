# Security & Authenticity Policy

## Official Download Sources
Only download **WattPulse** installers and source code from the official repository:

- **GitHub Repository:** https://github.com/RishCosine/WattPulse
- **Official Releases:** https://github.com/RishCosine/WattPulse/releases

If you see WattPulse hosted or sold elsewhere under another publisher name, it is an unauthorized copy. Please report it to **farishsyahmi2004@gmail.com**.

## Verifying Official Release Integrity (SHA-256)
Every official GitHub release includes a `SHA256SUMS.txt` file containing the exact SHA-256 cryptographic hashes of `WattPulse-Setup.exe` and `WattPulse-Windows-x64.zip`.

After downloading a release on Windows, run in PowerShell:

```powershell
Get-FileHash .\WattPulse-Setup.exe -Algorithm SHA256
Get-FileHash .\WattPulse-Windows-x64.zip -Algorithm SHA256
```

Compare the output hash against the corresponding line in `SHA256SUMS.txt` on the official release page before running.

## Reporting Vulnerabilities or Copyright Infringement
- **Security Issues / Bugs:** Email [farishsyahmi2004@gmail.com](mailto:farishsyahmi2004@gmail.com) with `[WattPulse Security]` in the subject line.
- **Unauthorized Redistribution / DMCA / Clones:** Email [farishsyahmi2004@gmail.com](mailto:farishsyahmi2004@gmail.com) with links or details of the unauthorized copy.
