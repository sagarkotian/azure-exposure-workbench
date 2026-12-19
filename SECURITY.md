# Azure Exposure Workbench security policy

## Report a vulnerability privately

On the GitHub repository, open **Security → Report a vulnerability**. Follow [GitHub’s private reporting guide](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability).

If the button is unavailable, open a public issue titled **Private reporting contact requested**. Ask the maintainers to enable private reporting or provide a private channel. Include no vulnerability details, screenshots or attachments in that issue. Wait for a private channel before sharing details.

## What to include

- The release or commit, operating system, Python and PowerShell versions, and browser if relevant.
- The affected component, expected behavior, observed behavior and potential impact.
- Minimal steps using fictional resources or the bundled demo. Say whether the issue affects the offline HTML report, local SQLite Workbench or collection workflow.

Never attach real tenant exports, reports, databases, access tokens, login prompts, session links, configuration files or unredacted logs. Replace identifiers, addresses, resource names and reviewer details with fictional values. If credentials were disclosed, revoke them promptly and notify your security team.

## Scope and handling

Report cross-tenant data mixing, unauthorized review changes, sensitive data disclosure, unsafe handling of imported data and security-relevant errors in exposure findings privately. For ordinary display bugs or feature requests, use a public issue with synthetic examples.

Please identify the affected version even if you cannot test the latest revision. Older versions have no guaranteed backports. Coordinate disclosure with maintainers through the private report so users can receive fixes or mitigations.

## Protect your deployment

Use only trusted report folders. Keep the local Workbench session URL private and stop the server when finished. Store reports and review databases in access-controlled directories outside source control. Test only in environments where you have permission.
